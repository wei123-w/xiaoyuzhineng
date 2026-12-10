from __future__ import annotations

import secrets
import socket
import threading
import time
import json
from typing import Any

import uvicorn
from mcp.server.fastmcp import FastMCP


_PRO_ACTION_IDS = {
    "map.zoom_full", "map.zoom_in", "map.zoom_out", "map.zoom_to_layer", "map.zoom_to_extent", "map.zoom_to_bookmark",
    "map.bookmark_create", "map.bookmark_remove", "map.rename", "map.zoom_selected",
    "layer.set_visibility", "layer.select", "layer.select_by_attribute", "layer.open_attribute_table",
    "layer.rename", "layer.remove", "layer.move", "layer.set_transparency", "layer.set_color", "layer.set_point_size",
    "layer.set_polygon_symbol", "layer.set_outline_color", "layer.set_line_width",
    "layer.renderer_unique_values", "layer.renderer_graduated_colors", "layer.set_category_color",
    "layer.set_class_color", "layer.set_labels", "layer.create_group", "layer.add_data",
    "selection.clear", "layout.list", "layout.create", "layout.add_legend", "layout.add_scale_bar",
    "layout.add_north_arrow", "layout.add_text", "layout.open", "layout.export_pdf", "layout.set_text",
    "layout.set_element_visibility", "project.list_maps", "project.open_map", "project.save", "project.save_as",
}
_PRO_ACTION_DESCRIPTIONS = {
    "map.zoom_full": "缩放到当前地图完整范围。", "map.zoom_in": "将地图放大一级。", "map.zoom_out": "将地图缩小一级。",
    "map.zoom_to_layer": "缩放到图层范围；参数 layer_name。", "map.zoom_to_extent": "缩放到指定坐标范围；参数 xmin、ymin、xmax、ymax、wkid。", "map.zoom_to_bookmark": "定位到书签；参数 bookmark_name。",
    "map.bookmark_create": "用 new_name 保存当前范围为书签。", "map.bookmark_remove": "删除书签；参数 bookmark_name。",
    "map.rename": "重命名当前地图；参数 new_name。", "map.zoom_selected": "缩放到当前选择要素。",
    "layer.set_visibility": "切换图层显隐；参数 layer_name、visible。", "layer.select": "选择图层；参数 layer_name。",
    "layer.select_by_attribute": "按 SQL 条件选择要素；参数 layer_name、where_clause。",
    "layer.open_attribute_table": "打开属性表；参数 layer_name。", "layer.rename": "重命名图层；参数 layer_name、new_name。",
    "layer.remove": "从地图移除图层；参数 layer_name。", "layer.move": "调整目录顺序；参数 layer_name、position。",
    "layer.set_transparency": "设置透明度；参数 layer_name、transparency。", "layer.set_color": "设置符号颜色；参数 layer_name、color。", "layer.set_point_size": "调整矢量点图层标记大小；参数 layer_name、symbol_size（磅）。",
    "layer.set_polygon_symbol": "设置面填充和轮廓；参数 layer_name、fill_color、fill_visible、outline_color、outline_width。",
    "layer.set_outline_color": "设置轮廓颜色；参数 layer_name、color。", "layer.set_line_width": "设置线宽；参数 layer_name、value。",
    "layer.renderer_unique_values": "按唯一值创建分类符号；参数 layer_name、field。",
    "layer.renderer_graduated_colors": "创建分级颜色；参数 layer_name、field、class_count、classification_method。",
    "layer.set_category_color": "设置唯一值类别颜色；参数 layer_name、field、category_value、color。",
    "layer.set_class_color": "设置分级颜色；参数 layer_name、field、class_value、color。",
    "layer.set_labels": "切换图层标注；参数 layer_name、visible。", "layer.create_group": "创建图层组；参数 new_name。",
    "layer.add_data": "从本机选择并添加数据；可提供 file_path。", "selection.clear": "清除当前要素选择。",
    "layout.list": "读取工程布局列表。", "layout.create": "新建布局；参数 new_name、text。",
    "layout.add_legend": "在布局加入图例；参数 layout_name。", "layout.add_scale_bar": "加入比例尺；参数 layout_name。",
    "layout.add_north_arrow": "加入指北针；参数 layout_name。", "layout.add_text": "按页面坐标添加文字元素；参数 layout_name、element_name、text、x、y、font_size。", "layout.open": "打开布局；参数 layout_name。",
    "layout.export_pdf": "导出布局 PDF；参数 layout_name，之后在 Pro 中选择输出路径。",
    "layout.set_text": "修改布局文字；参数 layout_name、element_name、text。",
    "layout.set_element_visibility": "切换布局元素显隐；参数 layout_name、element_name、visible。",
    "project.list_maps": "读取当前工程地图列表。", "project.open_map": "打开当前工程中的地图；参数 map_name。",
    "project.save": "保存当前工程。", "project.save_as": "另存当前工程；之后在 Pro 中选择输出路径。",
}


