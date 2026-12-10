# Part 11 制图效果修改 — 完整详细内容

> 本文档是 skill.md 中 Part 11 的完整展开版本。包含修改决策树、POI密度处理协议（路线A/B）、内置工具修改方式（11.0）及 Python CIM API 回退模板（11.1）。**常规样式修改默认使用 Pro 内置工具直接完成，Python CIM API 仅作回退。** skill.md 仅保留决策树骨架 + 修改范围边界。

## Part 11: 制图效果修改

### 11.0 修改工作流概述

当用户需要对已经符号化的图层进行样式、符号、标注、渲染器等CIM定义的调整时，按照以下流程处理：

#### 修改方式

本技能通过 **Pro 智能助理内置工具** 完成制图效果修改：
> 直接调用内置工具（`layer.update_symbol` / `layer.set_label_class` / `layer.set_renderer` / `layer.set_display_filter` 等）修改符号颜色/大小/字体/标注/渲染器/DisplayFilter，**修改即时生效，无需用户手动执行脚本**。

> **【强制规则 — 内置工具优先（2026-08-12 更新，取消 Python 脚本工作模式）】**
> 1. 所有常规样式修改（颜色/大小/字体/标注/渲染器/透明度等）**默认直接调用 Pro 内置工具完成**，禁止首先生成 Python 脚本让用户手动执行。
> 2. 内置工具与参数不明确时，先用 `client_tool_get_detail` 获取工具参数定义，再调用。
> 3. **仅当内置工具不存在 / 调用失败 / 报错 / 用户明确要求生成 Python 脚本时**，才回退到 Python CIM API（见 11.1，模板 A-J 保留作回退参考）。

> ⚠️ **DisplayFilter限制**：显示过滤器（DisplayFilter）**优先通过 Pro 内置工具 `layer.set_display_filter` 配置**（默认路线A），仅在工具不可用/失败时回退 Python CIM API（路线B，见 Part 11 POI密度处理协议）。


## 章节导航（Part 11 分章，按需读取勿整册通读）
> 命名图例：文中 `11.x / 11.1.x` 为原章节编号；分章文件统一为 `11-xxx`（如 11.1.6 → `11-cim-code-templates.md`）。

- `part11/11-poi-density-protocol.md` — POI 密度处理协议（路线A 内置工具 / 路线B CIM API）
- `part11/11-cim-api-steps.md` — 11.1 Python CIM API 代码生成：步骤 11.1.1-11.1.5 + 要点 11.1.7 + 验证规则 11.1.8
- `part11/11-cim-code-templates.md` — 11.1.6 全套 A-J 代码模板（改颜色/线宽/标注/唯一值/比例尺/透明度/描边/放置）

### ⚠️ 修改范围边界说明

本技能只负责 **制图效果（CIM定义）的修改**，包括：
- ✅ 符号颜色、大小、样式
- ✅ 标注字体、颜色、表达式、放置规则
- ✅ 渲染器属性（分类方式、alternateSymbols）
- ✅ DisplayFilter（多级显示过滤器）
- ✅ 比例尺可见性（minScale/maxScale）
- ✅ 透明度

❌ **以下操作不属于本技能范围**，如果用户提出此类需求，告知不在制图技能范围内：
- 数据层面过滤（definitionQuery）：属于数据管理，不是制图效果
- 统计字段分布（Frequency分析）：属于数据分析，不是制图效果
- 导出/转换数据：属于数据管理
- 删除要素：属于数据编辑

---

