# Part 11 — Python CIM API 代码生成（11.1 步骤与规则）

> 原 part11-workflow.md 章节（11.1.1-11.1.5 步骤 + 11.1.7/11.1.8 要点与验证规则），供按需读取。

### 11.1 Python CIM API 代码生成

> ⚠️ **【2026-08-12 更新 — 仅作回退使用】** 以下 Python CIM API 模板**仅在内置工具不可用/失败/用户明确要求生成脚本时**使用。常规修改一律用 Pro 内置工具直接完成（见 11.0）。模板保留以备回退场景，生成代码时仍须遵循 11.1.5/11.1.6 标准模板与 11.1.8 路径验证规则。

通过分析现有图层的CIM定义，参考CIM规范文档，生成可在GeoScene Pro中直接执行的Python脚本，让用户在Pro的Python窗口中运行以修改制图效果。

#### 11.1.1 工作流程

```
步骤1: 获取当前图层的CIM定义
  ↓
步骤2: 分析用户修改需求，定位目标CIM属性
  ↓
步骤3: 参考CIM规范文档构建新的CIM定义结构
  ↓
步骤4: 生成完整Python脚本（含getDefinition → 修改 → setDefinition）
  ↓
步骤5: 交付用户，用户在GeoScene Pro Python窗口中执行
  ↓
步骤6: 用户验证效果
```

#### 11.1.2 步骤1 — 获取当前图层的CIM定义

有两种方式获取当前图层的CIM定义：

**方式A — 通过Pro内置工具获取（推荐）**：
```
工具：layer.get_info
参数：{ "layerName": "目标图层名" }
输出：包含图层全部属性的JSON，包括 renderer、labelClasses 等CIM结构
```

#### 11.1.3 步骤2 — 分析修改需求，定位CIM属性路径

根据用户的修改需求，映射到对应的CIM属性路径：

| 用户需求 | CIM属性路径 | 修改目标 |
|---------|------------|---------|
| 改填充颜色 | 按 `symbolLayers[i].type == "CIMSolidFill"` 定位（面符号既可能是 `[Stroke, Fill]` 也可能是单层 `[Fill]`，**不可写死 `[0]`**，见 11.1.7） | CIMRGBColor.values[] |
| 改线宽 | `renderer.symbol.symbol.symbolLayers[0].width` | 数值(单位: pt) |
| 改描边样式 | 按 `type == "CIMSolidStroke"` 定位后取 `.capStyle` / `.joinStyle`（索引不固定，见 11.1.7） | Round/Butt/Square |
| 改标注字体 | `labelClasses[0].textSymbol.symbol.fontFamilyName` / `.height` | 字体名 / 字号（`.height` 即字号，CIM **没有** `fontSize`） |
| 改标注颜色 | `labelClasses[0].textSymbol.symbol.symbol.symbolLayers[0].color` | CIMRGBColor.values[] |
| 改标注表达式 | `labelClasses[0].expression` | 表达式字符串（⚠️ 电子地图标准标的 JSON 全部用 **Python** 引擎，见 11.1.3 下方说明；Arcade 仅在用户明确要求时使用） |
| 改标注光晕颜色 | `labelClasses[0].textSymbol.symbol.haloSymbol.symbolLayers[0].color` | CIMRGBColor.values[]（需判None） |
| 添加/修改唯一值分类 | `renderer.groups[].classes[]` | CIMUniqueValueClass |
| 修改分类符号 | `renderer.groups[i].classes[j].symbol` | CIMSymbolReference |
| 修改比例尺可见性 | `minScale` / `maxScale` | 数值（比例尺分母） |
| 改整体透明度 | `transparency` | 0-100 |
| 修改标注放置规则 | `labelClasses[0].labelPlacement` | CIMMaplexLabelPlacementProperties |
| 添加/删除alternateSymbols | UniqueValue：`renderer.groups[i].classes[j].alternateSymbols[]`（CIMUniqueValueClass 继承自 CIMSymbolReference）；Simple：`renderer.symbol.alternateSymbols[]` | CIMAlternateSymbol |
| 修改DisplayFilter | `displayFilters[]` | CIMDisplayFilter |

