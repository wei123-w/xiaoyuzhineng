# Part 11 — POI 密度处理协议（路线A/B）

> 原 part11-workflow.md 章节，供按需读取。

### ⚠️ Part 11 POI密度处理协议

当用户反馈 POI 数据太密、太拥挤时，处理流程如下：

> ✅ **【默认路线更新（2026-08-11 实战验证）】**：POI密度优化**优先使用 Pro 内置工具 `layer.set_display_filter` 直接配置**（无需 Python 脚本，效果即时生效）。
> ⚠️ **仅在以下情况回退到 Python CIM API 路线（路线 B）**：
> - `layer.set_display_filter` 工具不存在 / 调用失败 / 报错
> - 内置工具不支持所需的过滤方式
> - 用户明确要求生成 Python 脚本

> ⚠️ **【重要】关于流程的处理**：POI密度场景优先使用内置工具路线（路线 A）。流程上仍需走完下方步骤1-3（推方案、问接受、分叉）。**不可因为"已经知道disp_level字段"或"已经做过制图"就跳过步骤1-3直接配置。**

> ⚠️ **已犯错误记录（2026-06-09）**：AI在连续对话中，刚完成Part 10全图层制图，用户紧接着说"POI太密了"。AI因为已经在上一轮对话中读取过POI模板信息、知道disp_level字段，就跳过了本协议步骤1-2（推方案→问接受）和步骤4（读文档确认CIM结构），直接生成了代码。同时还违反11.1.5的"必须先检查标准样例代码"规则，从零自己写了一个不含安全机制的脚本。**教训：连续对话不等于可以跳过协议。每次新消息都必须回到入口判断表匹配对应Part，然后逐条执行该Part的每一步，不能因为上下文中有部分信息就跳过完整流程。**

**本协议流程图（不得跳过任一步骤）：**
```
用户说"POI太密了"
        │
        ├── 步骤1：推标准方案
        │    "电子地图官方的DisplayFilter分级显示方案..."
        │
        ├── 步骤2：问是否接受
        │    "是否接受该默认方案？"
        │
        ├── 步骤3：分叉
        │   ├── ✅ 接受 → 走【路线 A（默认）：内置工具 layer.set_display_filter】
        │   └── ❌ 拒绝 → 问用户自定义规则
        │
        ├── 步骤4（路线 A 执行）：
        │   ├── A-1: 调用 layer.set_display_filter 配置 8 级过滤器
        │   └── A-2: 调用 layer.get_display_filter 验证
        │
        └── 步骤5（回退判断）：
            ├── ✅ 路线 A 成功 → 完成，交付用户
            └── ❌ 路线 A 失败 → 走【路线 B（回退）：Python CIM API】
                  ├── B-4: 核对标准代码 CIM 结构（强制）
                  └── B-5: 生成代码（用标准样例！）
                       执行清单勾选 → 交付用户
```

**步骤0（强制，2026-11-05 新增）— 分级字段空值统计**

配置 DisplayFilter 前，必须先统计分级字段（通常 `disp_level`）的空值数与各取值要素数，并在方案中**显式告知用户**：

- `disp_level IS NULL` 的要素**不匹配任何 `IN (...)` 子句 → 在任何比例尺下都不显示**。必须让用户明确选择：
  - ① 严格标准（空值要素隐藏）
  - ② 空值按最高优先级（每个 `whereClause` 末尾追加 `OR disp_level IS NULL`，偏离标准 IN 列表）
  - ③ 空值仅在最小比例尺（仅 L11/L12 子句追加 `OR disp_level IS NULL`）
- 实测案例：9809 个要素中 **583 个（5.9%）`disp_level` 为空**；未提示即配置，用户会直接丢掉这批要素且很难定位原因
- 同时提示分级上限：8 级最大到 **1:288,896**；当前视图比例尺若大于该值（如 1:1,014,230），配置后 POI 会全部隐藏，属正常现象而非故障
- ⚠️ **与类级比例尺叠加（否则会以为过滤器没生效）**：Part 10.4 已按 `symbol_scales.json` 给每个 POI 类设了类级 `minScale`（实测 9028~288895.85，如麦当劳 18055.99）。要素的实际可见上限 = **min(类级 minScale, 命中的过滤器 minScale)**。若某类 minScale 已是 18055.99，则 L11~L13（288896 / 144448 / 72224）那三条对它几乎不起作用。想让分级显示完整生效，需先把相关类的 minScale 放宽到 ≥288896，并在方案里向用户说明这一点。

统计代码（只读，可自动执行）：
```python
from collections import Counter
import arcpy
lyr = arcpy.mp.ArcGISProject('CURRENT').activeView.map.listLayers('<POI图层名>')[0]
c = Counter()
with arcpy.da.SearchCursor(lyr, ['disp_level']) as cur:
    for (v,) in cur:
        c[v] += 1
print(dict(c), '| NULL:', c.get(None, 0))
```

