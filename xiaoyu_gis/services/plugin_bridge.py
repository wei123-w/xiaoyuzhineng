from __future__ import annotations

import json
import re
import secrets
import threading
import time
import uuid
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

from xiaoyu_gis.config import APP_DIR
from xiaoyu_gis.services.arcpy_tool_catalog import ArcPyToolCatalog


def _plugin_chat_content(prompt, attachments, protocol="openai"):
    """把插件发来的图层、文件和图片整理成模型可理解的用户消息。"""
    text_parts = [f"当前 ArcGIS Pro 工程上下文（只读摘要）：\n{prompt}"]
    image_blocks = []
    if isinstance(attachments, list):
        for attachment in attachments[:20]:
            if not isinstance(attachment, dict):
                continue
            name = str(attachment.get("name", "未命名附件"))[:260]
            kind = str(attachment.get("kind", "file"))[:30]
            path = str(attachment.get("path", ""))[:1000]
            content = str(attachment.get("content", ""))[:96000]
            text_parts.append(f"\n附件：{name}（{kind}）" + (f"\n本机路径：{path}" if path else ""))
            if content:
                text_parts.append(f"\n附件文本内容（最多 96000 字符）：\n{content}")
            if kind == "image":
                encoded = str(attachment.get("data_base64", ""))
                media_type = str(attachment.get("media_type", "image/jpeg"))
                if len(encoded) <= 6 * 1024 * 1024 and media_type in {"image/png", "image/jpeg", "image/webp", "image/gif"}:
                    try:
                        import base64
                        base64.b64decode(encoded, validate=True)
                        if protocol == "anthropic":
                            image_blocks.append({"type": "image", "source": {"type": "base64", "media_type": media_type, "data": encoded}})
                        else:
                            image_blocks.append({"type": "image_url", "image_url": {"url": f"data:{media_type};base64,{encoded}"}})
                    except (ValueError, TypeError):
                        text_parts.append("\n图片数据无法解码；本次仅提供了文件路径。")
                else:
                    text_parts.append("\n图片未随请求传输（格式不支持或文件过大）；请使用常见 PNG/JPEG 图片且单张不超过 4 MB。")
    full_text = "\n".join(text_parts)
    if not image_blocks:
        return full_text
    if protocol == "anthropic":
        return [{"type": "text", "text": full_text}, *image_blocks]
    return [{"type": "text", "text": full_text}, *image_blocks]


def _extract_plugin_script(prompt, answer):
    """只将明确脚本请求中的完整 Python 围栏代码作为可保存草稿。"""
    if not _wants_plugin_script(prompt):
        return None
    match = re.search(r"```\s*(?:python|py|arcpy)\s*\r?\n(.*?)```", str(answer), re.IGNORECASE | re.DOTALL)
    if not match:
        return None
    code = match.group(1).strip()
    if not code or len(code.encode("utf-8")) > 1024 * 1024:
        return None
    title = next((line.strip() for line in str(prompt).splitlines() if line.strip()), "ArcGIS Pro 脚本")
    title = re.sub(r"[\r\n]+", " ", title)[:100]
    return {"name": title or "ArcGIS Pro 脚本", "code": code}


def _wants_plugin_script(prompt):
    return bool(re.search(
        r"(?:脚本|python|arcpy|代码).{0,30}(?:生成|编写|创建|修改|完善|写)|"
        r"(?:生成|编写|创建|修改|完善|写).{0,30}(?:脚本|python|arcpy|代码)",
        str(prompt), re.IGNORECASE | re.DOTALL,
    ))