> ⚠️ **表达式引擎约定**：`resources/电子地图标准CIM定义/` 下全部 47 个标注 JSON 的 `expressionEngine` 均为 **`Python`**。注意 expression 有**两种形态**，不要一律按函数改写：① 函数式 `def FindLabel([NAME]): ...` 仅 **7 个**（POI标注L11~L17-L18 共 6 个 + 中国省直辖市L5-L6）；② 其余 **40 个是单字段式**（如 `[Name]` / `[NAME]` / `[RN]`），必须原样保留，包成函数反而改变输出。因此**默认一律使用 Python 引擎**；`Arcade` 仅在用户明确要求、或数据无 Python 支持的场景下使用，且必须同步改 `expression` 与 `expressionEngine`。相关的换行转义陷阱见踩坑 #17。

#### 11.1.4 步骤3 — 参考CIM规范构建新定义

根据修改目标，查阅对应CIM规范文档：

| 修改目标 | 参考文档 |
|---------|---------|
| 符号（Symbol） | `references/CIM-symbols-reference.md` |
| 渲染器（Renderer） | `references/CIM-renderers-reference.md` |
| 标注（Label） | `references/CIM-label-reference.md` |
| 颜色（Color） | `references/CIM-quick-reference.md`（颜色相关 Part） |
| 图层定义（Layer） | `references/CIM-architecture.md`、`references/CIM-map-document-reference.md` |
| 电子地图标准样式 | `resources/电子地图标准CIM定义/` 标准 JSON（符号渲染/标注/显示级别） |

#### 11.1.5 步骤4 — 生成完整Python脚本

> **⛔ 强制规则 — 必须先检查标准样例代码，再写脚本**
>
> 在生成任何 Python CIM API 脚本之前，**必须先搜索本 skill 中是否有对应场景的标准样例代码**：
> - ✅ POI DisplayFilter 配置 → **使用路线 B 的标准样例代码（外置模板 `references/templates/11-routeB-displayfilter.py`）**，此处是唯一权威版本（字段预验证+备份CIM+try/except+自动回退）。**先读取模板再复制 + 改图层名即可，禁止从零写主函数。**
> - ✅ 颜色/标注修改 → **11.1.6 A-J** 已有模板
> - ❌ 如果 skill 中没有标准样例 → 再按 11.1.8 的强制执行规则从零构建
>
> ⚠️ **已犯错误记录**：2026-06-08 实战中，AI 没有检查 POI密度处理协议的标准样例代码，自己用 `from arcpy.cim import CIMDisplayFilter` 重新写了一个 DisplayFilter 脚本，结果 CIM 对象构造方式错误，DisplayFilter 完全不起作用。**教训：直接从标准样例复制 + 改参数名，不要从零写。**

生成的Python脚本必须包含以下标准结构：

```python
import arcpy

# ===== 1. 获取当前工程和地图 =====
aprx = arcpy.mp.ArcGISProject("CURRENT")
m = aprx.activeMap  # 使用当前活动地图，而非 listMaps("名称")[0]

# ===== 2. 获取目标图层 =====
lyr = m.listLayers("图层名称")[0]

# ===== 3. 获取CIM定义（V3模式，备份原始定义用于回滚） =====
import copy
cim_lyr = lyr.getDefinition("V3")   # 参数为 "V3" 或 "V2"，非 "CIM"
try:
    original = copy.deepcopy(lyr.getDefinition("V3"))   # ⚠️ 必须 deepcopy 备份：否则可能是同一引用，回滚等于把改坏的写回
except Exception:
    original = lyr.getDefinition("V3")                  # deepcopy 不可用时退化为再取一次（仍是独立调用）

# ===== 4. 修改CIM定义 =====
# 【在此处插入根据用户需求生成的修改代码】
# 示例1：修改SimpleRenderer的填充颜色
# cim_lyr.renderer.symbol.symbol.symbolLayers[0].color.values = [255, 200, 100, 100]

# 示例2：修改标注字体（textSymbol 是 CIMSymbolReference，必须 .symbol 解包到 CIMTextSymbol）
# for lc in cim_lyr.labelClasses:
#     lc.textSymbol.symbol.fontFamilyName = "SimHei"
#     lc.textSymbol.symbol.height = 12      # ⚠️ 字号字段是 height，CIM 没有 fontSize

# 示例3：修改线宽
# cim_lyr.renderer.symbol.symbol.symbolLayers[0].width = 2.0

# 示例4：添加alternateSymbol到SimpleRenderer
# alt_symbol = {
#     "type": "CIMAlternateSymbol",
#     "symbol": { ... },      # 替换为实际的CIMSymbolReference
#     "minScale": 50000,      # 拉远极限（数值较大）
#     "maxScale": 20000       # 拉近极限（数值较小）
# }
# cim_lyr.renderer.symbol.alternateSymbols.append(alt_symbol)   # ⚠️ 挂在 symbol 上，不是 renderer 上
# UniqueValue 渲染器则追加到 cim_lyr.renderer.groups[i].classes[j].alternateSymbols

# 示例5：修改UniqueValueRenderer的某个分类
# target_group_class = cim_lyr.renderer.groups[0].classes[0]
# target_group_class.symbol.symbol.symbolLayers[0].color.values = [255, 0, 0, 100]
# target_group_class.label = "新的图例标签"

# ===== 5. 写回CIM定义 =====
lyr.setDefinition(cim_lyr)

# ===== 6. 刷新视图 =====
# ⚠️ 注意：GeoScene Pro 中无需手动刷新，setDefinition() 后自动生效
# 以下 ArcMap 旧 API 在 Pro 中不存在：arcpy.RefreshActiveView() / arcpy.RefreshTOC()

print(f"✅ 图层 '{lyr.name}' CIM定义修改成功！")
```


