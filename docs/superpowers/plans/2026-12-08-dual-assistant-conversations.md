# 双模式助手与会话界面实施计划

> **执行说明：** 按任务顺序在当前工作区实施，不新增或运行自动化测试；使用语法编译、差异检查和入口静态核对。

**目标：** 保留内部 GIS 助手，新增 MCP/复制任务双模式外部助手入口，并让桌面端和 ArcGIS Pro 插件共享可维护的会话历史。

**架构：** SQLite 会话表增加模式字段，桌面端与插件通过现有桥接 API 调用同一组会话接口。桌面端和插件各自保留原生 Qt 布局，通过共享交互语义实现模式切换、会话搜索/增删改和双卡外部接入页。MCP 继续复用既有服务和 Pro 确认执行链。

**技术栈：** Python 3.11+、SQLite、PySide6、现有 ArcGIS Pro .NET 加载项与本机 HTTP/MCP 桥接。

## 全局约束

- 内部助手现有功能、旧会话、任务历史和插件桥接必须保留。
- 旧会话迁移默认 `internal`，不删除任何聊天记录。
- 删除会话必须用户确认；删除后切换到有效会话。
- Pro 工程或数据修改必须留在插件确认卡执行。
- 外部任务包不包含 API 密钥、MCP 令牌和未选择的本机文件内容。
- MCP 仅开放已注册能力；不提供任意 Python、命令行、文件系统或 UI 点击入口。
- 对话输入回车发送、Shift+回车换行；窄面板输入区固定可见。
- 不新增或运行自动化测试；运行 Python 语法编译与静态核对。

---

## 文件职责

- `xiaoyu_gis/database.py`：会话模式迁移、模式筛选、删除与活动会话清理。
- `xiaoyu_gis/services/plugin_bridge.py`：新增/扩展桥接会话查询、切换、重命名、删除接口及安全校验。
- `xiaoyu_gis/ui/pages/chat.py`：内部会话列表、模式入口、会话增删改、历史刷新同步。
- `xiaoyu_gis/ui/pages/gis_plugin.py`：MCP 状态与连接管理、外部双卡和复制任务指令。
- `arcgis_pro_addin/`：检查插件端会话客户端、历史列表和聊天面板，补充会话维护调用与紧凑布局。
- `xiaoyu_gis/ui/styles.py`：统一会话抽屉、模式页、双卡及消息交互样式。
- `README.md`：外部助手使用和会话操作说明。

## 任务一：会话数据与本机 API

**文件：** `xiaoyu_gis/database.py`、`xiaoyu_gis/services/plugin_bridge.py`

- [x] 在 `conversations` 表增加 `mode TEXT NOT NULL DEFAULT 'internal'`，`initialize()` 对旧数据库检查列并执行 `ALTER TABLE`。
- [x] `create_conversation(title='新对话', mode='internal')` 校验模式只允许 `internal`/`external`；列表接口增加可选模式筛选，消息读取仍按会话 ID。
- [x] 增加 `delete_conversation(conversation_id)`：单事务校验后删除消息和会话；若数据库活动会话被删，清空 `active_conversation_id`。
- [x] 保持旧桥接路由兼容，扩展 `/api/v1/sessions` 创建和列表的 mode 字段；新增 PATCH/DELETE `/api/v1/sessions/{id}`，操作前验证会话存在，重命名长度最多 80 字符。
- [ ] 每条桥接响应使用 `{id,title,mode,updated_at}` 会话结构；无效模式返回 400，找不到会话返回 404，禁止删除运行中的 GIS 任务（会话只含聊天，无运行状态锁）。

## 任务二：桌面端会话体验

**文件：** `xiaoyu_gis/ui/pages/chat.py`、`xiaoyu_gis/ui/styles.py`

