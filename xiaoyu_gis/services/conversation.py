from __future__ import annotations

import json
import re
import threading

from PySide6.QtCore import QThread, Signal

from xiaoyu_gis.gis.registry import ToolRegistry
from xiaoyu_gis.services.ai_client import stream_chat, test_connection


class ConnectionWorker(QThread):
    completed = Signal(bool, str)

    def __init__(self, provider):
        super().__init__()
        self.provider = provider

    def run(self):
        try:
            self.completed.emit(True, test_connection(self.provider))
        except Exception as exc:
            self.completed.emit(False, f"连接失败：{type(exc).__name__}: {exc}")


class ChatWorker(QThread):
    delta = Signal(str)
    tool_requested = Signal(object)
    finished_text = Signal(str)
    failed = Signal(str)
    tool_support_unavailable = Signal()

    def __init__(self, database, provider_id, prompt, history=None, registry=None, system_prompt=""):
        super().__init__()
        self.database, self.provider_id, self.prompt = database, provider_id, prompt
        self.system_prompt = system_prompt
        self.history = list(history or [])
        self.registry = registry or ToolRegistry()
        self._cancelled = threading.Event()
        self._tool_event = threading.Event()
        self._tool_result = None
        self._full_text = ""
        self._supports_tools = True

    def cancel(self):
        self._cancelled.set()
        self._tool_event.set()

    def provide_tool_result(self, result):
        self._tool_result = result
        self._tool_event.set()

    def run(self):
        try:
            provider = self.database.get_provider(self.provider_id)
            if not provider:
                raise ValueError("模型配置已不存在。")
            messages = ([{"role": "system", "content": self.system_prompt}] if self.system_prompt else []) + self.history + [{"role": "user", "content": self.prompt}]
            for _ in range(4):
                tools = self.registry.schemas() if self._supports_tools else None
                result = None
                unsupported_tools = False
                for event in stream_chat(provider, messages, tools, self._cancelled.is_set):
                    if "delta" in event:
                        self._full_text += event["delta"]
                        self.delta.emit(event["delta"])
                    elif "final" in event:
                        result = event["final"]
                    elif event.get("unsupported_tools"):
                        unsupported_tools = True
                if unsupported_tools:
                    self._supports_tools = False
                    self.tool_support_unavailable.emit()
                    continue
                if self._cancelled.is_set():
                    break
                calls = (result or {}).get("tool_calls", [])
                if not calls:
                    break
                messages.append({"role": "assistant", "content": self._full_text or None, "tool_calls": calls})
                for call in calls:
                    function = call.get("function", {})
                    try:
                        params = json.loads(function.get("arguments") or "{}")
                    except json.JSONDecodeError as exc:
                        raise ValueError(f"模型工具参数不是有效 JSON：{exc}")
                    request = {"id": call.get("id", ""), "name": function.get("name", ""), "params": params}
                    self._tool_event.clear()
                    self._tool_result = None
                    self.tool_requested.emit(request)
                    while not self._tool_event.wait(0.2):
                        if self._cancelled.is_set():
                            break
                    if self._cancelled.is_set():
                        break
                    tool_result = self._tool_result or {"error": "工具已取消，未执行。"}
                    messages.append({"role": "tool", "tool_call_id": request["id"], "content": json.dumps(tool_result, ensure_ascii=False)})
                if self._cancelled.is_set():
                    break
            self.finished_text.emit(self._full_text)
        except Exception as exc:
            if self._cancelled.is_set():
                self.finished_text.emit(self._full_text)
            else:
                self.failed.emit(f"{type(exc).__name__}: {exc}")


class ScriptWorker(QThread):
    finished_code = Signal(str)
    failed = Signal(str)

    def __init__(self, database, provider_id, prompt):
        super().__init__()
        self.database, self.provider_id, self.prompt = database, provider_id, prompt

    def run(self):
        try:
            provider = self.database.get_provider(self.provider_id)
            messages = [{"role": "system", "content": "你是 ArcPy 脚本助手。根据需求生成可审阅的 Python 脚本，只输出代码，不要执行脚本。优先使用 arcpy，并在代码中检查输入路径和输出路径。"},
                        {"role": "user", "content": self.prompt}]
            result = ""
            for event in stream_chat(provider, messages, tools=None):
                result += event.get("delta", "")
            result = re.sub(r"^```(?:python)?\s*|\s*```$", "", result.strip(), flags=re.IGNORECASE)
            if not result:
                raise RuntimeError("模型没有生成脚本内容。")
            self.finished_code.emit(result)
        except Exception as exc:
            self.failed.emit(f"{type(exc).__name__}: {exc}")