**步骤1 — 推标准方案**
向用户说明："我们有一套成熟的电子地图官方 DisplayFilter 分级显示方案，基于 `disp_level` 字段按比例尺控制POI可见性。"

**步骤2 — 问是否接受**
询问用户："是否接受该默认方案？"

**步骤3 — 分叉处理**
- ✅ 用户接受默认方案 → 严格使用「8 个 Display Filter 配置（电子地图标准）」表中的标准 WHERE 子句（见下方「唯一权威表」），不自行修改 IN 列表内容
- ❌ 用户不接受 → 询问用户的具体分级规则或字段偏好，根据用户要求设计自定义 DisplayFilter

---

### 8 个 Display Filter 配置（电子地图标准）— 唯一权威表

> ⛔ 本表是 DisplayFilter 配置的**唯一权威源**。步骤 A-1 的 `filters` 参数、步骤 B-5 的外置模板 `scale_levels`、以及任何自定义脚本，都必须从本表派生；**禁止**修改 IN 列表内容或比例尺数值。

| 级别 | whereClause | minScale（拉远极限） | maxScale（拉近极限） |
|:---|:---|---:|---:|
| L18 | `disp_level IN (0, 18, 17, 16, 15, 14, 13, 12, 11)` | 2257 | 1127 |
| L17 | `disp_level IN (17, 16, 15, 14, 13, 12, 11)` | 4514 | 2257 |
| L16 | `disp_level IN (16, 15, 14, 13, 12, 11)` | 9028 | 4514 |
| L15 | `disp_level IN (15, 14, 13, 12, 11)` | 18056 | 9028 |
| L14 | `disp_level IN (14, 13, 12, 11)` | 36112 | 18056 |
| L13 | `disp_level IN (13, 12, 11)` | 72224 | 36112 |
| L12 | `disp_level IN (12, 11)` | 144448 | 72224 |
| L11 | `disp_level IN (11)` | 288896 | 144448 |

> 📌 比例尺语义（与 `references/core-rules.md` 规则8 一致）：`minScale` 是**拉远极限**，分母大于它就隐藏，数值较大；`maxScale` 是**拉近极限**，分母小于它就隐藏，数值较小。恒有 `minScale >= maxScale`。
> 📌 **`disp_level` 语义（照实读表，别凭"0 就是最高级"的直觉）**：取值越小，命中的子句越多、可见的比例尺范围越广。`11` 出现在全部 8 条子句（全程可见）；`18` 与 `0` **只出现在 L18 子句**，即仅在最精细的 1:2257~1:1127 显示。
> ⚠️ **`0` 不是"最高优先级"**。"任何级别都显示"的效果只能通过在**每一条** `whereClause` 里追加该值实现（即步骤0 选项②的做法），与"只出现在 L18"是两回事。若业务确实要求 `disp_level=0` 全程可见，必须把 0 补进全部 8 条子句，并同步改外置模板 `references/templates/11-routeB-displayfilter.py` 的 `scale_levels`。

---

### 路线 A（默认）：Pro 内置工具 layer.set_display_filter

> ✅ 直接调用内置工具，无需 Python 脚本。此路线已在实战（2026-08-11）中验证成功（以"北京POI__抽稀"图层为例，8 级过滤器配置成功并验证通过）。

**步骤A-1 — 调用 layer.set_display_filter 配置 8 级过滤器**

```
工具：layer.set_display_filter
参数：{
  "layerName": "目标POI图层名",
  "enable": true,
  "filterType": "ByScale",
  "filters": "[{\"name\":\"L18\",\"whereClause\":\"disp_level IN (0, 18, 17, 16, 15, 14, 13, 12, 11)\",\"minScale\":2257,\"maxScale\":1127},{\"name\":\"L17\",\"whereClause\":\"disp_level IN (17, 16, 15, 14, 13, 12, 11)\",\"minScale\":4514,\"maxScale\":2257},{\"name\":\"L16\",\"whereClause\":\"disp_level IN (16, 15, 14, 13, 12, 11)\",\"minScale\":9028,\"maxScale\":4514},{\"name\":\"L15\",\"whereClause\":\"disp_level IN (15, 14, 13, 12, 11)\",\"minScale\":18056,\"maxScale\":9028},{\"name\":\"L14\",\"whereClause\":\"disp_level IN (14, 13, 12, 11)\",\"minScale\":36112,\"maxScale\":18056},{\"name\":\"L13\",\"whereClause\":\"disp_level IN (13, 12, 11)\",\"minScale\":72224,\"maxScale\":36112},{\"name\":\"L12\",\"whereClause\":\"disp_level IN (12, 11)\",\"minScale\":144448,\"maxScale\":72224},{\"name\":\"L11\",\"whereClause\":\"disp_level IN (11)\",\"minScale\":288896,\"maxScale\":144448}]"
}
```

