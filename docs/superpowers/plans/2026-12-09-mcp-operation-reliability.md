# MCP 操作可靠性实施计划

> **执行方式：** 在当前会话内按任务顺序实施；每个阶段完成后做静态审阅与构建检查。

**目标：** 让桌面端与 ArcGIS Pro 重启后仍能恢复 MCP 操作状态，并提供可靠投递、回执、过期、取消、受限重试和去重。

**架构：** SQLite 持久化操作和事件；PluginBridge 为 MCP 操作提供可恢复领取与确认回执，同时保留普通命令旧通道；Pro 插件按操作编号处理、展示确认卡并更新状态。MCP 服务提供状态、取消和安全重试工具。

**技术栈：** Python、SQLite、MCP Streamable HTTP、ArcGIS Pro SDK / WPF、.NET 8。

## 全局约束

- 所有工程与数据修改仍必须经 ArcGIS Pro 插件确认卡确认。
- MCP 操作待确认 30 分钟后过期。
- 同一 `operation_id` 幂等；已经进入执行态的操作不得自动重放。
- 普通聊天、现有非 MCP 命令与已有任务记录保持兼容。
- 运行中取消仅尽力停止，不承诺撤销已经发生的数据修改。
- 本任务不新增或运行自动化测试；完成 Python 语法检查、.NET 插件发布构建及静态检查。

---

### 任务一：建立持久化操作与事件模型

**文件：**
- 修改：`xiaoyu_gis/database.py`

**接口：**
- 增加幂等迁移：`mcp_operations`、`mcp_operation_events`。
- 增加 `create_mcp_operation`、`get_mcp_operation`、`list_pending_mcp_operations`、`transition_mcp_operation`、`claim_mcp_operation`、`cancel_mcp_operation`、`retry_mcp_operation`。
- 状态转换必须在 SQLite 事务中校验当前状态并写入事件。

- [x] 创建操作与初始事件在同一事务提交；操作编号唯一。
- [x] 持久化载荷、任务编号、尝试次数、状态时间戳、确认截止时间、结果/错误/输出路径。
- [x] 实现合法状态转换校验和事件查询。
- [x] 实现 30 分钟过期、最多 3 次未收件投递重试与同编号幂等领取；Pro 重启后可重建未过期确认卡。
- [x] 仅未执行的投递失败允许人工重试；执行中断标记为 `needs_reconciliation`。

### 任务二：将 MCP 命令队列改为可恢复投递

**文件：**
- 修改：`xiaoyu_gis/services/plugin_bridge.py`

**接口：**
- MCP 操作由数据库恢复与领取；`_commands` 继续只承载旧式普通命令。
- 新增已认证接口供插件领取 MCP 操作、回执收件、确认和完成状态、取消请求。

- [x] 新增 MCP 操作领取逻辑，不让轮询直接删除尚未确认收到的操作。
- [x] Pro 回复收件回执后写入 `received`；计划显示后可转为 `awaiting_confirmation`。
- [x] 按操作编号确认、取消、完成和写入状态事件；重复请求安全返回。
- [x] 每次领取时处理过期操作，并在 Pro 恢复连接后领取未完成操作。
- [x] 保持现有 `/api/v1/commands` 与 `/api/v1/command-result` 普通命令语义。

### 任务三：持久化 MCP 操作生命周期和管理工具

**文件：**
- 修改：`xiaoyu_gis/services/mcp_server.py`

**接口：**
- `get_operation_status(operation_id)` 改为读取数据库。
- 新增 `cancel_operation(operation_id)`、`retry_operation(operation_id)`。
- 创建 `prepare_geoprocessing_tool` 与 `prepare_pro_action` 时先持久化操作及任务，再投递。

- [x] 移除进程内 `_operations`；数据库为状态唯一事实源。
- [x] 校验状态迁移，返回时间、尝试次数、最近事件、错误和输出路径。
- [x] 取消仅对可取消状态生效；运行中请求插件协作取消。
- [x] 重试只接受尚未运行且未过期的投递失败操作。
- [x] MCP 服务重启后从数据库恢复 pending 操作。

### 任务四：让 Pro 插件先回执、再确认和执行

**文件：**
- 修改：`arcgis_pro_addin/XiaoYuPane.xaml.cs`
- 修改：`arcgis_pro_addin/Config.daml`

**接口：**
- 插件从新领取接口拉取 MCP 操作；向桥接回传 `received`、`awaiting_confirmation`、`running` 和终态。
- 插件维护运行中操作编号集合，防止重复卡片和重复执行。

- [x] 领取操作后立即回执，避免等待用户确认时被误判为投递失败。
- [x] 确认卡等待期间保留 30 分钟截止时间，过期后拒绝执行并移除确认卡。
- [x] 确认前取消可关闭卡并回报；执行中取消通过现有取消令牌尽力停止。
- [x] 执行开始前持久化 `running`；成功/失败/取消回报均幂等。
- [x] Pro 重启后重新显示尚未过期的确认项；执行中的不确定操作不自动重放。
- [x] 提升插件版本至 `1.20.0` 并发布 `.esriAddInX`。

### 任务五：文档同步与交付核验

**文件：**
- 修改：`README.md`
- 修改：`docs/superpowers/specs/2026-12-09-mcp-operation-reliability-design.md`

- [x] 更新 MCP 工具、状态语义和重启恢复说明。
- [x] 运行 `python -m py_compile` 检查改动的 Python 模块。
- [x] 运行 `dotnet publish` 编译 ArcGIS Pro 加载项。
- [x] 核验 `.esriAddInX` 内容、清单版本、关键程序集和压缩包完整性。
- [x] 生成安装包供用户安装；不自动重启桌面端或 Pro。
