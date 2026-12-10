from __future__ import annotations

import json
import os
import re
import subprocess
from difflib import SequenceMatcher
from functools import lru_cache


_LIST_SCRIPT = r'''
import arcpy, json
try:
    print(json.dumps({"tools": arcpy.ListTools(), "toolboxes": arcpy.ListToolboxes()}, ensure_ascii=False))
except Exception as exc:
    print(json.dumps({"error": str(exc)}, ensure_ascii=False))
'''

_DESCRIBE_SCRIPT = r'''
import arcpy, json, sys
names = json.loads(sys.argv[1])
items = []
for name in names:
    try:
        params = []
        for p in arcpy.GetParameterInfo(name):
            try:
                choices = list(p.filter.list or [])[:60]
            except Exception:
                choices = []
            try:
                value = p.valueAsText or ""
            except Exception:
                value = ""
            params.append({
                "name": str(p.name), "display_name": str(p.displayName),
                "datatype": str(p.datatype), "direction": str(p.direction),
                "parameter_type": str(p.parameterType), "value": str(value),
                "multi_value": bool(getattr(p, "multiValue", False)),
                "choices": [str(v) for v in choices]
            })
        try:
            usage = arcpy.Usage(name)
        except Exception:
            usage = ""
        items.append({"arcpy_name": name, "parameters": params, "usage": usage[:1600]})
    except Exception as exc:
        items.append({"arcpy_name": name, "error": str(exc)[:300], "parameters": []})
print(json.dumps({"tools": items}, ensure_ascii=False))
'''


