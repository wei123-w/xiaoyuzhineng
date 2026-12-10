# ArcGIS Pro 本机 MCP 接入实施计划

> **执行说明：** 按任务逐项实施；每项完成后检查编译与兼容性。现有工作区没有 Git 元数据，因此不执行提交步骤。

**目标：** 在不更改原有桥接接口、对话和 Pro 操作能力的前提下，增加本机 MCP 服务与桌面助手 MCP 客户端，让助手能以标准协议发现并调用已注册的 Pro 能力。

**架构：** 使用官方 Python MCP SDK，通过独立的本机 Streamable HTTP 端点承载 MCP；桌面端的 MCP 服务调用既有 `PluginBridge` 业务方法和 Pro 命令队列。内置助手从 MCP 客户端发现工具并纳入现有模型工具调用循环；旧工具计划处理作为兼容回退。会修改工程或数据的调用先形成现有对话确认卡，只有用户确认后才进入 Pro 命令队列。

**技术栈：** Python 3.11+、官方 `mcp` Python SDK 1.x Streamable HTTP 接口、现有 PySide6 桌面端、现有本机 HTTP 桥接、ArcGIS Pro SDK 地理处理执行接口。

## 全局约束

- 不删除、改名或改变既有 `/api/v1/...` 路由及其数据结构。
- MCP 服务仅绑定 `127.0.0.1`，通过 `Authorization: Bearer` 使用独立随机令牌；不得在日志或聊天记录输出令牌。
- MCP 不开放任意脚本、命令行或任意文件读写工具。
- 修改工程、图层、布局或数据的操作必须经现有对话内确认卡确认。
- MCP 启动或调用失败时，旧对话及桥接路径继续可用。
- 不声称控制尚未注册或 Pro SDK 未开放的功能。

---

## 文件结构

- `pyproject.toml`：加入官方 MCP SDK 运行依赖。
- `xiaoyu_gis/services/mcp_server.py`：定义 MCP 工具、参数校验、本机服务生命周期和工具结果格式。
- `xiaoyu_gis/services/mcp_client.py`：连接本机 MCP 端点、发现工具、把 MCP 工具模式转换为现有模型工具模式并调用。
- `xiaoyu_gis/services/plugin_bridge.py`：保留所有现有路由和工具解析；增加 MCP 服务创建/停止挂接点，以及模型工具调用与原计划工具并行的接入。
- `xiaoyu_gis/ui/pages/gis_plugin.py`：随桌面桥接启动和停止 MCP 服务，显示 MCP 状态且不阻塞界面。
- `arcgis_pro_addin/XiaoYuPane.xaml.cs`：只有当现有命令结果不足以表达“等待确认”状态时，增加兼容的确认结果字段；不改原命令格式。
- `docs/superpowers/specs/2026-12-06-local-mcp-arcgis-pro-design.md`：保持已通过的设计基线；若实现细节变化，只补充兼容性说明。

---

### 任务一：加入 MCP 服务与本机生命周期

**文件：**

- 修改：`pyproject.toml`
- 新建：`xiaoyu_gis/services/mcp_server.py`
- 修改：`xiaoyu_gis/services/plugin_bridge.py`
- 修改：`xiaoyu_gis/ui/pages/gis_plugin.py`

**接口：**

- `McpServerService(bridge)` 提供 `start() -> dict`、`stop() -> None`、`status() -> dict`。
- `start()` 在独立后台线程启动 MCP Streamable HTTP 服务，绑定回环地址的可用端口，生成服务专用随机令牌。
- `PluginBridge` 对外提供 `start_mcp()`、`stop_mcp()`、`mcp_status()`，不改 `start()` 返回旧桥接端口的行为。
- `GisPluginPage.start_and_launch()` 启动旧桥接后启动 MCP；停止桥接时先停 MCP，再按当前逻辑停止 HTTP 服务。

- [ ] 将官方 MCP SDK 作为运行依赖写入 `pyproject.toml`，约束为 `mcp>=1.9.4,<2.0`，使用已安装的 `FastMCP`、`ClientSession` 和 Streamable HTTP 接口，不添加调试命令行扩展。
- [ ] 通过 `FastMCP.streamable_http_app()` 创建应用，在 ASGI 请求中间件校验随机 `Bearer` 令牌；用 `uvicorn.Server` 在独立线程启动并等待服务启动结果。
- [ ] 实现服务状态、线程启动握手、端口占用错误和可重复停止；后台启动失败时 `PluginBridge.start()` 原有结果仍成功返回，MCP 状态记录为不可用。
- [ ] 确认旧 `PluginBridge.start()`、`stop()`、`running`、`port` 的既有语义未改变。
- [ ] 用 `python -m py_compile` 检查新增及修改的 Python 文件。

### 任务二：注册安全的 MCP 工具

**文件：**

- 修改：`xiaoyu_gis/services/mcp_server.py`
- 修改：`xiaoyu_gis/services/plugin_bridge.py`

**接口：**

- 首批工具名及参数固定为：
  - `get_project_context()`：无参数，读取 `bridge.status()` 当前工程摘要。
  - `search_geoprocessing_tools(query: str = "", toolbox: str = "", page: int = 1, page_size: int = 30)`：调用 `bridge.search_tools()`，限制查询长度 240、分类 100、页数正整数、页大小 10 至 60。
  - `describe_geoprocessing_tool(name: str)`：调用 `bridge.describe_tool()`，限制名称 260 字符。
  - `prepare_geoprocessing_tool(name: str, parameters: dict[str, str])`：重新读取工具元数据，过滤未声明参数，生成待确认项但不执行。
  - `get_operation_status(operation_id: str)`：读取操作状态；编号最长 64 字符。