> 参数说明：
> - `enable`：是否启用显示过滤器（true）
> - `filterType`：`ByScale`（按比例尺）
> - `filters`：过滤器 JSON 数组，每项含 `name` / `whereClause` / `minScale` / `maxScale`
> - 比例尺语义：`minScale` 是**拉远极限**（分母大于它就隐藏，数值较大），`maxScale` 是**拉近极限**（分母小于它就隐藏，数值较小）；恒有 `minScale >= maxScale`。取值为上方「8 个 Display Filter 配置」表
> - **标准 WHERE 子句必须严格使用「8 个 Display Filter 配置（电子地图标准）」表（见路线 A 前的「唯一权威表」）中的值，不自行修改 IN 列表内容**

**步骤A-2 — 调用 layer.get_display_filter 验证配置**

```
工具：layer.get_display_filter
参数：{ "layerName": "目标POI图层名" }
```

验证要点：
- ✅ enabled = true
- ✅ filterType = ByScale
- ✅ filters 共 8 条，name / whereClause / minScale / maxScale 与标准表格逐项一致

**路线 A 执行清单（逐项勾选）：**

```
☐ [A1: 方案确认] — 已推方案并获用户接受（步骤1-3）
☐ [A2: 工具调用] — layer.set_display_filter 调用成功，返回"设置显示过滤器成功"
☐ [A3: 全量验证] — layer.get_display_filter 返回 8 条规则，参数与标准一致
☐ [A4: 完成判断] — 路线 A 成功 → 交付用户；失败 → 进入路线 B（Python CIM API 回退）
```

---

### 路线 B（回退）：Python CIM API（仅当路线 A 失败时使用）

> ⚠️ **回退触发条件**：`layer.set_display_filter` 工具不存在 / 调用失败 / 报错 / 用户明确要求生成 Python 脚本。

**步骤B-4 — 核对标准样例代码中的 CIM 结构（强制）**
生成代码前必须对照下方「标准样例代码」确认 DisplayFilter 在 CIM 中的正确挂载位置：
> ⚠️ **必须核对**（标准样例代码已内置正确结构，直接复制即可）：
> - **挂载位置** — `displayFilters` 位于 CIMFeatureLayer 层，与 `featureTable` 平级（不在 featureTable 内）
> - **必要属性** — `enableDisplayFilters: true` + `displayFiltersType: "ByScale"`，缺一不可

**关键 CIM 结构（从标准样例代码中提取）：**
```json
{
  "type": "CIMFeatureLayer",
  ...
  "enableDisplayFilters": true,    // ← layer 层
  "displayFiltersType": "ByScale",  // ← layer 层
  "displayFilters": [...],          // ← layer 层，和 featureTable 同级
  "featureTable": {...},            // ← displayFilters 不在这里面！
  ...
}
```

> ⚠️ **已犯错误记录（2026-06-09）**：AI 想当然地把 `displayFilters` 放进了 `featureTable.displayFilters`（因为觉得是"表相关的过滤"），但实际上 displayFilters 是 CIMFeatureLayer 的直接属性，和 featureTable 平级。同时漏掉了 `enableDisplayFilters` 和 `displayFiltersType` 两个必要属性。**教训：不要猜 CIM 结构，必须对照下方标准样例代码中的 JSON 骨架确认挂载位置。**

**步骤B-5 — 生成 Python 代码**

> ⚠️ **强制：路线 B 标准代码以外置模板 `references/templates/11-routeB-displayfilter.py` 为准**（见下方代码区说明），禁止从零写或从文档其他位置查找。该模板已含字段预验证 + 备份 + try/except + 自动回退，**只需改图层名**，不要自己写新的 main() 函数。

步骤B-5 执行清单（逐项勾选，缺一不可）：

```
☐ [B1: 图层名] — 已将模板代码中的 `"目标POI图层名"` 改为实际图层名（唯一需要改的内容）
☐ [B2: CIM结构] — 已核对下方标准代码中 displayFilters 挂载位置（CIMFeatureLayer 层，与 featureTable 平级）
☐ [B3: 代码来源] — ✅ 已使用外置模板 `references/templates/11-routeB-displayfilter.py` 的标准代码（非自写）
```

##### 标准样例代码（外置模板 — 以此文件为准）

> ⚠️ **强制规则**：路线 B（回退）的唯一可接受代码来源是外置模板 `references/templates/11-routeB-displayfilter.py`。**先读取该模板文件**，将图层名改为实际图层名即可。禁止自行重写，也禁止从其他位置复制代码。

```
# ⚠️ 标准样例代码已外置（避免整册常驻读取，节省 token）
# 完整路线B脚本（字段验证+备份CIM+try/except+回退）→ `references/templates/11-routeB-displayfilter.py`
# 使用前先读取该模板文件再复制改造，禁止从零编写主函数
```

> **执行指令**：读取 `references/templates/11-routeB-displayfilter.py` 后，将其代码粘贴到 GeoScene Pro Python 窗口执行。唯一需要改的是图层名，其余代码无需任何修改。

---

