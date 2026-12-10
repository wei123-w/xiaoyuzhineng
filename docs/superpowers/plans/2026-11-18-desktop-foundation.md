# 小鱼智能桌面端基础版本实施计划

> **面向代码执行者：**按任务顺序逐项实现。每项完成后检查对应文件与运行行为，再进入下一项。

**目标：**在 Windows 上交付可独立启动的小鱼智能桌面基础版本，覆盖主界面、模型对话、首批真实 GIS 工具以及 ArcPy 脚本生成和受控执行。

**架构：**使用 PySide6 构建分层桌面应用，界面层通过信号接收异步任务；模型适配器只负责兼容接口通信；工具注册中心将模型请求限制为已声明 GIS 功能；GIS 后端按当前 Python 环境检测能力；ArcPy 脚本通过用户确认的独立进程执行。本地使用 SQLite 保存会话和非密钥配置，API 密钥交由系统凭据适配层。

**技术栈：**Python 3.11 或更高版本、PySide6、SQLite、HTTPX、GeoPandas/Shapely/PyProj（按支持情况安装）、ArcGIS Pro Python 环境（可选）。

## 全局约束

- 目标平台为 Windows 独立桌面应用。
- 主窗口最低目标尺寸为 1100×700，采用原型图浅蓝白四区布局。
- 仅通过 OpenAI 兼容接口连接模型，不假设任一模型支持相同工具能力。
- AI 只能调用注册工具，所有 GIS 执行及脚本执行均须用户确认。
- ArcPy 只能在检测到兼容 ArcGIS Pro Python 环境时执行。
- 网络、GIS 和脚本任务不得阻塞界面线程。
- 不支持的能力必须显示真实原因，不得伪造数据或成功结果。
- API 密钥不得明文展示或写入日志；脚本运行不宣称具备沙箱隔离。
- 当前目录不是 Git 仓库；不添加 Git 初始化或提交步骤。
- 按开发者指令，本计划不新增或执行自动化测试；以代码检查和运行观察完成必要验证。

## 当前实施记录

- 已创建项目骨架、主窗口、首页、对话、工具箱、脚本和模型设置页面。
- 已实现本地会话与模型配置存取、系统凭据适配、流式模型通信、工具调用确认、首批矢量工具、ArcPy 环境探测及子进程执行。
- 已运行 Python 模块编译检查，并启动桌面应用；当前环境的系统凭据后端可用。
- 尚未配置真实模型服务，且未提供 GIS 样本数据；模型请求和真实数据处理结果未做端到端验证。
- 当前环境没有检测到 ArcGIS Pro Python，因此无法验证真实 ArcPy 执行。
- 未新增或运行自动化测试。

---

## 文件结构

```text
小鱼智能/
├── app.py                         应用入口和启动错误提示
├── pyproject.toml                 项目元数据与依赖
├── README.md                      Windows 开发启动及能力说明
├── docs/
│   └── superpowers/
│       ├── specs/                  已确认的设计文档
│       └── plans/                  本实施计划
├── xiaoyu_gis/
│   ├── __init__.py
│   ├── config.py                  应用路径、默认值和配置模型
│   ├── database.py                SQLite 建表、会话和设置存取
│   ├── security.py                Windows 凭据存储适配
│   ├── models/
│   │   ├── provider.py            OpenAI 兼容接口数据结构
│   │   └── messages.py            会话与消息数据结构
│   ├── services/
│   │   ├── ai_client.py           异步流式聊天和连接测试
│   │   ├── conversation.py        会话编排与消息持久化
│   │   ├── task_runner.py         后台任务状态和取消
│   │   └── arcpy_runtime.py       ArcGIS Pro Python 环境探测和脚本子进程
│   ├── gis/
│   │   ├── registry.py            工具描述、参数验证和调用分发
│   │   ├── result.py              GIS 统一结果结构
│   │   └── vector_tools.py        信息读取、裁剪、缓冲、投影、几何统计、导出、基础检查
│   └── ui/
│       ├── main_window.py         主窗体及四区布局
│       ├── styles.py              浅蓝白主题
│       ├── pages/
│       │   ├── home.py            首页
│       │   ├── chat.py            对话页
│       │   ├── tools.py           GIS 工具箱
│       │   ├── scripts.py         Python 脚本工作区
│       │   └── settings.py        模型设置
│       └── dialogs/
│           ├── confirm_tool.py    工具参数和覆盖确认
│           └── confirm_script.py  脚本与解释器确认
└── resources/
    └── fish_logo.png              品牌资源（如从原型可提取）
```