- MCP 工具不得返回令牌、任意本机文件内容或未授权的配置密钥。

- [ ] 通过官方 MCP SDK 声明首批只读工具和参数模式。
- [ ] `prepare_geoprocessing_tool` 从当前 ArcPy 定义中校验工具名、参数名和必填参数，不接受模型传入的 `tool_id` 作为可信执行路径。
- [ ] 让地理处理计划携带随机 `operation_id`、工具 ID、参数、摘要和创建时间，用于查询状态；服务重启后旧编号失效，不增加可绕过 Pro 确认卡的执行接口。
- [ ] 所有离线、工具目录错误、参数无效和工具不存在的响应均使用结构化错误内容，不冒充成功。

### 任务三：连接内置助手并保留旧工具调用

**文件：**

- 新建：`xiaoyu_gis/services/mcp_client.py`
- 修改：`xiaoyu_gis/services/plugin_bridge.py`
- 修改：`xiaoyu_gis/services/mcp_server.py`

**接口：**

- `McpClient.list_tools() -> list[dict]` 使用 `streamablehttp_client()` 与 `ClientSession` 返回 MCP 工具名称、描述及参数模式。
- `McpClient.call_tool(name, arguments) -> dict` 使用 `ClientSession.call_tool()` 返回 MCP 工具结构化结果。
- MCP 发现失败时返回不可用状态，由当前模型工具生成路径继续工作。
- 首次模型调用可以调用 `prepare_geoprocessing_tool`；该调用只产生确认计划，不执行 Pro 工具。

- [ ] 将本机 MCP 服务专用令牌通过内存对象传递给内置客户端，不写入配置文件或日志。
- [ ] 将 MCP 工具模式映射到现有 `stream_chat(..., tools=...)` 的工具结构；工具名加入固定前缀 `mcp__xiaoyu__`，避免与 `pro_ui_action`、`pro_gis_plan` 冲突。
- [ ] 解析 MCP 工具调用参数并调用 MCP 客户端；只读工具结果回填模型工具结果，供模型继续回答。
- [ ] 写入工具的准备结果转换为当前 `/api/v1/chat` 响应可承载的待确认计划，交给现有对话卡片；模型工具调用本身不触发 Pro 命令。
- [ ] MCP 客户端连接失败、超时或返回不可解析内容时，记录去敏错误并保留既有工具计划机制。
- [ ] 限制单次对话 MCP 调用轮数为 4，单工具响应最大 64 KB，避免递归调用和上下文膨胀。

### 任务四：确认后执行及状态回传

**文件：**

- 修改：`xiaoyu_gis/services/plugin_bridge.py`
- 修改：`arcgis_pro_addin/XiaoYuPane.xaml.cs`

**接口：**

- MCP 计划生成只回传现有 Pro 对话确认卡；用户确认后由 Pro 插件原有执行链建立任务、执行并上报结果。
- `get_operation_status(operation_id)` 查询既有任务记录，或返回 `unknown`；不得因 MCP 工具调用自行宣告已排队或已成功。

- [ ] 将 MCP 待确认计划映射到现有 `CreateInlineConfirmation`/插件操作确认卡，不另开系统窗口。
- [ ] MCP 工具计划被模型选中后返回可被现有插件识别的 `tool_metadata` 和参数，未经 Pro 对话确认卡不得执行。
- [ ] 通过既有 `/api/v1/tasks`、任务结束接口和数据库读取执行结果；Pro 离线或无对应任务时明确返回未知/离线状态。
- [ ] 保留现有执行失败、取消、空结果消息和历史记录路径，不重复创建任务记录。

### 任务五：打包、兼容检查和运行说明

**文件：**

- 修改：`README.md`
- 如新增配置项，仅修改：`xiaoyu_gis/config.py` 与 `xiaoyu_gis/ui/pages/gis_plugin.py`

- [ ] 确认项目依赖安装可解析，Python 文件通过语法编译。
- [ ] 使用 `dotnet publish arcgis_pro_addin/XiaoYuGIS.AddIn.csproj -c Release -o dist/addin_build` 确认 Pro 加载项仍能发布。
- [ ] 对比旧 `/api/v1/health`、`/api/v1/commands`、`/api/v1/config`、`/api/v1/chat`、`/api/v1/context` 路由输入输出处理，确认未被 MCP 端点覆盖。
- [ ] 在桌面端检查 MCP 服务启动/停止状态；用 MCP Inspector 或官方客户端枚举工具，并验证读取上下文、工具搜索、工具参数描述。
- [ ] 在 ArcGIS Pro 运行一个可逆、低风险的工具：取消确认后不执行；确认后执行并通过状态查询拿到 Pro 结果。
- [ ] 断开 Pro、停止 MCP、重启桌面端三种情况下分别确认旧对话和桥接可用。
- [ ] 发布包只携带桌面 Python 依赖和既有 Pro 加载项文件，不把令牌或运行时状态打入分发包。

## 计划自检

- 规格中的兼容要求对应任务一、任务三和任务五；安全与确认要求对应任务二和任务四；首批能力对应任务二；错误与状态对应任务四。
- 参数限制、工具名称、端口绑定、调用轮数和响应大小均为明确值，没有留待实现者猜测的占位内容。
- MCP 服务使用 Streamable HTTP，桌面内置助手作为客户端；现有 Pro 插件仍是所有工程操作的执行端。
- 本工作区没有 Git 元数据，计划不包含提交步骤；修改只发生在列出的桌面桥接、MCP 服务/客户端和必要的插件状态回传文件。