class ArcPyToolCatalog:
    """从 ArcGIS Pro 的 ArcPy 环境枚举工具并读取工具参数。"""

    def __init__(self, python_executable: str):
        self.python_executable = python_executable

    def _run(self, script: str, *args: str, timeout: int = 120) -> dict:
        if not self.python_executable:
            raise RuntimeError("尚未配置 ArcGIS Pro 的 ArcPy Python 环境。")
        env = os.environ.copy()
        env["PYTHONIOENCODING"] = "utf-8"
        creation_flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        result = subprocess.run(
            [self.python_executable, "-c", script, *args], capture_output=True,
            text=True, encoding="utf-8", errors="replace", timeout=timeout, env=env,
            creationflags=creation_flags,
        )
        output = result.stdout.strip().splitlines()
        if result.returncode != 0 or not output:
            detail = (result.stderr or result.stdout or "ArcPy 没有返回工具信息。")[-1500:]
            raise RuntimeError(detail)
        try:
            payload = json.loads(output[-1])
        except json.JSONDecodeError as exc:
            raise RuntimeError("ArcPy 工具目录响应无法解析。") from exc
        if payload.get("error"):
            raise RuntimeError(payload["error"])
        return payload

    @lru_cache(maxsize=1)
    def list_tools(self) -> tuple[tuple[str, ...], tuple[str, ...]]:
        payload = self._run(_LIST_SCRIPT)
        return tuple(payload.get("tools", [])), tuple(payload.get("toolboxes", []))

    def describe(self, names: list[str]) -> list[dict]:
        if not names:
            return []
        payload = self._run(_DESCRIBE_SCRIPT, json.dumps(names, ensure_ascii=False), timeout=180)
        return payload.get("tools", [])

    @staticmethod
    def toolbox_alias(tool_name: str) -> str:
        return tool_name.rsplit("_", 1)[1] if "_" in tool_name else "custom"

    def search_tools(self, query: str = "", toolbox: str = "", page: int = 1, page_size: int = 60) -> dict:
        """在当前 Pro ArcPy 环境的完整工具名录中搜索并分页。"""
        names, toolboxes = self.list_tools()
        page = max(1, int(page))
        page_size = max(10, min(100, int(page_size)))
        normalized_query = " ".join(query.casefold().split())
        query_terms = self._terms(query)
        toolbox_filter = toolbox.casefold().strip()
        ranked = []
        for name in names:
            alias = self.toolbox_alias(name)
            if toolbox_filter and alias.casefold() != toolbox_filter:
                continue
            display = name.rsplit("_", 1)[0].replace("_", " ") if "_" in name else name.replace("_", " ")
            searchable = f"{name} {display} {alias} {alias.replace('_', ' ')}".casefold()
            if not normalized_query:
                score = 0
            elif normalized_query in searchable:
                score = 100 + len(normalized_query)
            else:
                terms = self._terms(searchable)
                overlap = len(query_terms & terms)
                if not overlap:
                    # 给英文工具名提供轻量模糊匹配，中文同义词由助手匹配，名录页仍可按英文原名检索。
                    ratio = max(SequenceMatcher(None, term, candidate).ratio() for term in query_terms for candidate in terms) if query_terms and terms else 0
                    if ratio < 0.72:
                        continue
                    score = int(ratio * 20)
                else:
                    score = overlap * 10
            ranked.append((score, name.casefold(), name, alias))
        ranked.sort(key=lambda item: (-item[0], item[1]))
        total = len(ranked)
        start = (page - 1) * page_size
        tools = [
            {"name": name, "tool_id": self.pro_tool_id(name), "toolbox": alias}
            for _, _, name, alias in ranked[start:start + page_size]
        ]
        aliases = sorted({self.toolbox_alias(name) for name in names}, key=str.casefold)
        return {
            "tools": tools,
            "toolboxes": list(toolboxes),
            "categories": aliases,
            "total": total,
            "page": page,
            "page_size": page_size,
            "has_more": start + page_size < total,
        }

    def describe_tool(self, name: str) -> dict:
        """只读取当前 Pro 环境已登记的工具元数据，拒绝任意外部名称。"""
        names, _ = self.list_tools()
        exact_name = next((item for item in names if item.casefold() == name.casefold()), None)
        if not exact_name:
            raise ValueError("该工具不在当前 ArcGIS Pro ArcPy 工具目录中。")
        result = self.describe([exact_name])[0]
        result["tool_id"] = self.pro_tool_id(exact_name)
        result["toolbox"] = self.toolbox_alias(exact_name)
        return result

    @staticmethod
    def _terms(text: str) -> set[str]:
        return {part.casefold() for part in re.findall(r"[A-Za-z][A-Za-z0-9_]{2,}|[\u4e00-\u9fff]{2,}", text)}

    def candidates(self, prompt: str, skills: list[dict], limit: int = 36) -> tuple[list[dict], list[str]]:
        names, toolboxes = self.list_tools()
        skill_text = "\n".join(str(skill.get("content", ""))[:12000] for skill in skills)
        # Skills 中明示的 ArcPy 工具名优先进入目录；其余按用户需求中的英文工具名检索。
        explicit = set(re.findall(r"\b[A-Za-z][A-Za-z0-9_]{2,}_(?:analysis|management|conversion|cartography|edit|data_management|3d|ia|sa|stats|na)\b", skill_text, re.I))
        prompt_terms = self._terms(prompt)
        combined = self._terms(prompt + " " + skill_text)
        ranked = []
        for name in names:
            tokens = self._terms(name.replace("_", " "))
            score = (30 if name.casefold() in {x.casefold() for x in explicit} else 0)
            score += 6 * len(tokens & prompt_terms) + 2 * len(tokens & combined)
            if score:
                ranked.append((score, name))
        ranked.sort(key=lambda item: (-item[0], item[1].casefold()))
        selected = [name for _, name in ranked[:limit]]
        # 无关键词命中时返回一小段目录样本，让模型能给出下一步需要补充的信息。
        if not selected:
            selected = list(names[:min(limit, 24)])
        descriptions = self.describe(selected)
        return descriptions, list(toolboxes)

    @staticmethod
    def pro_tool_id(arcpy_name: str) -> str:
        if "_" not in arcpy_name:
            return arcpy_name
        name, alias = arcpy_name.rsplit("_", 1)
        return f"{alias}.{name}"