## 任务 1：项目骨架、启动入口与主窗体

**文件：**`pyproject.toml`、`app.py`、`xiaoyu_gis/__init__.py`、`xiaoyu_gis/config.py`、`xiaoyu_gis/ui/main_window.py`、`xiaoyu_gis/ui/styles.py`、`xiaoyu_gis/ui/pages/home.py`、`xiaoyu_gis/ui/pages/chat.py`、`xiaoyu_gis/ui/pages/tools.py`、`xiaoyu_gis/ui/pages/scripts.py`、`xiaoyu_gis/ui/pages/settings.py`。

- [ ] 定义 Python 包及 PySide6 依赖，建立应用目录和页面类。
- [ ] 实现启动入口、主窗体四区布局、侧栏导航和五个页面切换。
- [ ] 应用原型图浅蓝白配色，窗口可缩放，最低尺寸设为 1100×700。
- [ ] 对尚未实现的二阶段功能显示“开发中”，不提供假数据。
- [ ] 运行 `python app.py`，人工确认窗口启动、页面切换和缩放布局正常。

## 任务 2：本地数据库和密钥保存

**文件：**`xiaoyu_gis/database.py`、`xiaoyu_gis/security.py`、`xiaoyu_gis/models/provider.py`、`xiaoyu_gis/models/messages.py`、`xiaoyu_gis/config.py`。

- [ ] 定义 SQLite 数据库路径和启动时的幂等建表逻辑，创建 providers、conversations、messages、settings、tasks 表。
- [ ] 定义模型服务配置字段：名称、基础地址、模型标识、密钥引用、超时、默认标记。
- [ ] 实现 Windows 系统凭据适配；凭据值不得进入 SQLite 或日志。无可用安全存储时返回明确错误，不回退明文写盘。
- [ ] 实现设置、会话及消息的增删查改函数，统一使用参数化 SQL。
- [ ] 在设置页显示保存状态和安全存储不可用时的说明。
- [ ] 启动应用并通过界面保存、重启后查看非密钥配置仍在，检查密钥字段始终遮蔽。

## 任务 3：模型配置、连接测试和流式对话

**文件：**`xiaoyu_gis/services/ai_client.py`、`xiaoyu_gis/services/conversation.py`、`xiaoyu_gis/services/task_runner.py`、`xiaoyu_gis/ui/pages/settings.py`、`xiaoyu_gis/ui/pages/chat.py`、`xiaoyu_gis/models/messages.py`。

- [ ] 实现基于 HTTPX 的兼容聊天接口客户端；支持超时、取消、流式文本增量和连接错误归一化。
- [ ] 实现连接测试，不将密钥写进异常、日志或界面反馈。
- [ ] 设置页实现服务地址、模型标识、密钥、超时、默认模型编辑、保存和测试按钮。
- [ ] 对话页实现新会话、多轮消息、流式显示、停止生成、复制消息及本地自动保存。
- [ ] 用户未配置模型时，禁用发送并提示到设置页配置；本地 GIS 页面保持可用。
- [ ] 运行应用完成一次连接测试和多轮交互；确认生成过程中界面仍响应且停止按钮有效。

## 任务 4：GIS 工具注册和首批矢量工具

**文件：**`xiaoyu_gis/gis/result.py`、`xiaoyu_gis/gis/registry.py`、`xiaoyu_gis/gis/vector_tools.py`、`xiaoyu_gis/ui/pages/tools.py`、`xiaoyu_gis/ui/dialogs/confirm_tool.py`、`xiaoyu_gis/services/task_runner.py`。