class PluginBridge:
    """仅绑定本机回环地址的桌面端与 ArcGIS Pro 加载项桥接服务。"""

    def __init__(self, database=None):
        self.database = database
        self._lock = threading.RLock()
        self._server = None
        self._thread = None
        self._token = ""
        self._state = {
            "connected": False, "version": "", "project": "", "map": "", "spatial_reference": "",
            "scale": 0, "extent": "", "layers": [], "layer_fields": {}, "layouts": [], "bookmarks": [], "last_seen": 0.0,
        }
        self._commands = deque()
        self._results = {}
        self._catalog = None
        self._catalog_path = ""
        self._catalog_lock = threading.Lock()
        self._mcp_service = None

    @property
    def running(self):
        return self._server is not None

    @property
    def port(self):
        return self._server.server_address[1] if self._server else 0

    def status(self):
        with self._lock:
            state = dict(self._state)
            if state["last_seen"] and time.time() - state["last_seen"] > 15:
                state["connected"] = False
            state.pop("last_seen", None)
            return state

    def enqueue_command(self, kind, payload=None):
        command = {"id": uuid.uuid4().hex, "kind": str(kind)[:80], "payload": payload or {}, "created_at": time.time()}
        with self._lock:
            self._commands.append(command)
        return command["id"]

    def command_result(self, command_id):
        with self._lock:
            return self._results.get(command_id)

    def _tool_catalog(self):
        python_path = self.database.get_setting("arcpy_python_path", "") if self.database else ""
        with self._catalog_lock:
            if not self._catalog or self._catalog_path != python_path:
                self._catalog = ArcPyToolCatalog(python_path)
                self._catalog_path = python_path
            return self._catalog

    def tool_candidates(self, prompt, skills):
        return self._tool_catalog().candidates(prompt, skills)

    def search_tools(self, query="", toolbox="", page=1, page_size=60):
        return self._tool_catalog().search_tools(query, toolbox, page, page_size)

    def describe_tool(self, name):
        return self._tool_catalog().describe_tool(name)

    def start_mcp(self):
        """启动并行的本机 MCP 服务；失败不影响原 HTTP 桥接。"""
        try:
            from xiaoyu_gis.services.mcp_server import McpServerService
            if self._mcp_service is None:
                self._mcp_service = McpServerService(self)
            return self._mcp_service.start()
        except Exception as exc:
            return {"running": False, "host": "127.0.0.1", "port": 0, "endpoint": "", "error": f"{type(exc).__name__}: {str(exc)[:300]}"}

    def stop_mcp(self):
        if self._mcp_service:
            self._mcp_service.stop()

    def mcp_status(self):
        return self._mcp_service.status() if self._mcp_service else {"running": False, "host": "127.0.0.1", "port": 0, "endpoint": "", "error": "MCP 服务尚未启动。"}

    def mcp_client(self):
        status = self.mcp_status()
        if not status.get("running") or not self._mcp_service:
            return None
        from xiaoyu_gis.services.mcp_client import McpClient
        return McpClient(status["endpoint"], self._mcp_service.token)

    def record_mcp_operation_state(self, operation_id, state, message="", output_path=""):
        if self.database:
            if state in {"awaiting_confirmation", "running"}:
                self.database.transition_mcp_operation(operation_id, state, "pro", message)
            elif state in {"succeeded", "failed", "cancelled", "expired", "needs_reconciliation"}:
                self.database.transition_mcp_operation(
                    operation_id, state, "pro", message,
                    error=message if state in {"failed", "cancelled", "expired", "needs_reconciliation"} else None,
                    output_path=output_path,
                )

    def start(self):
        if self.running:
            return self.port
        APP_DIR.mkdir(parents=True, exist_ok=True)
        self._token = secrets.token_urlsafe(32)
        bridge = self

        class Handler(BaseHTTPRequestHandler):
            server_version = "XiaoYuBridge/1"

            def log_message(self, *_args):
                return

            def _authorized(self):
                supplied = self.headers.get("Authorization", "")
                return secrets.compare_digest(supplied, f"Bearer {bridge._token}")

            def _reply(self, status, payload):
                raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(raw)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(raw)

            def do_GET(self):
                parsed = urlparse(self.path)
                route = parsed.path
                if route not in ("/api/v1/health", "/api/v1/commands", "/api/v1/config", "/api/v1/sessions", "/api/v1/tasks", "/api/v1/skills", "/api/v1/workflows", "/api/v1/scripts", "/api/v1/pro-undo") and not route.startswith(("/api/v1/sessions/", "/api/v1/tasks/", "/api/v1/scripts/", "/api/v1/mcp-operations/", "/api/v1/pro-undo/")) and route != "/api/v1/geoprocessing/tools" and not route.startswith("/api/v1/geoprocessing/tools/"):
                    return self._reply(404, {"error": "not_found"})
                if not self._authorized():
                    return self._reply(401, {"error": "unauthorized"})
                if route == "/api/v1/geoprocessing/tools":
                    try:
                        query = parse_qs(parsed.query)
                        result = bridge.search_tools(
                            query.get("q", [""])[0][:240],
                            query.get("toolbox", [""])[0][:100],
                            int(query.get("page", ["1"])[0]),
                            int(query.get("page_size", ["60"])[0]),
                        )
                        return self._reply(200, result)
                    except Exception as exc:
                        return self._reply(503, {"error": "arcpy_catalog_unavailable", "message": str(exc)[:500]})
                if route.startswith("/api/v1/geoprocessing/tools/"):
                    name = unquote(route.rsplit("/", 1)[-1])[:260]
                    try:
                        return self._reply(200, bridge.describe_tool(name))
                    except ValueError as exc:
                        return self._reply(404, {"error": "tool_not_found", "message": str(exc)})
                    except Exception as exc:
                        return self._reply(503, {"error": "arcpy_catalog_unavailable", "message": str(exc)[:500]})
                if route == "/api/v1/commands":
                    with bridge._lock:
                        commands = list(bridge._commands)
                        bridge._commands.clear()
                    return self._reply(200, {"commands": commands})
                if route.startswith("/api/v1/mcp-operations/") and bridge.database:
                    operation_id = unquote(route.rsplit("/", 1)[-1])[:64]
                    operation = bridge.database.get_mcp_operation(operation_id, include_events=False)
                    if not operation:
                        return self._reply(404, {"error": "operation_not_found"})
                    return self._reply(200, {key: operation.get(key) for key in (
                        "operation_id", "state", "expires_at", "cancel_requested", "task_id"
                    )})
                if route == "/api/v1/pro-undo" and bridge.database:
                    return self._reply(200, {"records": bridge.database.list_pro_undo_records(20)})
                if route.startswith("/api/v1/pro-undo/") and bridge.database:
                    task_id = unquote(route.rsplit("/", 1)[-1])[:64]
                    record = bridge.database.get_pro_undo_record(task_id)
                    if not record:
                        return self._reply(404, {"error": "undo_record_not_found"})
                    return self._reply(200, {"record": record})
                if route == "/api/v1/config":
                    providers = bridge.database.list_providers() if bridge.database else []
                    agents = bridge.database.list_agents() if bridge.database else []
                    return self._reply(200, {
                        "providers": [{"id": p["id"], "name": p["name"], "model": p["model"], "is_default": p["is_default"]} for p in providers],
                        "agents": [{"id": a["id"], "name": a["name"], "provider_id": a["provider_id"]} for a in agents],
                        "active_agent_id": bridge.database.get_setting("active_agent_id", "") if bridge.database else "",
                        "active_conversation_id": bridge.database.get_setting("active_conversation_id", "") if bridge.database else "",
                    })
                if route == "/api/v1/sessions":
                    mode = parse_qs(parsed.query).get("mode", [None])[0]
                    sessions = bridge.database.list_conversations(100, mode if mode in {"internal", "external"} else None) if bridge.database else []
                    return self._reply(200, {"sessions": sessions})
                if route == "/api/v1/tasks":
                    tasks = bridge.database.list_tasks(limit=30) if bridge.database else []
                    return self._reply(200, {"tasks": tasks})
                if route.startswith("/api/v1/tasks/") and bridge.database:
                    task_id = unquote(route.rsplit("/", 1)[-1])[:64]
                    task = bridge.database.get_task(task_id)
                    return self._reply(200, {"task": task}) if task else self._reply(404, {"error": "task_not_found"})
                if route == "/api/v1/skills":
                    root = Path.home() / "AppData" / "Roaming" / "XiaoYuGIS" / "skills"
                    skills = []
                    if root.exists():
                        for folder in sorted(path for path in root.iterdir() if path.is_dir()):
                            skill_file = folder / "SKILL.md"
                            if skill_file.is_file() and (folder / ".enabled").exists():
                                skills.append({"id": folder.name, "name": folder.name, "content": skill_file.read_text(encoding="utf-8", errors="replace")[:40000]})
                        for skill_file in sorted(root.glob("*.md")):
                            if skill_file.with_suffix(".enabled").exists():
                                skills.append({"id": skill_file.stem, "name": skill_file.stem, "content": skill_file.read_text(encoding="utf-8", errors="replace")[:40000]})
                    return self._reply(200, {"skills": skills})
                if route == "/api/v1/workflows":
                    workflows = bridge.database.list_workflows() if bridge.database else []
                    return self._reply(200, {"workflows": workflows})
                if route == "/api/v1/scripts":
                    scripts = bridge.database.list_python_scripts() if bridge.database else []
                    return self._reply(200, {"scripts": scripts})
                if route.startswith("/api/v1/scripts/"):
                    script_id = unquote(route[len("/api/v1/scripts/"):])[:64]
                    script = bridge.database.get_python_script(script_id) if bridge.database else None
                    if script is None:
                        return self._reply(404, {"error": "script_not_found", "message": "找不到该脚本。"})
                    return self._reply(200, {"script": script})
                if route.startswith("/api/v1/sessions/"):
                    session_id = route.rsplit("/", 1)[-1][:64]
                    messages = bridge.database.get_messages(session_id) if bridge.database else []
                    return self._reply(200, {"messages": messages})
                return self._reply(200, {"ok": True, "protocol": 1, **bridge.status()})

            def do_DELETE(self):
                if not self._authorized():
                    return self._reply(401, {"error": "unauthorized"})
                route = urlparse(self.path).path
                if route.startswith("/api/v1/sessions/") and bridge.database:
                    session_id = unquote(route[len("/api/v1/sessions/"):])[:64]
                    was_active = bridge.database.get_setting("active_conversation_id", "") == session_id
                    if not bridge.database.delete_conversation(session_id):
                        return self._reply(404, {"error": "session_not_found", "message": "找不到该对话。"})
                    if was_active:
                        remaining = bridge.database.list_conversations(1)
                        if remaining:
                            bridge.database.set_setting("active_conversation_id", remaining[0]["id"])
                        else:
                            active_id = bridge.database.create_conversation()
                            bridge.database.set_setting("active_conversation_id", active_id)
                    return self._reply(200, {"ok": True, "active_conversation_id": bridge.database.get_setting("active_conversation_id", "")})
                if not route.startswith("/api/v1/scripts/") or route.endswith("/state"):
                    return self._reply(404, {"error": "not_found"})
                if not bridge.database:
                    return self._reply(503, {"error": "database_unavailable"})
                script_id = unquote(route[len("/api/v1/scripts/"):])[:64]
                if not bridge.database.get_python_script(script_id):
                    return self._reply(404, {"error": "script_not_found", "message": "找不到该脚本。"})
                try:
                    deleted = bridge.database.delete_python_script(script_id)
                except Exception as exc:
                    return self._reply(400, {"error": "script_delete_failed", "message": str(exc)[:300]})
                if not deleted:
                    return self._reply(409, {"error": "script_running", "message": "脚本运行期间不能删除。"})
                return self._reply(200, {"ok": True})

            def do_PATCH(self):
                if not self._authorized():
                    return self._reply(401, {"error": "unauthorized"})
                route = urlparse(self.path).path
                if not route.startswith("/api/v1/sessions/") or not bridge.database:
                    return self._reply(404, {"error": "not_found"})
                try:
                    length = int(self.headers.get("Content-Length", "0"))
                    if length < 0 or length > 4096:
                        return self._reply(413, {"error": "payload_too_large"})
                    body = json.loads(self.rfile.read(length) or b"{}")
                    title = str(body.get("title", "")).strip()
                    if not title or len(title) > 80:
                        return self._reply(400, {"error": "invalid_title", "message": "对话名称须为 1 至 80 个字符。"})
                    session_id = unquote(route[len("/api/v1/sessions/"):])[:64]
                    bridge.database.rename_conversation(session_id, title)
                    return self._reply(200, {"ok": True, "session": next(item for item in bridge.database.list_conversations(500) if item["id"] == session_id)})
                except ValueError as exc:
                    return self._reply(404, {"error": "session_not_found", "message": str(exc)[:200]})
                except Exception as exc:
                    return self._reply(400, {"error": "session_update_failed", "message": str(exc)[:300]})

            def do_POST(self):
                if not self._authorized():
                    return self._reply(401, {"error": "unauthorized"})
                if self.path not in ("/api/v1/context", "/api/v1/heartbeat", "/api/v1/command-result", "/api/v1/mcp-operation-state", "/api/v1/mcp-operations/claim", "/api/v1/mcp-operations/state", "/api/v1/chat", "/api/v1/sessions", "/api/v1/messages", "/api/v1/tasks", "/api/v1/active-session", "/api/v1/scripts", "/api/v1/pro-undo") and not self.path.startswith(("/api/v1/tasks/", "/api/v1/scripts/", "/api/v1/pro-undo/")):
                    return self._reply(404, {"error": "not_found"})
                try:
                    length = int(self.headers.get("Content-Length", "0"))
                    if length < 0 or length > 12 * 1024 * 1024:
                        return self._reply(413, {"error": "payload_too_large"})
                    body = json.loads(self.rfile.read(length) or b"{}")
                    if self.path == "/api/v1/pro-undo":
                        if not bridge.database:
                            return self._reply(503, {"error": "database_unavailable"})
                        action = str(body.get("action", ""))
                        task_id = str(body.get("task_id", ""))[:64]
                        if action == "prepare":
                            bridge.database.prepare_pro_undo_record(
                                task_id, body.get("action_id"), body.get("project_uri"), body.get("target_key"),
                                body.get("description", ""), body.get("before", {}),
                            )
                            return self._reply(201, {"ok": True, "state": "prepared"})
                        if action == "complete":
                            accepted = bridge.database.complete_pro_undo_record(task_id, body.get("after", {}))
                            return self._reply(200 if accepted else 409, {"ok": bool(accepted), "state": "available" if accepted else "missing_or_finished"})
                        if action in {"undone", "stale", "failed"}:
                            accepted = bridge.database.finish_pro_undo_record(task_id, action)
                            return self._reply(200 if accepted else 409, {"ok": bool(accepted), "state": action if accepted else "missing_or_finished"})
                        return self._reply(400, {"error": "invalid_undo_action"})
                    if self.path == "/api/v1/mcp-operations/claim":
                        if not bridge.database:
                            return self._reply(503, {"error": "database_unavailable"})
                        operations = bridge.database.claim_mcp_operations(limit=20)
                        delivered = []
                        for operation in operations:
                            payload = dict(operation.get("payload") or {})
                            payload.update({
                                "operation_id": operation["operation_id"],
                                "mcp_operation_id": operation["operation_id"],
                                "task_id": operation["task_id"],
                                "operation_state": operation["state"],
                                "expires_at": operation["expires_at"],
                            })
                            delivered.append(payload)
                        return self._reply(200, {"operations": delivered})
                    if self.path == "/api/v1/mcp-operations/state":
                        if not bridge.database:
                            return self._reply(503, {"error": "database_unavailable"})
                        operation_id = str(body.get("operation_id", ""))[:64]
                        state = str(body.get("state", ""))[:40]
                        if not operation_id or state not in {"received", "awaiting_confirmation", "running", "succeeded", "failed", "cancelled", "expired", "needs_reconciliation"}:
                            return self._reply(400, {"error": "invalid_operation_state"})
                        accepted = bridge.database.transition_mcp_operation(
                            operation_id, state, "pro", str(body.get("message", ""))[:1000],
                            result=str(body.get("result", ""))[:12000] if "result" in body else None,
                            error=str(body.get("error", ""))[:2000] if "error" in body else None,
                            output_path=str(body.get("output_path", ""))[:1000] if "output_path" in body else None,
                        )
                        if not accepted:
                            operation = bridge.database.get_mcp_operation(operation_id, include_events=False)
                            return self._reply(409, {"error": "invalid_state_transition", "state": operation.get("state") if operation else "unknown"})
                        return self._reply(200, {"ok": True, "accepted": True, "state": state})
                    if self.path == "/api/v1/mcp-operation-state":
                        operation_id = str(body.get("operation_id", ""))[:64]
                        state = str(body.get("state", ""))[:40]
                        if not operation_id or state not in {"awaiting_confirmation", "running"}:
                            return self._reply(400, {"error": "invalid_operation_state"})
                        accepted = bridge.database.transition_mcp_operation(operation_id, state, "pro", str(body.get("message", ""))[:1000]) if bridge.database else False
                        return self._reply(200 if accepted else 409, {"ok": bool(accepted), "accepted": bool(accepted)})
                    if self.path == "/api/v1/heartbeat":
                        with bridge._lock:
                            bridge._state["connected"] = True
                            bridge._state["last_seen"] = time.time()
                        return self._reply(200, {"ok": True, "connected": True})
                    if self.path == "/api/v1/scripts":
                        if not bridge.database:
                            return self._reply(503, {"error": "database_unavailable"})
                        script = bridge.database.save_python_script(body.get("id"), body.get("name"), body.get("code"), body.get("source", "desktop"))
                        return self._reply(200, {"script": script})
                    if self.path.startswith("/api/v1/scripts/") and self.path.endswith("/state"):
                        if not bridge.database:
                            return self._reply(503, {"error": "database_unavailable"})
                        route_parts = urlparse(self.path).path.strip("/").split("/")
                        if len(route_parts) != 5 or route_parts[:3] != ["api", "v1", "scripts"]:
                            return self._reply(404, {"error": "not_found"})
                        script_id = unquote(route_parts[3])[:64]
                        script = bridge.database.update_python_script_state(
                            script_id, body.get("state"), body.get("output", ""), body.get("task_id"), bool(body.get("append_output", False))
                        )
                        return self._reply(200, {"script": script})
                    if self.path == "/api/v1/sessions":
                        if not bridge.database:
                            return self._reply(503, {"error": "database_unavailable"})
                        session_id = bridge.database.create_conversation(str(body.get("title", "Pro 插件对话"))[:80], str(body.get("mode", "internal")))
                        bridge.database.set_setting("active_conversation_id", session_id)
                        return self._reply(201, {"id": session_id})
                    if self.path == "/api/v1/messages":
                        if not bridge.database:
                            return self._reply(503, {"error": "database_unavailable"})
                        session_id = str(body.get("session_id", ""))[:64]
                        role = str(body.get("role", ""))
                        content = str(body.get("content", ""))[:20000]
                        if role not in ("user", "assistant") or not session_id:
                            raise ValueError("会话编号或消息角色无效")
                        bridge.database.save_message(session_id, role, content)
                        bridge.database.set_setting("active_conversation_id", session_id)
                        return self._reply(200, {"ok": True})
                    if self.path == "/api/v1/active-session":
                        if not bridge.database:
                            return self._reply(503, {"error": "database_unavailable"})
                        session_id = str(body.get("id", ""))[:64]
                        if not session_id or not any(item["id"] == session_id for item in bridge.database.list_conversations()):
                            return self._reply(404, {"error": "session_not_found"})
                        bridge.database.set_setting("active_conversation_id", session_id)
                        return self._reply(200, {"ok": True})
                    if self.path == "/api/v1/tasks":
                        if not bridge.database:
                            return self._reply(503, {"error": "database_unavailable"})
                        task_id = bridge.database.start_task(str(body.get("name", "ArcGIS Pro GIS 任务"))[:120], str(body.get("input_summary", ""))[:2000])
                        return self._reply(201, {"id": task_id})
                    if self.path.startswith("/api/v1/tasks/") and self.path.endswith("/progress"):
                        if not bridge.database:
                            return self._reply(503, {"error": "database_unavailable"})
                        task_id = self.path.split("/")[-2][:64]
                        layers = body.get("result_layers")
                        if layers is not None and not isinstance(layers, list):
                            raise ValueError("result_layers 必须是数组")
                        updated = bridge.database.update_task_progress(
                            task_id,
                            body.get("progress"),
                            str(body.get("message", ""))[:500],
                            str(body.get("output_path", ""))[:2000] if "output_path" in body else None,
                            layers,
                        )
                        if any(key in body for key in ("workflow_plan", "current_step", "step_results")):
                            bridge.database.update_task_workflow(task_id, body.get("workflow_plan"), body.get("current_step"), body.get("step_results"), str(body.get("message", ""))[:500])
                        return self._reply(200 if updated else 404, {"ok": updated})
                    if self.path.startswith("/api/v1/tasks/") and self.path.endswith("/resume"):
                        if not bridge.database:
                            return self._reply(503, {"error": "database_unavailable"})
                        task_id = self.path.split("/")[-2][:64]
                        result = bridge.database.resume_workflow_task(task_id)
                        return self._reply(200 if result.get("accepted") else 409, result)
                    if self.path.startswith("/api/v1/tasks/") and self.path.endswith("/finish"):
                        if not bridge.database:
                            return self._reply(503, {"error": "database_unavailable"})
                        task_id = self.path.split("/")[-2][:64]
                        operation_id = str(body.get("mcp_operation_id", ""))[:64]
                        layers = body.get("result_layers")
                        if layers is not None and not isinstance(layers, list):
                            raise ValueError("result_layers 必须是数组")
                        state = str(body.get("state", "成功"))[:40]
                        result = str(body.get("result", ""))[:12000]
                        output_path = str(body.get("output_path", ""))[:2000]
                        error = str(body.get("error", ""))[:4000]
                        if operation_id:
                            task_state = state
                            normalized_state = ("succeeded" if task_state == "成功" else
                                                "expired" if "过期" in task_state or "超时" in error else
                                                "cancelled" if "取消" in task_state or "取消" in error else "failed")
                            accepted = bridge.database.transition_mcp_operation(
                                operation_id, normalized_state, "pro", result[:1000],
                                result=result, error=error,
                                output_path=output_path,
                            )
                            if not accepted:
                                operation = bridge.database.get_mcp_operation(operation_id, include_events=False)
                                return self._reply(409, {"error": "operation_already_finished", "state": operation.get("state") if operation else "unknown"})
                        if layers is not None or body.get("progress") is not None or body.get("elapsed_seconds") is not None:
                            bridge.database.update_task_artifacts(task_id, output_path, layers,
                                body.get("progress", 100 if state == "成功" else None),
                                str(body.get("progress_message", "任务完成" if state == "成功" else "任务已结束"))[:500],
                                body.get("elapsed_seconds"))
                        if any(key in body for key in ("workflow_plan", "current_step", "step_results")):
                            bridge.database.update_task_workflow(task_id, body.get("workflow_plan"), body.get("current_step"), body.get("step_results"), body.get("progress_message"), error)
                        bridge.database.finish_task(task_id, state, result, output_path, error, layers, body.get("progress"), body.get("elapsed_seconds"))
                        return self._reply(200, {"ok": True})
                    if self.path == "/api/v1/chat":
                        if not bridge.database:
                            return self._reply(503, {"error": "desktop_ai_unavailable"})
                        provider_id = body.get("provider_id")
                        provider = bridge.database.get_provider(provider_id) if provider_id else bridge.database.get_default_provider()
                        if not provider:
                            return self._reply(409, {"error": "model_not_configured", "message": "桌面端尚未配置可用模型。"})
                        prompt = str(body.get("prompt", ""))[:12000].strip()
                        if not prompt:
                            return self._reply(400, {"error": "empty_prompt"})
                        context = body.get("context", {})
                        context_text = json.dumps(context, ensure_ascii=False)[:24000]
                        agent_id = str(body.get("agent_id", ""))[:64]
                        agent = bridge.database.get_agent(agent_id) if agent_id else None
                        if agent and agent.get("provider_id"):
                            provider = bridge.database.get_provider(agent["provider_id"]) or provider
                        base_prompt = agent.get("system_prompt", "") if agent else ""
                        guardrails = "你是运行在 ArcGIS Pro 中的小鱼智能 GIS 助手。依据用户提供的工程上下文回答；不得声称未执行的工具已完成。数据修改只能由插件已注册工具执行且需用户确认。用户明确要求编写或修改 Python/ArcPy 脚本时，给出单个完整的 ```python 代码围栏，并附上简短用途说明；只生成脚本，不声称已经运行。"
                        enabled_skills = []
                        skill_root = Path.home() / "AppData" / "Roaming" / "XiaoYuGIS" / "skills"
                        if skill_root.exists():
                            for folder in sorted(path for path in skill_root.iterdir() if path.is_dir()):
                                skill_file = folder / "SKILL.md"
                                if skill_file.is_file() and (folder / ".enabled").exists():
                                    enabled_skills.append({"id": folder.name, "name": folder.name, "content": skill_file.read_text(encoding="utf-8", errors="replace")[:20000]})
                            for skill_file in sorted(skill_root.glob("*.md")):
                                if skill_file.with_suffix(".enabled").exists():
                                    enabled_skills.append({"id": skill_file.stem, "name": skill_file.stem, "content": skill_file.read_text(encoding="utf-8", errors="replace")[:20000]})
                        prompt_terms = set(re.findall(r"[A-Za-z0-9_]{3,}|[\u4e00-\u9fff]{2,}", prompt.casefold()))
                        ranked_skills = []
                        for skill in enabled_skills:
                            terms = set(re.findall(r"[A-Za-z0-9_]{3,}|[\u4e00-\u9fff]{2,}", (skill["name"] + " " + skill["content"]).casefold()))
                            score = len(prompt_terms & terms)
                            if score:
                                ranked_skills.append((score, skill))
                        relevant_skills = [item for _, item in sorted(ranked_skills, key=lambda item: -item[0])[:4]]
                        if body.get("allow_pro_plan") is True:
                            guardrails += " 用户要求操作 ArcGIS Pro 时，根据意图选择 pro_ui_action（地图范围导航、书签、地图切换、属性选择集、图层目录、点/线/面符号系统、布局元素、工程管理）或 pro_gis_plan（地理处理工具），只能使用传入的当前工程对象和本机工具目录。面图层填充和轮廓使用 layer.set_polygon_symbol；点图层标记大小使用 layer.set_point_size；按属性选择可用 New/Add/Subtract/And 合并方式；缩放坐标范围必须说明 WKID。必须遵循匹配的已启用 Skills；绝不虚构图层名、地图名、布局名、元素名、字段名或工具参数。资料不足时先询问，不要猜测会改变工程或数据的关键参数。任何工程修改都只是待确认计划，不会自动执行。"
                            if relevant_skills:
                                guardrails += "\n\n当前匹配的已启用 Skills（依据其步骤和前置条件规划；Skill 是操作指南，不代表任务已执行）：\n" + "\n\n".join(f"【{item['name']}】\n{item['content'][:10000]}" for item in relevant_skills)
                        wants_pro_plan = body.get("allow_pro_plan") is True and not _wants_plugin_script(prompt) and bool(re.search(r"处理|分析|运行|执行|裁剪|缓冲|投影|融合|相交|合并|选择|查询|统计|字段|导出|生成|创建|检查|转换|布局|导航|定位|缩放|放大|缩小|书签|完整范围|显示|隐藏|重命名|改名|移除图层|删除图层|图层顺序|上移|下移|置顶|置底|透明度|颜色|符号|添加图层|加载图层|新建分组|图层分组|标注|标签|地图名称|地图重命名|图层|地图|工具|流程|叠加|提取|插值|分类|栅格|矢量|帮我做|\b(?:area|buffer|clip|project|dissolve|intersect|merge|union|erase|select|export)\b", prompt, re.I))
                        messages = [{"role": "system", "content": (base_prompt + "\n\n" if base_prompt else "") + guardrails}]
                        if body.get("knowledge") is True:
                            terms = list(dict.fromkeys(re.findall(r"[A-Za-z0-9]{2,}|[\u4e00-\u9fff]{2,}", prompt)))[:8]
                            matches = []
                            seen = set()
                            for term in terms:
                                for item in bridge.database.search_knowledge(term, 3):
                                    if item["id"] not in seen:
                                        matches.append(item)
                                        seen.add(item["id"])
                                    if len(matches) >= 3:
                                        break
                                if len(matches) >= 3:
                                    break
                            if matches:
                                excerpts = "\n\n".join(f"【{item['title']}】\n{item['content'][:1000]}" for item in matches)
                                messages[0]["content"] += "\n\n以下为用户主动开启本地知识库检索得到的参考资料，需结合当前工程判断：\n" + excerpts
                        history = body.get("history", [])
                        if isinstance(history, list):
                            for item in history[-20:]:
                                if isinstance(item, dict) and item.get("role") in ("user", "assistant"):
                                    messages.append({"role": item["role"], "content": str(item.get("content", ""))[:8000]})
                        user_content = _plugin_chat_content(
                            f"{context_text}\n\n用户需求：\n{prompt}", body.get("attachments", []), provider.get("protocol", "openai")
                        )
                        messages.append({"role": "user", "content": user_content})
                        try:
                            from xiaoyu_gis.services.ai_client import stream_chat
                            chunks = []
                            tool_metadata = []
                            tool_by_id = {}
                            try:
                                if wants_pro_plan:
                                    tool_metadata, _toolboxes = bridge.tool_candidates(prompt, relevant_skills)
                                    for item in tool_metadata:
                                        if item.get("error") or not item.get("parameters"):
                                            continue
                                        item["tool_id"] = ArcPyToolCatalog.pro_tool_id(item.get("arcpy_name", ""))
                                        tool_by_id.setdefault(item["tool_id"], item)
                            except Exception as catalog_error:
                                guardrails += f"\nArcPy 工具目录不可用：{str(catalog_error)[:300]}。不要声称能够执行 Pro 地理处理工具。"
                            plan_tool = []
                            mcp_client = None
                            mcp_results = []
                            if body.get("allow_pro_plan") is True and wants_pro_plan:
                                ui_context = context if isinstance(context, dict) else {}
                                layer_names = []
                                for value in ui_context.get("layers", []):
                                    name = str(value).split(" · ", 1)[0].strip()
                                    if name and name not in layer_names:
                                        layer_names.append(name)
                                layout_names = [str(value) for value in ui_context.get("layouts", []) if str(value).strip()]
                                text_elements = ui_context.get("layout_text_elements", {})
                                layer_fields = ui_context.get("layer_fields", {})
                                if not isinstance(layer_fields, dict):
                                    layer_fields = {}
                                field_names = sorted({str(field) for values in layer_fields.values() if isinstance(values, list) for field in values})
                                element_names = sorted({str(name) for names in text_elements.values() if isinstance(names, list) for name in names}) if isinstance(text_elements, dict) else []
                                bookmarks = [str(value) for value in ui_context.get("bookmarks", []) if str(value).strip()]
                                action_ids = ["map.zoom_full", "map.zoom_in", "map.zoom_out", "map.zoom_to_layer", "map.zoom_to_extent", "map.zoom_to_bookmark", "map.bookmark_create", "map.bookmark_remove", "map.rename", "map.zoom_selected", "layer.set_visibility", "layer.select", "layer.select_by_attribute", "layer.open_attribute_table", "layer.rename", "layer.remove", "layer.move", "layer.set_transparency", "layer.set_color", "layer.set_point_size", "layer.set_polygon_symbol", "layer.set_outline_color", "layer.set_line_width", "layer.renderer_unique_values", "layer.renderer_graduated_colors", "layer.set_category_color", "layer.set_class_color", "layer.set_labels", "layer.create_group", "layer.add_data", "selection.clear", "layout.list", "layout.create", "layout.add_legend", "layout.add_scale_bar", "layout.add_north_arrow", "layout.add_text", "layout.open", "layout.export_pdf", "layout.set_text", "layout.set_element_visibility", "project.list_maps", "project.open_map", "project.save", "project.save_as"]
                                def string_choice(values):
                                    definition = {"type": "string"}
                                    if values:
                                        definition["enum"] = values
                                    return definition
                                properties = {
                                    "action_id": {"type": "string", "enum": action_ids},
                                    "summary": {"type": "string"},
                                    "layer_name": string_choice(layer_names),
                                    "new_name": {"type": "string"},
                                    "position": {"type": "integer", "minimum": -1},
                                    "xmin": {"type": "number"}, "ymin": {"type": "number"}, "xmax": {"type": "number"}, "ymax": {"type": "number"}, "wkid": {"type": "integer", "minimum": 1},
                                    "transparency": {"type": "number", "minimum": 0, "maximum": 100},
                                    "symbol_size": {"type": "number", "minimum": 0.1, "maximum": 100},
                                    "color": {"type": "string", "description": "颜色名称或 #RRGGBB 十六进制颜色"},
                                    "fill_color": {"type": "string", "description": "面符号填充颜色"},
                                    "fill_visible": {"type": "boolean", "description": "面填充是否启用；false 表示空心/无填充"},
                                    "outline_color": {"type": "string", "description": "面符号轮廓颜色"},
                                    "outline_width": {"type": "number", "minimum": 0.1, "maximum": 20, "description": "面符号轮廓宽度，单位磅"},
                                    "value": {"type": "number", "description": "线宽，单位为磅"},
                                    "file_path": {"type": "string", "description": "数据文件完整路径；未提供时插件会打开文件选择器"},
                                    "where_clause": {"type": "string", "description": "用于要素筛选的只读 SQL 条件，例如 STATUS = '已审批'"},
                                    "field": string_choice(field_names),
                                    "category_value": {"type": "string", "description": "唯一值分类中的类别值"},
                                    "class_value": {"type": "string", "description": "分级渲染的分类标签或上限值"},
                                    "classification_method": {"type": "string", "enum": ["NaturalBreaks", "Quantile", "EqualInterval", "GeometricalInterval", "StandardDeviation"]},
                                    "class_count": {"type": "integer", "minimum": 2, "maximum": 12},
                                    "visible": {"type": "boolean"},
                                    "selection_mode": {"type": "string", "enum": ["New", "Add", "Subtract", "And"]},
                                    "bookmark_name": string_choice(bookmarks),
                                    "layout_name": string_choice(layout_names),
                                    "map_name": string_choice(ui_context.get("maps", [])),
                                    "element_name": {"type": "string"},
                                    "text": {"type": "string"}, "x": {"type": "number"}, "y": {"type": "number"}, "font_size": {"type": "number", "minimum": 6, "maximum": 96}
                                }
                                plan_tool.append({"type": "function", "function": {
                                                    "name": "pro_ui_action",
                                                    "description": "为 ArcGIS Pro 地图、图层、符号系统、布局和工程管理提出待确认操作。当前图层：" + ("、".join(layer_names) or "无") + "；可用字段：" + ("、".join(field_names) or "无") + "；当前工程布局：" + ("、".join(layout_names) or "无") + "。唯一值渲染和分级颜色渲染均需提供有效图层和字段；类别颜色需提供类别值，分级颜色需提供分类标签或上限值。所有工程修改都必须等待用户在对话卡中确认。",
                                    "parameters": {"type": "object", "properties": properties, "required": ["action_id", "summary"]}
                                }})
                                try:
                                    mcp_client = bridge.mcp_client()
                                    if mcp_client:
                                        mcp_tools = mcp_client.list_tools()
                                        plan_tool.extend(mcp_tools)
                                except Exception as mcp_error:
                                    # MCP 是可选增强；旧 Pro 工具计划仍继续工作。
                                    mcp_client = None
                                    guardrails += f"\n本机 MCP 暂不可用，继续使用原有 Pro 工具计划：{type(mcp_error).__name__}。"
                            if tool_by_id:
                                parameter_help = []
                                for tool_id, item in tool_by_id.items():
                                    params = [f"{p['name']}（{p['display_name']}；{p['datatype']}；{p['direction']}；{p['parameter_type']}）" for p in item.get("parameters", [])]
                                    parameter_help.append(f"{tool_id} | ArcPy 工具：{item['arcpy_name']} | 参数：{'；'.join(params)} | 用法：{item.get('usage', '')}")
                                plan_tool.append({"type": "function", "function": {
                                    "name": "pro_gis_plan",
                                    "description": "从当前 ArcGIS Pro 工具候选目录中选工具并提出计划。候选及参数：\n" + "\n".join(parameter_help),
                                    "parameters": {"type": "object", "properties": {
                                        "tool_id": {"type": "string", "enum": list(tool_by_id)},
                                        "summary": {"type": "string"},
                                        "parameters": {"type": "object", "additionalProperties": {"type": "string"}},
                                        "steps": {"type": "array", "items": {"type": "string"}}
                                    }, "required": ["tool_id", "summary", "parameters", "steps"]}
                                }})
                                if relevant_skills:
                                    guardrails += " 对于匹配 Skill 中明确要求的多阶段流程，优先调用 pro_gis_workflow，把顺序拆成最多 12 个可独立确认的地理处理步骤。每步必须说明实际参数、影响范围和预期产物；依赖前一步产物时，将输入参数写为 ${上一步输出}。不得把多个有副作用步骤合并成一步。"
                                    messages[0]["content"] += "\n\n对于匹配的 GIS Skills 多阶段任务，优先调用 pro_gis_workflow；逐步确认，依赖前序产物时使用 ${上一步输出}，每步标明参数、影响范围和预期产物。"
                                    plan_tool.append({"type": "function", "function": {
                                        "name": "pro_gis_workflow",
                                        "description": "依据已启用 Skills 将复杂 GIS 任务拆成可逐步检查、逐步确认的 Pro 工具流程。只能使用当前目录中的工具和参数。每一步必须单独填写影响范围与预期产物；只在用户需求确实是多阶段流程时调用。工具：\n" + "\n".join(parameter_help),
                                        "parameters": {"type": "object", "properties": {
                                            "summary": {"type": "string"},
                                            "steps": {"type": "array", "minItems": 2, "maxItems": 12, "items": {"type": "object", "properties": {
                                                "tool_id": {"type": "string", "enum": list(tool_by_id)},
                                                "summary": {"type": "string"},
                                                "parameters": {"type": "object", "additionalProperties": {"type": "string"}},
                                                "impact": {"type": "string"},
                                                "expected_output": {"type": "string"}
                                            }, "required": ["tool_id", "summary", "parameters", "impact", "expected_output"]}}
                                        }, "required": ["summary", "steps"]}
                                    }})
                            plan = None
                            ui_action = None
                            tools_unsupported = False
                            for event in stream_chat(provider, messages, tools=plan_tool):
                                if event.get("delta"):
                                    chunks.append(event["delta"])
                                if event.get("final"):
                                    calls = event["final"].get("tool_calls", [])
                                    for call in calls:
                                        function = call.get("function", {})
                                        if str(function.get("name", "")).startswith("mcp__xiaoyu__") and mcp_client:
                                            try:
                                                arguments = json.loads(function.get("arguments") or "{}")
                                                if not isinstance(arguments, dict):
                                                    raise ValueError("MCP 参数必须是对象。")
                                                result = mcp_client.call_tool(function["name"], arguments)
                                                if function["name"].endswith("prepare_geoprocessing_tool") and result.get("state") == "pending_confirmation":
                                                    plan = {
                                                        "tool_id": result.get("tool_id", ""),
                                                        "summary": result.get("summary", "运行 ArcGIS Pro 地理处理工具"),
                                                        "parameters": result.get("parameters", {}),
                                                        "steps": result.get("steps", []),
                                                        "tool_metadata": result.get("tool_metadata", {}),
                                                        "mcp_operation_id": result.get("operation_id", ""),
                                                    }
                                                else:
                                                    mcp_results.append({"tool_call_id": call.get("id", ""), "content": json.dumps(result, ensure_ascii=False)[:64000]})
                                            except Exception as mcp_call_error:
                                                mcp_results.append({"tool_call_id": call.get("id", ""), "content": json.dumps({"error": str(mcp_call_error)[:1000]}, ensure_ascii=False)})
                                            continue
                                        if function.get("name") == "pro_ui_action":
                                            try:
                                                candidate = json.loads(function.get("arguments") or "{}")
                                                action_id = candidate.get("action_id", "")
                                                allowed_actions = set(action_ids)
                                                if action_id in allowed_actions:
                                                    args = candidate.get("arguments", candidate)
                                                    if not isinstance(args, dict):
                                                        args = {}
                                                    if action_id in {"map.zoom_to_layer", "layer.set_visibility", "layer.select", "layer.select_by_attribute", "layer.open_attribute_table", "layer.rename", "layer.remove", "layer.move", "layer.set_transparency", "layer.set_color", "layer.set_polygon_symbol", "layer.set_outline_color", "layer.set_line_width", "layer.renderer_unique_values", "layer.renderer_graduated_colors", "layer.set_category_color", "layer.set_class_color", "layer.set_labels"} and args.get("layer_name") not in layer_names:
                                                        continue
                                                    if action_id == "map.zoom_to_extent" and (not all(isinstance(args.get(key), (int, float)) for key in ("xmin", "ymin", "xmax", "ymax")) or args["xmin"] >= args["xmax"] or args["ymin"] >= args["ymax"] or not isinstance(args.get("wkid"), int) or args["wkid"] <= 0):
                                                        continue
                                                    if action_id == "layer.set_point_size" and (not isinstance(args.get("symbol_size"), (int, float)) or not 0.1 <= args["symbol_size"] <= 100):
                                                        continue
                                                    if action_id == "layer.set_point_size" and args.get("layer_name") not in ui_context.get("point_layers", []):
                                                        continue
                                                    if action_id == "layer.select_by_attribute" and args.get("selection_mode", "New") not in {"New", "Add", "Subtract", "And"}:
                                                        continue
                                                    if action_id == "project.open_map" and args.get("map_name") not in ui_context.get("maps", []):
                                                        continue
                                                    if action_id in {"layout.open", "layout.export_pdf", "layout.set_text", "layout.set_element_visibility", "layout.add_legend", "layout.add_scale_bar", "layout.add_north_arrow", "layout.add_text"} and args.get("layout_name") not in layout_names:
                                                        continue
                                                    if action_id in {"layout.set_text", "layout.set_element_visibility"}:
                                                        valid_elements = text_elements.get(args.get("layout_name"), []) if isinstance(text_elements, dict) else []
                                                        if args.get("element_name") not in valid_elements:
                                                            continue
                                                    if action_id == "layout.add_text":
                                                        valid_elements = text_elements.get(args.get("layout_name"), []) if isinstance(text_elements, dict) else []
                                                        if args.get("element_name") in valid_elements:
                                                            continue
                                                    if action_id == "layout.add_text" and (not str(args.get("text", "")).strip() or not str(args.get("element_name", "")).strip() or not isinstance(args.get("x"), (int, float)) or not isinstance(args.get("y"), (int, float)) or not isinstance(args.get("font_size", 12), (int, float)) or not 6 <= args.get("font_size", 12) <= 96):
                                                        continue
                                                    if action_id in {"layer.renderer_unique_values", "layer.renderer_graduated_colors", "layer.set_category_color", "layer.set_class_color"} and args.get("field") not in layer_fields.get(args.get("layer_name"), []):
                                                        continue
                                                    if action_id in {"layer.set_category_color", "layer.set_class_color"} and not str(args.get("color", "")).strip():
                                                        continue
                                                    if action_id == "layer.set_category_color" and not str(args.get("category_value", "")).strip():
                                                        continue
                                                    if action_id == "layer.set_class_color" and not str(args.get("class_value", "")).strip():
                                                        continue
                                                    if action_id == "layer.renderer_graduated_colors" and (not isinstance(args.get("class_count", 5), int) or not 2 <= args.get("class_count", 5) <= 12):
                                                        continue
                                                    if action_id in {"map.zoom_to_bookmark", "map.bookmark_remove"} and args.get("bookmark_name") not in bookmarks:
                                                        continue
                                                    if action_id in {"layer.set_visibility", "layer.set_labels", "layout.set_element_visibility"} and not isinstance(args.get("visible"), bool):
                                                        continue
                                                    if action_id in {"layer.rename", "layer.create_group", "map.bookmark_create", "map.rename"} and not str(args.get("new_name", "")).strip():
                                                        continue
                                                    if action_id == "layer.move" and (not isinstance(args.get("position"), int) or args.get("position") < -1):
                                                        continue
                                                    if action_id == "layer.set_transparency" and (not isinstance(args.get("transparency"), (int, float)) or not 0 <= args.get("transparency") <= 100):
                                                        continue
                                                    if action_id == "layer.set_color" and not str(args.get("color", "")).strip():
                                                        continue
                                                    if action_id == "layer.set_polygon_symbol":
                                                        if not any(key in args for key in ("fill_color", "fill_visible", "outline_color", "outline_width")):
                                                            continue
                                                        if "outline_width" in args and (not isinstance(args["outline_width"], (int, float)) or not 0.1 <= args["outline_width"] <= 20):
                                                            continue
                                                    if action_id == "layer.set_outline_color" and not str(args.get("color", "")).strip():
                                                        continue
                                                    if action_id == "layer.set_line_width" and (not isinstance(args.get("value"), (int, float)) or not 0.1 <= args.get("value") <= 20):
                                                        continue
                                                    if action_id == "layer.select_by_attribute" and (not str(args.get("where_clause", "")).strip() or any(token in str(args.get("where_clause", "")) for token in (";", "--", "/*", "*/"))):
                                                        continue
                                                    if action_id in {"layout.open", "layout.export_pdf", "layout.set_text", "layout.set_element_visibility", "layout.add_legend", "layout.add_scale_bar", "layout.add_north_arrow"} and args.get("layout_name") not in layout_names:
                                                        continue
                                                    if action_id in {"layout.set_text", "layout.set_element_visibility"}:
                                                        allowed_for_layout = text_elements.get(args.get("layout_name"), []) if isinstance(text_elements, dict) else []
                                                        if args.get("element_name") not in allowed_for_layout:
                                                            continue
                                                    if action_id == "layout.set_text" and not str(args.get("text", "")).strip():
                                                        continue
                                                    ui_action = {"action_id": action_id, "summary": str(candidate.get("summary", action_id))[:500], "arguments": {key: args[key] for key in ("layer_name", "visible", "bookmark_name", "layout_name", "map_name", "element_name", "text", "new_name", "position", "transparency", "symbol_size", "color", "fill_color", "fill_visible", "outline_color", "outline_width", "value", "file_path", "where_clause", "selection_mode", "field", "category_value", "class_value", "classification_method", "class_count", "xmin", "ymin", "xmax", "ymax", "wkid", "x", "y", "font_size") if key in args}}
                                            except (TypeError, json.JSONDecodeError):
                                                ui_action = None
                                        if function.get("name") == "pro_gis_plan":
                                            try:
                                                candidate = json.loads(function.get("arguments") or "{}")
                                                selected = tool_by_id.get(candidate.get("tool_id", ""))
                                                if selected and isinstance(candidate.get("parameters"), dict):
                                                    allowed_params = {p["name"] for p in selected.get("parameters", [])}
                                                    candidate["parameters"] = {str(key): str(value) for key, value in candidate["parameters"].items() if key in allowed_params}
                                                    candidate["tool_metadata"] = selected
                                                    plan = candidate
                                            except (TypeError, json.JSONDecodeError):
                                                plan = None
                                        if function.get("name") == "pro_gis_workflow":
                                            try:
                                                candidate = json.loads(function.get("arguments") or "{}")
                                                raw_steps = candidate.get("steps") if isinstance(candidate, dict) else None
                                                if not isinstance(raw_steps, list) or not 2 <= len(raw_steps) <= 12:
                                                    raise ValueError("分阶段工作流需包含 2 至 12 步。")
                                                normalized_steps = []
                                                for number, raw_step in enumerate(raw_steps, 1):
                                                    if not isinstance(raw_step, dict):
                                                        raise ValueError(f"第 {number} 步格式无效。")
                                                    selected = tool_by_id.get(str(raw_step.get("tool_id", "")))
                                                    params = raw_step.get("parameters")
                                                    if not selected or not isinstance(params, dict):
                                                        raise ValueError(f"第 {number} 步使用了目录外工具或无效参数。")
                                                    allowed = {str(item.get("name", "")) for item in selected.get("parameters", [])}
                                                    if set(map(str, params)) - allowed:
                                                        raise ValueError(f"第 {number} 步包含工具未声明的参数。")
                                                    normalized_steps.append({
                                                        "tool_id": selected["tool_id"],
                                                        "summary": str(raw_step.get("summary", ""))[:300],
                                                        "parameters": {str(key): str(value)[:4000] for key, value in params.items()},
                                                        "impact": str(raw_step.get("impact", ""))[:1000],
                                                        "expected_output": str(raw_step.get("expected_output", ""))[:500],
                                                        "tool_metadata": selected,
                                                    })
                                                if any(not step["summary"] or not step["impact"] or not step["expected_output"] for step in normalized_steps):
                                                    raise ValueError("每一步都必须提供说明、影响范围和预期产物。")
                                                plan = {"summary": str(candidate.get("summary", "GIS 分阶段工作流"))[:500], "workflow_steps": normalized_steps}
                                            except (TypeError, ValueError, json.JSONDecodeError):
                                                plan = None
                                if event.get("unsupported_tools"):
                                    tools_unsupported = True
                            if mcp_results and not plan and not ui_action:
                                # MCP 只读工具的真实结果回填模型，随后由模型组织答复或再提出待确认计划。
                                last_calls = [call for call in calls if str(call.get("function", {}).get("name", "")).startswith("mcp__xiaoyu__")]
                                messages.append({"role": "assistant", "content": "", "tool_calls": last_calls})
                                for result in mcp_results:
                                    messages.append({"role": "tool", "tool_call_id": result["tool_call_id"], "content": result["content"]})
                                chunks.clear()
                                mcp_results.clear()
                                followup_calls = []
                                for followup in stream_chat(provider, messages, tools=plan_tool):
                                    if followup.get("delta"):
                                        chunks.append(followup["delta"])
                                    if followup.get("final"):
                                        followup_calls = followup["final"].get("tool_calls", [])
                                        for call in followup_calls:
                                            function = call.get("function", {})
                                            if not str(function.get("name", "")).startswith("mcp__xiaoyu__") or not mcp_client:
                                                continue
                                            try:
                                                arguments = json.loads(function.get("arguments") or "{}")
                                                result = mcp_client.call_tool(function["name"], arguments)
                                                if function["name"].endswith("prepare_geoprocessing_tool") and result.get("state") == "pending_confirmation":
                                                    plan = {"tool_id": result.get("tool_id", ""), "summary": result.get("summary", "运行 ArcGIS Pro 地理处理工具"),
                                                            "parameters": result.get("parameters", {}), "steps": result.get("steps", []),
                                                            "tool_metadata": result.get("tool_metadata", {}), "mcp_operation_id": result.get("operation_id", "")}
                                                else:
                                                    mcp_results.append({"tool_call_id": call.get("id", ""), "content": json.dumps(result, ensure_ascii=False)[:64000]})
                                            except Exception as mcp_call_error:
                                                mcp_results.append({"tool_call_id": call.get("id", ""), "content": json.dumps({"error": str(mcp_call_error)[:1000]}, ensure_ascii=False)})
                                if mcp_results and not plan:
                                    last_calls = [call for call in followup_calls if str(call.get("function", {}).get("name", "")).startswith("mcp__xiaoyu__")]
                                    messages.append({"role": "assistant", "content": "", "tool_calls": last_calls})
                                    for result in mcp_results:
                                        messages.append({"role": "tool", "tool_call_id": result["tool_call_id"], "content": result["content"]})
                                    chunks.clear()
                                    for final_event in stream_chat(provider, messages, tools=None):
                                        if final_event.get("delta"):
                                            chunks.append(final_event["delta"])
                            if tools_unsupported and wants_pro_plan:
                                return self._reply(200, {"answer": "当前模型接口不支持结构化工具调用，因此没有生成可执行计划。请换用支持工具调用的模型，或在插件中通过工具箱手动运行。", "plan": None, "model": provider["model"]})
                            answer = "".join(chunks).strip()
                            response_payload = {"answer": answer or ("已生成待确认的 ArcGIS Pro 操作计划。" if plan or ui_action else "模型没有返回文本内容。"), "plan": plan, "ui_action": ui_action, "model": provider["model"]}
                            script = _extract_plugin_script(prompt, answer)
                            if script:
                                response_payload["script"] = script
                            return self._reply(200, response_payload)
                        except Exception as exc:
                            return self._reply(502, {"error": "ai_request_failed", "message": f"模型请求失败：{type(exc).__name__}: {str(exc)[:400]}"})
                    if self.path == "/api/v1/command-result":
                        command_id = str(body.get("id", ""))[:64]
                        if not command_id:
                            raise ValueError("命令编号缺失")
                        with bridge._lock:
                            bridge._results[command_id] = {"state": str(body.get("state", "ok"))[:40], "message": str(body.get("message", ""))[:500], "received_at": time.time()}
                            bridge._results = dict(list(bridge._results.items())[-100:])
                        return self._reply(200, {"ok": True})
                    layers = body.get("layers", [])
                    if not isinstance(layers, list):
                        raise ValueError("图层摘要格式无效")
                    raw_fields = body.get("layer_fields", {})
                    layer_fields = {str(name)[:200]: [str(field)[:200] for field in fields[:100]]
                                    for name, fields in list(raw_fields.items())[:300]
                                    if isinstance(raw_fields, dict) and isinstance(fields, list)} if isinstance(raw_fields, dict) else {}
                    raw_text_elements = body.get("layout_text_elements", {})
                    layout_text_elements = {str(name)[:200]: [str(element)[:200] for element in elements[:200]]
                                            for name, elements in list(raw_text_elements.items())[:100]
                                            if isinstance(raw_text_elements, dict) and isinstance(elements, list)} if isinstance(raw_text_elements, dict) else {}
                    with bridge._lock:
                        bridge._state = {
                            "connected": True,
                            "version": str(body.get("pro_version", ""))[:80],
                            "project": str(body.get("project", ""))[:500],
                            "map": str(body.get("map", ""))[:300],
                            "spatial_reference": str(body.get("spatial_reference", ""))[:300],
                            "scale": max(0, min(float(body.get("scale", 0) or 0), 1e15)),
                            "extent": str(body.get("extent", ""))[:500],
                            "layers": [str(v)[:200] for v in layers[:300]],
                            "layer_details": [str(v)[:1000] for v in body.get("layer_details", [])[:300]] if isinstance(body.get("layer_details", []), list) else [],
                            "layer_fields": layer_fields,
                            "layouts": [str(v)[:200] for v in body.get("layouts", [])[:100]] if isinstance(body.get("layouts", []), list) else [],
                            "bookmarks": [str(v)[:200] for v in body.get("bookmarks", [])[:300]] if isinstance(body.get("bookmarks", []), list) else [],
                            "layout_text_elements": layout_text_elements,
                            "last_seen": time.time(),
                        }
                    return self._reply(200, {"ok": True})
                except (ValueError, TypeError, json.JSONDecodeError):
                    return self._reply(400, {"error": "invalid_payload"})

        configured_port = 0
        if self.database:
            try:
                configured_port = int(self.database.get_setting("plugin_bridge_port", "0"))
            except (TypeError, ValueError):
                configured_port = 0
        if not 0 <= configured_port <= 65535:
            configured_port = 0
        self._server = ThreadingHTTPServer(("127.0.0.1", configured_port), Handler)
        self._server.daemon_threads = True
        self._server.timeout = 0.5
        config_path = APP_DIR / "bridge.json"
        temp_path = config_path.with_suffix(".tmp")
        temp_path.write_text(json.dumps({
            "url": f"http://127.0.0.1:{self.port}", "token": self._token, "protocol": 1,
            "arcpy_python": self.database.get_setting("arcpy_python_path", "") if self.database else "",
        }), encoding="utf-8")
        temp_path.replace(config_path)
        self._thread = threading.Thread(target=self._server.serve_forever, name="XiaoYuPluginBridge", daemon=True)
        self._thread.start()
        return self.port

    def stop(self):
        self.stop_mcp()
        server, self._server = self._server, None
        if server:
            server.shutdown()
            server.server_close()
        self._thread = None
        with self._lock:
            self._commands.clear()
            self._results.clear()
            self._state["connected"] = False

