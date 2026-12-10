# 桌面端与 ArcGIS Pro 脚本库同步实施计划

> **执行说明：** 本计划在当前共享工作区顺序内联执行。工作区没有 Git 元数据；按仓库约束不新增或运行测试，只运行 Python 语法检查和 .NET 发布构建。每个任务完成后检查受影响文件与接口。

**目标：** 建立桌面端与 ArcGIS Pro 插件共用的 SQLite Python 脚本库，使插件对话生成的脚本自动保存为草稿，经用户确认后由 ArcPy 环境运行，并实时回传日志和状态。

**架构：** SQLite 是唯一脚本数据源；现有 `PluginBridge` 认证 API 为桌面端和 Pro 插件提供脚本读写。桌面脚本页管理同一脚本记录，插件对话展示代码、确认运行并将执行输出写回。原工具计划、对话、任务历史与桥接接口保持兼容。

**技术栈：** Python 3.11+、SQLite、PySide6、现有 `PluginBridge` HTTP API、ArcGIS Pro .NET 8 插件、ArcPy 独立进程。

## 全局约束

- 每条脚本源码最多 1 MiB；单次执行输出最多保留 256 KiB。
- 脚本状态仅为 `draft`、`running`、`succeeded`、`failed`、`canceled`。
- 仅由本机认证桥接读写脚本库；不暴露新的未授权服务或 API 密钥。
- 插件执行前必须在对话内展示完整代码并由用户确认；取消不启动进程。
- 插件脚本使用当前配置的 `_arcpyPython`，在独立进程中运行并支持停止。
- 桌面端以 1 秒周期同步脚本列表和当前脚本日志；离线时保留本地编辑内容并显示未同步状态。
- 不改变现有对话响应字段、Pro 操作确认、工具调用和任务历史接口语义。
- 遵守本项目工作区约束：不新增或运行测试；使用编译和发布构建验证。

---

### 任务一：持久化脚本数据模型

**文件：**

- 修改：`xiaoyu_gis/database.py`

**接口：**

- `list_python_scripts()` 返回不含源码的脚本元信息列表。
- `get_python_script(script_id)` 返回源码、状态、输出和时间戳；不存在时返回 `None`。
- `save_python_script(script_id, name, code, source="desktop")` 新建或更新记录并返回完整脚本。
- `update_python_script_state(script_id, state, output="", task_id=None, append_output=False)` 更新状态和输出，最多保留 256 KiB。
- `delete_python_script(script_id)` 拒绝删除运行中的脚本并返回删除结果。

- [x] 在 `Database.initialize()` 中创建 `python_scripts` 表，字段使用规格定义的编号、名称、源码、来源、状态、输出、任务编号及时间戳；使用 `CREATE TABLE IF NOT EXISTS` 保证旧数据库自动升级。
- [x] 实现源码 1 MiB、名称 120 字符和输出 256 KiB 校验；脚本编号由数据库生成或校验为已存在记录。
- [x] 保存草稿时保留正在运行脚本的状态与输出；状态更新拒绝未定义状态和未知编号。
- [x] 删除时用单条条件语句阻止删除 `running` 脚本。
- [x] 运行 `python -m py_compile xiaoyu_gis/database.py` 检查语法。

### 任务二：共享桥接 API 和聊天脚本识别

**文件：**

- 修改：`xiaoyu_gis/services/plugin_bridge.py`

**接口：**

- `GET /api/v1/scripts`、`GET /api/v1/scripts/{id}`。
- `POST /api/v1/scripts` 请求体：`id?`、`name`、`code`、`source`；响应返回完整记录。
- `POST /api/v1/scripts/{id}/state` 请求体：`state`、`output`、`task_id?`、`append_output?`。
- `DELETE /api/v1/scripts/{id}`。
- `/api/v1/chat` 的新增可选字段：`script: {name, code}`；普通响应原字段保持不变。

- [x] 在 `do_GET` 路由允许列表增加脚本路由，先完成现有 Bearer 授权，再调用数据库列表或单项读取。
- [x] 在 `do_POST` 中验证请求体大小、名称、源码和脚本编号；运行状态输出采用追加方式并限制总字节数。
- [x] 在 `do_DELETE` 中禁止删除运行脚本，未知编号返回 404，数据库错误返回明确 HTTP 错误。
- [x] 新增一个模块级脚本提取函数，只识别 Python/py/ArcPy 围栏代码；当请求提及脚本生成、编写或修改且正文含完整代码时返回 `script` 字段；不从普通片段或围栏外文本提取脚本。
- [x] 为模型系统提示补充脚本生成约定：要求生成完整 Python 脚本时使用一个 Python 代码围栏，并在代码前后给出用途说明；不要求运行时不得声称已运行。
- [x] 确认已有 `/api/v1/chat` 的 `answer`、`plan`、`ui_action` 输出保持原结构；运行 `python -m py_compile xiaoyu_gis/services/plugin_bridge.py`。