class _BearerMiddleware:
    """为本机 MCP Streamable HTTP 端点增加独立的 Bearer 校验。"""

    def __init__(self, app, token: str):
        self.app = app
        self.token = token.encode("ascii")

    async def __call__(self, scope, receive, send):
        if scope.get("type") == "http" and scope.get("path", "").startswith("/mcp"):
            supplied = dict(scope.get("headers", [])).get(b"authorization", b"")
            expected = b"Bearer " + self.token
            if not secrets.compare_digest(supplied, expected):
                body = b'{"error":"unauthorized"}'
                await send({"type": "http.response.start", "status": 401, "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode("ascii"))]})
                await send({"type": "http.response.body", "body": body})
                return
        await self.app(scope, receive, send)


class McpServerService:
    """将桌面端已有 Pro 桥接能力以 MCP 协议提供给本机助手。"""

    def __init__(self, bridge):
        self.bridge = bridge
        self._lock = threading.RLock()
        self._thread: threading.Thread | None = None
        self._server: uvicorn.Server | None = None
        self._mcp: FastMCP | None = None
        self._token = ""
        self._port = 0
        self._started = False
        self._error = ""

    @property
    def running(self) -> bool:
        with self._lock:
            return bool(self._started and self._server and not self._server.should_exit)

    @property
    def token(self) -> str:
        with self._lock:
            return self._token

    def status(self) -> dict[str, Any]:
        with self._lock:
            return {
                "running": self.running,
                "host": "127.0.0.1",
                "port": self._port if self._started else 0,
                "endpoint": f"http://127.0.0.1:{self._port}/mcp" if self._started else "",
                "error": self._error,
            }

    def start(self) -> dict[str, Any]:
        with self._lock:
            if self.running:
                return self.status()
            self._error = ""
            self._started = False
            database = getattr(self.bridge, "database", None)
            if database:
                try:
                    database.recover_interrupted_mcp_operations()
                except Exception as exc:
                    self._error = f"操作状态恢复失败：{type(exc).__name__}: {str(exc)[:200]}"
            try:
                preferred_port = int(database.get_setting("plugin_mcp_port", "0")) if database else 0
            except (TypeError, ValueError):
                preferred_port = 0
            self._port = self._reserve_port(preferred_port)
            if database and self._port != preferred_port:
                database.set_setting("plugin_mcp_port", str(self._port))
            token = database.credentials.get("plugin_mcp_token") if database else None
            if not token:
                token = secrets.token_urlsafe(32)
                if database:
                    database.credentials.set("plugin_mcp_token", token)
            self._token = token
            self._mcp = self._create_server()
            app = self._mcp.streamable_http_app()
            app.add_middleware(_BearerMiddleware, token=self._token)
            config = uvicorn.Config(app, host="127.0.0.1", port=self._port, log_config=None, access_log=False, lifespan="on")
            self._server = uvicorn.Server(config)
            self._thread = threading.Thread(target=self._serve, name="XiaoYuMcpServer", daemon=True)
            self._thread.start()

        deadline = time.monotonic() + 8
        while time.monotonic() < deadline:
            with self._lock:
                if self._server and self._server.started:
                    self._started = True
                    return self.status()
                if self._error:
                    break
            time.sleep(0.05)
        with self._lock:
            if not self._error:
                self._error = "MCP 服务启动超时。"
        self.stop()
        return self.status()

    def _serve(self):
        try:
            server = self._server
            if server:
                server.run()
        except Exception as exc:
            with self._lock:
                self._error = f"{type(exc).__name__}: {str(exc)[:300]}"
                self._started = False

    def stop(self) -> None:
        with self._lock:
            server, thread = self._server, self._thread
            if server:
                server.should_exit = True
            self._started = False
            self._token = ""
            self._port = 0
            self._server = None
            self._thread = None
            self._mcp = None
        if thread and thread.is_alive() and thread is not threading.current_thread():
            thread.join(timeout=3)

    @staticmethod
    def _reserve_port(preferred: int = 0) -> int:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
            try:
                probe.bind(("127.0.0.1", preferred if 1024 <= preferred <= 65535 else 0))
            except OSError:
                probe.bind(("127.0.0.1", 0))
            return int(probe.getsockname()[1])

    def _create_server(self) -> FastMCP:
        mcp = FastMCP(
            "小鱼智能 ArcGIS Pro",
            instructions="读取当前 ArcGIS Pro 工程上下文、搜索地理处理工具并生成待确认的工具计划。所有工程或数据修改必须由 ArcGIS Pro 插件的对话确认卡确认。",
            host="127.0.0.1",
            port=self._port,
            streamable_http_path="/mcp",
            stateless_http=True,
            json_response=True,
            log_level="ERROR",
        )

        @mcp.tool()
        def get_project_context() -> dict[str, Any]:
            """读取 ArcGIS Pro 当前工程、地图、坐标系、范围、比例尺、图层字段、布局和书签摘要。"""
            state = self.bridge.status()
            return {key: state.get(key, default) for key, default in {
                "connected": False, "version": "", "project": "", "map": "", "spatial_reference": "",
                "scale": 0, "extent": "", "layers": [], "layer_details": [], "layer_fields": {},
                "layouts": [], "bookmarks": [], "layout_text_elements": {},
            }.items()}

        @mcp.tool()
        def search_geoprocessing_tools(query: str = "", toolbox: str = "", page: int = 1, page_size: int = 30) -> dict[str, Any]:
            """搜索当前 ArcGIS Pro ArcPy 环境可见的地理处理工具。"""
            if len(query) > 240 or len(toolbox) > 100 or page < 1 or not 10 <= page_size <= 60:
                raise ValueError("搜索条件超出允许范围。")
            return self.bridge.search_tools(query, toolbox, page, page_size)

        @mcp.tool()
        def describe_geoprocessing_tool(name: str) -> dict[str, Any]:
            """读取已登记地理处理工具的说明和实际参数定义。"""
            name = str(name).strip()
            if not name or len(name) > 260:
                raise ValueError("工具名称无效。")
            return self.bridge.describe_tool(name)

        @mcp.tool()
        def list_pro_actions() -> list[dict[str, str]]:
            """列出本插件实际注册的地图、图层、符号系统、布局和工程操作及参数名。"""
            return [{"action_id": action_id, "description": _PRO_ACTION_DESCRIPTIONS[action_id]}
                    for action_id in sorted(_PRO_ACTION_IDS)]

        @mcp.tool()
        def prepare_geoprocessing_tool(name: str, parameters: dict[str, str], queue_for_pro: bool = True) -> dict[str, Any]:
            """校验参数并提交 Pro 确认卡；外部 MCP 默认投递到 Pro，桌面内置助手可只生成计划。"""
            if not isinstance(parameters, dict) or len(parameters) > 80:
                raise ValueError("工具参数格式无效。")
            metadata = self.bridge.describe_tool(str(name).strip())
            definitions = metadata.get("parameters", [])
            allowed = {str(item.get("name", "")): item for item in definitions if item.get("direction") != "Derived"}
            unknown = sorted(set(map(str, parameters)) - set(allowed))
            if unknown:
                raise ValueError("包含工具未声明的参数：" + "、".join(unknown[:10]))
            normalized = {key: str(value)[:4000] for key, value in parameters.items()}
            missing = [str(item.get("display_name") or item.get("name")) for item in definitions
                       if item.get("direction") != "Derived" and item.get("parameter_type") == "Required"
                       and not normalized.get(str(item.get("name", "")), str(item.get("value", ""))).strip()]
            if missing:
                raise ValueError("缺少必填参数：" + "、".join(missing[:20]))
            operation_id = secrets.token_urlsafe(18)
            operation = {"operation_id": operation_id, "state": "pending_confirmation", "tool_id": metadata.get("tool_id", ""),
                         "arcpy_name": metadata.get("arcpy_name", ""), "parameters": normalized, "created_at": time.time(),
                         "tool_metadata": metadata}
            result = {key: value for key, value in operation.items() if key != "tool_metadata"} | {
                "summary": f"运行 ArcGIS Pro 工具「{metadata.get('tool_id', name)}」",
                "steps": ["读取当前 Pro 工具参数", "在 Pro 对话中核对并确认", "调用 Pro 原有地理处理执行器"],
                "tool_metadata": metadata,
            }
            if queue_for_pro:
                self._dispatch_operation(operation, "geoprocessing", {"tool_id": operation["tool_id"], "summary": result["summary"],
                    "parameters": normalized, "steps": result["steps"], "tool_metadata": metadata,
                    "mcp_operation_id": operation_id}, result["summary"])
                result["state"] = operation["state"]
                result["task_id"] = operation.get("task_id", "")
            return result

        @mcp.tool()
        def prepare_pro_action(action_id: str, arguments: dict[str, Any], summary: str = "", queue_for_pro: bool = True) -> dict[str, Any]:
            """提交已注册的 Pro 操作。先调用 list_pro_actions 查 action_id 和参数；任何修改都必须在 Pro 插件确认卡中确认。"""
            action_id = str(action_id).strip()
            if action_id not in _PRO_ACTION_IDS:
                raise ValueError("该 Pro 操作尚未注册为受支持能力。")
            if not isinstance(arguments, dict) or len(arguments) > 40:
                raise ValueError("操作参数必须是最多 40 个字段的对象。")
            encoded = json.dumps(arguments, ensure_ascii=False, separators=(",", ":"))
            if len(encoded) > 32000:
                raise ValueError("操作参数过大。")
            operation_id = secrets.token_urlsafe(18)
            title = str(summary).strip()[:500] or f"执行 ArcGIS Pro 操作：{action_id}"
            operation = {"operation_id": operation_id, "state": "pending_confirmation", "action_id": action_id,
                         "summary": title, "arguments": arguments, "created_at": time.time()}
            plan = {"action_id": action_id, "summary": title, "arguments": arguments,
                    "mcp_operation_id": operation_id}
            result = {"operation_id": operation_id, "state": "pending_confirmation", "action_id": action_id,
                      "summary": title, "steps": ["计划已送到 ArcGIS Pro 插件", "在插件对话中核对并确认", "由 Pro SDK 执行并回传结果"]}
            if queue_for_pro:
                self._dispatch_operation(operation, "pro_action", {"ui_action": plan}, title)
                result["state"] = operation["state"]
                result["task_id"] = operation.get("task_id", "")
            return result

        @mcp.tool()
        def get_operation_status(operation_id: str) -> dict[str, Any]:
            """查询本地数据库中的持久化操作状态、最近事件和输出。"""
            database = getattr(self.bridge, "database", None)
            if database:
                database.expire_mcp_operations()
            operation = database.get_mcp_operation(str(operation_id).strip()[:64]) if database else None
            if not operation:
                return {"operation_id": str(operation_id).strip()[:64], "state": "unknown"}
            return {key: operation.get(key) for key in (
                "operation_id", "state", "operation_type", "task_id", "summary", "created_at", "updated_at",
                "expires_at", "delivery_attempts", "retry_count", "result", "error", "output_path", "cancel_requested", "events"
            )}

        @mcp.tool()
        def cancel_operation(operation_id: str) -> dict[str, Any]:
            """取消待确认操作，或向运行中的 Pro 操作发出尽力停止请求。"""
            database = getattr(self.bridge, "database", None)
            if not database:
                raise RuntimeError("桌面端任务数据库不可用。")
            return database.request_cancel_mcp_operation(str(operation_id).strip()[:64])

        @mcp.tool()
        def retry_operation(operation_id: str) -> dict[str, Any]:
            """安全重试尚未开始执行且未过期的投递失败操作。"""
            database = getattr(self.bridge, "database", None)
            if not database:
                raise RuntimeError("桌面端任务数据库不可用。")
            return database.retry_mcp_operation(str(operation_id).strip()[:64])

        return mcp

    def _dispatch_operation(self, operation: dict[str, Any], operation_type: str, plan: dict[str, Any], task_name: str) -> None:
        database = getattr(self.bridge, "database", None)
        if database is None:
            raise RuntimeError("桌面端任务数据库不可用，无法持久化 Pro 操作。")
        plan = {**plan, "mcp_operation_id": operation["operation_id"]}
        task_id = database.create_mcp_operation(
            operation["operation_id"], operation_type, plan, task_name,
            "ArcGIS Pro · " + str(task_name)[:100], str(task_name)[:1000], 1800,
        )
        operation["task_id"] = task_id
        operation["state"] = "queued"