> 💡 **代码模板入口**：11.1.6 的 A-J 全套 Python CIM API 标准模板已拆出 → `references/part11/11-cim-code-templates.md`。需要改颜色/线宽/标注/唯一值/比例尺/透明度/描边/放置时，直接打开该文件取对应模板。

#### 11.1.7 Python CIM API 要点总结

| 要点 | 说明 |
|------|------|
| **获取CIM定义** | 使用 `lyr.getDefinition("V3")`，参数为 `"V3"` 或 `"V2"`，不可传 `"CIM"` |
| **获取当前地图** | 使用 `aprx.activeMap` 获取当前活动地图，而非 `aprx.listMaps("名称")[0]` |
| **修改标注属性** | `labelClasses` 元素已是 CIMLabelClass 对象，**直接访问属性**（如 `.expression`、`.textSymbol`），**无需** `.getDefinition()` |
| **文字颜色路径** | `textSymbol` 是 CIMSymbolReference → `.symbol` → CIMTextSymbol → `.symbol` → CIMPolygonSymbol → `.symbolLayers[0].color` |
| **光晕符号判空** | `haloSymbol` 可能为 None，修改前必须判空：`if ts.haloSymbol is not None:` |
| **颜色格式** | RGB值范围 0-255，Alpha范围 0-100（100=不透明） |
| **比例尺** | minScale/maxScale使用分母值，0=无限制 |
| **符号层索引** | ⛔ **不可假定索引顺序**：标准面符号既有 `[CIMSolidStroke, CIMSolidFill]`（居民地 / 水系面 / 行政区划），也有单层 `[CIMSolidFill]`（绿地）；线为 `[CIMSolidStroke]`；点为 `[CIMCharacterMarker]`。改色一律**按 `type` 分发**，不写死 `[0]`/`[1]` |
| **标注字号** | `labelClasses[0].textSymbol.symbol.height`（点值即字号）；CIM **不存在** `fontSize` 属性 |
| **写回** | 使用 `lyr.setDefinition(cim_lyr)` 提交修改 |
| **回滚** | 修改**前**用 `copy.deepcopy(lyr.getDefinition("V3"))` 备份（直接 `getDefinition` 两次可能拿到同一引用，回滚无效），出错时 `lyr.setDefinition(original)` |
| **刷新视图** | ⚠️ GeoScene Pro 中 `setDefinition()` 后自动生效，无需手动刷新。`arcpy.RefreshActiveView()` 是 ArcMap 旧函数，在 Pro 中不存在 |
| **CIMDisplayFilter 构造** | ⚠️ **禁止** `from arcpy.cim import CIMDisplayFilter(...)` 直接构造（序列化缺 `type` 字段，无报错但完全不生效）。必须用 `arcpy._mp.CIMObjectFactory().createCIMDisplayFilter()` 或 `{"type":"CIMDisplayFilter",...}` 字典降级 |