### 任务三：桌面端脚本库管理

**文件：**

- 修改：`xiaoyu_gis/ui/pages/scripts.py`

**接口：**

- 页面继续支持 AI 生成、导入 `.py`、导出 `.py`、确认运行和停止。
- 页面新增脚本列表，提供新建、选择、保存、改名、删除。

- [x] 增加脚本列表、名称编辑和显式保存按钮；选择脚本时从数据库载入代码及最近输出。
- [x] 新建脚本先在本地编辑器打开空白草稿，保存时调用 `save_python_script`；AI 生成结果标记为未保存，用户保存后进入库。
- [x] 既有文件打开/保存功能调整为导入编辑区与导出文件，不再替代脚本库保存。
- [x] 使用 `QTimer` 每 1 秒刷新列表；若当前脚本在编辑器内有未保存改动，不覆盖代码，只更新状态、输出和列表元数据。
- [x] 桌面端运行脚本前继续显示 `confirm_script`，新建任务并将运行状态和输出写回 `Database`；结束时更新成功、失败或取消状态。
- [x] 桥接状态由 GIS 插件页提供；未连接 Pro 不影响本地脚本库编辑，桌面本地 ArcPy 运行沿用现有 `TaskRunner`。
- [x] 运行 `python -m py_compile xiaoyu_gis/ui/pages/scripts.py` 检查语法。

### 任务四：ArcGIS Pro 对话脚本卡与实时执行

**文件：**

- 修改：`arcgis_pro_addin/XiaoYuPane.xaml.cs`

**接口：**

- 使用现有授权 HTTP 客户端向脚本 API 保存草稿、更新状态和输出。
- 聊天 API 返回 `script` 后，在当前对话中显示脚本草稿卡。

- [x] 读取 `/api/v1/chat` 响应的 `script` 字段并自动保存为插件草稿；保存失败时显示未同步错误，桥接数据库负责 1 MiB 限制。
- [x] 添加可选择、可复制的完整代码卡片和“确认运行”入口；展示 ArcPy 解释器路径及当前 Windows 用户权限提醒。
- [x] 运行入口在对话内展示现有 `CreateInlineConfirmation` 确认卡；拒绝时不启动子进程并记录取消状态。
- [x] 确认后创建现有任务历史记录，将草稿状态设为 `running`，把源码写入临时 `.py` 文件并用 `_arcpyPython` 启动独立进程。
- [x] 用异步逐行读取标准输出与错误输出，缓冲后调用状态接口追加输出；结束后更新脚本状态与任务历史。
- [x] 将停止按钮接入当前脚本进程，停止后同步取消状态；确保临时文件、进程对象和忙碌状态在 `finally` 中清理。
- [x] 在模型普通文本路径加入脚本响应处理，保留文本说明并避免重复显示裸代码。
- [x] 将“Python 脚本”插件入口改为读取共享脚本库，并可载入桌面端脚本到对话卡。

### 任务五：集成核对与说明

**文件：**

- 修改：`README.md`
- 修改：`docs/superpowers/specs/2026-12-06-shared-arcpy-scripts-design.md`

- [x] 文档说明共享脚本库、插件草稿同步、确认运行、实时日志及 Python 脚本不是权限沙箱。
- [x] 批量运行 `python -m py_compile xiaoyu_gis/database.py xiaoyu_gis/services/plugin_bridge.py xiaoyu_gis/ui/pages/scripts.py xiaoyu_gis/ui/main_window.py xiaoyu_gis/ui/pages/gis_plugin.py`。
- [x] 发布 ArcGIS Pro 插件：`dotnet publish arcgis_pro_addin/XiaoYuGIS.AddIn.csproj -c Release -o dist/addin_build`。
- [x] 生成并安装更新的 `dist/XiaoYuGIS.esriAddInX`；将 `Config.daml` 版本提升至 `1.15.0`。
- [x] 静态核对桥接授权、响应兼容、脚本大小边界、运行确认、取消、输出同步及桌面端编辑不被轮询覆盖。

## 计划自检

- 规格中的数据库、桥接、桌面管理、插件生成/确认/执行/同步、失败场景和安全限制分别对应任务一至五。
- 先实现数据库与桥接，再实现桌面和插件调用方；所有请求字段在两端统一为 `id`、`name`、`code`、`source`、`state`、`output`、`task_id`、`append_output`。
- 本计划不新增后台服务、不改变 MCP 协议、不把脚本运行开放为可绕过对话确认的工具。
- 自动化测试步骤不纳入本计划，遵从当前工作区不得自行添加或运行测试的要求；构建验证限定为 Python 语法检查与 .NET 发布。