- [ ] 定义统一 GIS 结果结构：成功状态、摘要、输出路径、消息、耗时、错误。
- [ ] 定义带参数结构、输入输出说明和执行函数的注册工具协议；拒绝未注册工具及未知参数。
- [ ] 在运行环境检测 GeoPandas、Shapely、PyProj 能力；缺少依赖时按工具展示不可用原因。
- [ ] 实现矢量信息读取、Clip、Buffer、坐标投影、面积/长度计算、格式导出和基础检查；输出为新文件，覆盖必须确认。
- [ ] 工具箱提供文件选择、参数编辑、执行按钮和结果展示；后台执行，支持取消并保持界面响应。
- [ ] 人工选择支持的矢量数据逐一执行工具，确认产生可打开的真实输出或准确错误说明。

## 任务 5：AI 注册工具调用和用户确认流程

**文件：**`xiaoyu_gis/services/ai_client.py`、`xiaoyu_gis/services/conversation.py`、`xiaoyu_gis/gis/registry.py`、`xiaoyu_gis/ui/pages/chat.py`、`xiaoyu_gis/ui/dialogs/confirm_tool.py`。

- [ ] 向模型提供当前可用工具的 JSON Schema 描述；无工具调用能力时允许普通对话并隐藏工具执行预期。
- [ ] 解析模型工具调用请求，只接受工具注册表中已登记的名称。
- [ ] 对参数执行严格结构校验和路径校验，不执行模型提供的任意代码或命令。
- [ ] 在对话中展示工具、参数、输入输出路径、覆盖风险和确认/取消按钮。
- [ ] 用户确认后执行，返回真实工具结果给模型继续回答；取消后告知模型和用户任务未执行。
- [ ] 人工检查未知工具、缺失参数和取消操作均不会触发 GIS 函数。

## 任务 6：ArcPy 环境探测和脚本工作区

**文件：**`xiaoyu_gis/services/arcpy_runtime.py`、`xiaoyu_gis/ui/pages/scripts.py`、`xiaoyu_gis/ui/dialogs/confirm_script.py`、`xiaoyu_gis/services/task_runner.py`、`xiaoyu_gis/ui/pages/chat.py`。

- [ ] 探测常见 ArcGIS Pro 安装位置和用户配置的 Python 解释器，并通过子进程检查 `arcpy` 导入能力与版本。
- [ ] 脚本页实现自然语言生成、代码编辑、打开/保存脚本、解释器状态、日志面板和停止运行。
- [ ] 生成脚本只作为待审核文本，运行前展示完整代码、解释器、工作目录和确认提示。
- [ ] 通过 `subprocess.Popen` 独立启动脚本，异步读取标准输出/错误，支持超时和终止进程树。
- [ ] 仅依据进程返回码、日志和实际输出文件报告状态；无兼容环境时禁用执行。
- [ ] 在有/无 ArcGIS Pro 环境分别检查提示与运行状态；若当前机器无环境，记录无法完成实机 ArcPy 验收的限制。

## 任务 7：收尾、使用说明和整体人工验收

**文件：**`README.md`、`pyproject.toml` 及确有必要的源文件。

- [ ] 写明 Python 版本、依赖安装、启动方式、模型设置、GIS 工具的格式限制和 ArcPy 环境要求。
- [ ] 核对设计文档全部验收项是否有对应实现和可见状态。
- [ ] 从干净终端启动，检查首页、模型未配置空态、工具依赖状态、脚本环境状态和退出行为。
- [ ] 检查日志和本地数据库中没有明文密钥；检查覆盖确认、取消、超时和错误提示路径。
- [ ] 汇总完成项、受机器环境限制的能力和启动命令。

## 计划自检

- **规格覆盖：**界面、模型配置、多轮流式对话、工具注册与确认、首批独立 GIS 处理、ArcPy 检测及执行、持久化、安全和使用说明均对应到任务。
- **占位检查：**各任务明确列出文件、实现动作和人工检查步骤；没有 TBD/TODO 或泛化的“添加错误处理”。
- **接口一致性：**模型层不直接执行 GIS；工具协议经注册表验证；ArcPy 入口由运行时探测服务提供。
- **范围检查：**没有把 Agent、工作流、知识库、插件端或正式安装升级纳入本期。