#### 11.1.8 Python CIM API 路径验证规则（⚠️ 强制执行）

> ⛔ **关键规则**：生成 Python CIM API 脚本前，**必须同时做两件事**：
> 1. **读取目标图层对应的标准 JSON 定义**（`resources/电子地图标准CIM定义/` 下对应图层的符号渲染/标注 JSON），对照实际 JSON 结构确定属性访问路径
> 2. **查阅 `references/` 目录下的所有参考资料**（CIM 快速参考、CIM 架构、标注参考、符号参考、渲染器参考等）
>
> **禁止凭想象猜测属性层级或 API 调用方式。**

**原因：**

参考文档中的 JSON 结构与 Python CIM API 对象模型**不完全一一对应**。例如：

| 参考文档 JSON 结构 | Python CIM API 访问路径 | 差异原因 |
|---------------|------------------------|---------|
| `labelClasses[].textSymbol` (CIMTextSymbol) | `label_class.textSymbol.symbol` | Python API 中 textSymbol 被 CIMSymbolReference 包裹 |
| `CIMTextSymbol.color` | `label_class.textSymbol.symbol.symbol.symbolLayers[0].color` | Python API 中文字颜色在 CIMPolygonSymbol.symbolLayers 里，非直接 color 属性 |
| `CIMTextSymbol.haloSymbol` (CIMPolygonSymbol) | `label_class.textSymbol.symbol.haloSymbol` | 光晕在 Python API 中也需通过 .symbol 解包，且可能为 None |
| `CIMLabelClass` | 直接访问属性 | labelClasses 元素已是 CIMLabelClass 对象，无需 `.getDefinition()` |

**强制执行顺序：**

```
步骤 A: 读取目标图层对应的标准 JSON 定义（通过 Read 工具，如 `resources/电子地图标准CIM定义/公路_线/符号渲染/gb_alternatesymbols.json`）
  ↓
步骤 B: 读取 references/ 目录下的相关资料（通过 Read 工具，按需选取）：
       · CIM-label-reference.md   — CIMTextSymbol/CIMLabelClass 类型定义与属性路径
       · CIM-symbols-reference.md — CIMPointSymbol/CIMLineSymbol/CIMPolygonSymbol 等符号定义
       · CIM-architecture.md      — CIM 整体架构与符号层索引规则
  ↓
步骤 C: 在标准 JSON 定义中定位目标属性，对照 references 文档确认类型定义的 Python API 表达
  ↓
步骤 D: 根据 JSON 结构 + references 文档推导 Python CIM API 正确路径
  ↓
步骤 E: 生成脚本，注释中标注属性路径来源（如 `# 对照标准 JSON 定义 + CIM-symbols-reference.md §3.2`）
```

**验证方法：**

1. 先用 `Read` 工具读取目标图层对应的标准 JSON 定义（如 `resources/电子地图标准CIM定义/` 下对应图层的 JSON）
2. 同时读取 `references/` 目录下的相关 CIM 文档（至少读取 `CIM-label-reference.md` 和 `CIM-symbols-reference.md`）
3. 搜索关键类型名（如 `CIMTextSymbol`、`haloSymbol`、`symbolLayers`）
4. 确认每一层包裹关系：JSON 中的 `{ "type": "CIMTextSymbol", ... }` 在 Python API 中以 `CIMSymbolReference` 包裹 → 需 `.symbol` 解包
5. 检查是否有属性在 JSON/文档中不存在（如 `haloSymbol` 可能为 null）→ 添加判空逻辑
6. 对照文档确认 `getDefinition` 参数（V2/V3 而非 "CIM"）、API 方法签名等非 JSON 层面的调用规范

> 💡 **实战踩坑经验**：11.1.6 C 的每个正确路径，都是对照 `resources/电子地图标准CIM定义/` 下标准 JSON 的实际结构 + `CIM-label-reference.md` / `CIM-symbols-reference.md` 文档，经历 4 轮 AttributeError 修正后确认的。每当你遇到 `AttributeError: 'XXX' object has no attribute 'YYY'`，说明 Python API 的包裹层级与你的预期不一致，**请重新读取标准 JSON 定义 + references 文档对照检查，不要继续猜测**。

---

---