- [ ] 将顶端历史下拉为清晰会话抽屉/列表：搜索框、按最近更新排序、当前项高亮、每项菜单含重命名与删除。
- [ ] 在聊天页增加内部/外部模式切换入口；内部页继续绑定既有 ChatWorker 与当前会话，不改变现有工具确认调用。
- [ ] 会话列表按 mode 分组刷新；新建会话创建对应 mode；首次用户消息后自动命名逻辑沿用。
- [ ] 重命名使用行内对话框或输入框；删除前显示包含会话标题的确认框。删除当前会话后加载最新剩余会话，无剩余则创建内部空会话。
- [ ] 定时同步时检测列表、标题及 active ID 变化，不因外部端删除而加载不存在会话；刷新后保留滚动位置或明确落在会话底部。
- [ ] 使用现有蓝白样式：固定宽度会话栏、细分割线、清晰 hover/selected、紧凑操作图标，窄窗口时折叠为抽屉按钮。

## 任务三：外部助手接入双卡页

**文件：** `xiaoyu_gis/ui/pages/gis_plugin.py`、`xiaoyu_gis/services/mcp_server.py`、`xiaoyu_gis/ui/styles.py`

- [ ] 将 MCP 生命周期统一交给 `PluginBridge`：开始/停止桥接时同步管理 MCP，避免 GIS 页面单独创建第二个服务实例。
- [ ] GIS 插件页增加“内部助手 / 外部助手”分段切换；外部页用两张卡片展示“连接外部助手（MCP）”和“复制任务给外部助手”。
- [ ] MCP 卡显示在线/离线、回环地址和连接说明；提供“复制配置”“重新连接”“断开”按钮。复制配置前验证 MCP 在运行，配置以当前端点、令牌生成，不在页面常驻明文展示；令牌复制后不写普通日志。
- [ ] 复制任务卡包含项目、活动地图、范围、图层、技能摘要复选项和任务描述框；默认仅选项目摘要与图层名，生成的文本明确要求外部助手提出建议、不得宣称已执行。
- [ ] 复制任务后显示成功提示，并提供清空/重生成；任务包大小限制 64 KiB，不带数据文件内容和凭据。
- [ ] 两卡使用浅蓝背景、白卡片、状态点、轻量图标及清晰主按钮，插件页在 400px 宽度下纵向堆叠。

## 任务四：ArcGIS Pro 插件会话管理和紧凑 UI

**文件：** 先定位 `arcgis_pro_addin` 中聊天 DockPane、HTTP 客户端和会话控件，再改其对应 `.cs`、`.xaml`、`.xaml.cs` 文件。

- [ ] 插件会话列表读取共享桥接会话并显示 mode 分区；内部聊天默认打开，外部模式入口呈现与桌面端同文案的双卡说明和复制任务入口。
- [ ] 插件提供新建、切换、重命名、删除；删除前使用插件内确认弹层，成功后刷新并选择有效会话。
- [ ] 桌面端和插件端通过 `/api/v1/sessions` 同步会话元数据，消息继续复用既有 `/api/v1/messages` 与 `/api/v1/sessions/{id}`。
- [ ] 窄窗使用可收起历史面板、消息区独立滚动、底部输入固定；会话行的操作按钮在悬停和键盘焦点时出现。
- [ ] 维持文本选择/复制和回车发送行为；插件线程不在 UI 线程执行网络请求，已有请求异步模式保持。

## 任务五：文档与核对

**文件：** `README.md`、本计划。

- [x] 更新双模式差异、MCP 连接配置复制步骤、复制任务包包含范围和跨端会话维护说明。
- [ ] 运行 `python -m py_compile app.py xiaoyu_gis/database.py xiaoyu_gis/services/plugin_bridge.py xiaoyu_gis/services/mcp_server.py xiaoyu_gis/ui/pages/chat.py xiaoyu_gis/ui/pages/gis_plugin.py xiaoyu_gis/ui/styles.py`。
- [ ] 静态核对旧路由未被移除，模式迁移有默认值，删除当前会话会恢复有效会话，外部任务包没有密钥字段，Pro 写入计划仍需确认卡。
- [ ] 检查插件端项目能否使用已安装 .NET SDK 编译；若当前环境不含 ArcGIS Pro SDK 依赖，记录限制，不宣称已验证插件运行。
