# 10.1 图层分析与符号匹配（实战入口）

> 本文为 part10 分章文件（内容原样保留，含子节）。

### 10.1 图层分析与符号匹配（实战入口）

在对图层进行符号化之前，必须先通过 Pro 智能助理内置工具分析图层属性，确定数据类型并匹配正确的符号方案。

**步骤1 — 列出当前地图所有图层：**

```
工具：layer.get_layers
输出：图层名、几何类型、可见性、URI
```

**步骤2 — 获取目标图层的详细属性：**

```
工具：layer.get_info
参数：{ "layerName": "目标图层名" }
输出：featureCount、geometryType、spatialReference、fields[]（含 name/alias/type/length）
```

**步骤2b — 如需查看字段列表（单独获取）：**

```
工具：layer.get_fields
参数：{ "layerName": "目标图层名" }
输出：字段名、别名、类型、长度
```

**步骤2c — 检查分类字段（关键步骤 ⚠️）**

获取字段列表后，按照以下优先级检查可用的分类字段：

> ⚠️ **【POI 特例 — 优先级最高，必须先判断】**：**POI 图层必须优先使用 `TYPE` 字段，禁止选用 `GB` 字段。**
> - **原因**：TYPE 是电子地图标准定义的 POI 分类字段，与 GB（国标要素编码）**含义不同**；skill 的 POI 资源（符号渲染 `TYPE_*.json`、显示级别 `symbol_scales.json`、标注 whereClause、合并组编码）**全部按 TYPE 设计**，若误用 GB 字段会导致符号/标注/合并全部匹配失败。
> - **判定条件**：`geometryType=Point` 且字段列表中存在 `TYPE` 字段（String，内容为6位编码）→ **直接使用 TYPE 字段，无需询问用户，并跳过下方优先级2 的 GB 检查**。
> - **即使数据中同时存在 GB 字段，POI 图层也一律使用 TYPE**（数据中的 GB 字段可能含义不同，如道路分类等，不代表 POI 类别，禁止选用）。

**优先级1：检查是否为 POI 图层（点几何 + TYPE 字段）→ 使用 `TYPE`**
- 检查条件：geometryType=Point 且存在名为 `TYPE` 的字段（String，6位编码）
- ✅ 满足 → 直接使用 `TYPE` 字段，后续 POI 流程（10.4 符号 / 10.5 标注 / 10.6 合并）不变

**优先级2（非 POI 图层）：检查是否有名为 `GB` 的字段**
- 检查条件：字段名为 `GB`，类型为 String/Integer，能存储6位编码
- ✅ 存在 → 直接使用 `GB` 字段，后续流程不变

**优先级3（非 POI 图层）：检查是否有类似的符合要求的字段（不同字段名）**
- 检查条件：字段内容为6位数字编码（如 `140102`），或绑定有 POIDomain，或内容符合 POI 分类编码模式
  - ⚠️ **Domain（属性域）≠ 实际数据值**：POIDomain 仅定义了该字段"允许输入"的可选值范围（约束条件），不代表数据中真的包含这些值。**实际数据中的唯一值往往是 Domain 的一个真子集，甚至可能完全不同。**
  - ⚠️ **必须以实际数据为准**：判断字段是否符合条件时，**必须使用 `layer.get_renderer`（或等价的唯一值探测手段）扫描实际数据**，从返回结果的 UniqueClasses 和唯一值计数确认该字段的真实唯一值，**禁止**仅凭 Domain 的编码列表断言字段内容。
  - ⚠️ **禁止编造数据内容**：在向用户描述字段内容时，**禁止**引用 Domain 中的编码/名称（如"麦当劳(010003)、中餐厅(010100)、加油站(020201)"等）来代表数据实际情况。只能引用实际探测返回的唯一值。
- 常见候选字段：`TYPE`、`CLASID`、`CLASSID`、`KIND`、`Code` 等
- ✅ 存在 → **使用 ask 工具弹窗建议用户使用该字段进行制图**

```
提示内容：
? 检测到当前数据中没有 GB 字段，但发现有字段「{字段名}」（{字段类型/长度}），
其内容为6位数字编码，符合 POI 分类要求。
是否使用「{字段名}」字段作为分类字段进行制图？
```

**优先级4：以上都没有**
- ❌ 告知用户未找到适合的 GB 分类字段，建议确认数据

**用户确认后 → 字段名统一替换规则：**

一旦确认使用非 `GB` 字段（如 `TYPE`），后续所有流程中将所有 `GB` 引用替换为实际字段名：

| 原 skill 中的引用 | 替换为 |
|:---|:---|
| `GB` 字段 | 实际字段名（如 `TYPE`） |
| `layer.get_renderer` 提取的编码 | 从该字段提取唯一值 |
| JSON 符号文件匹配 | 用该字段值补0到6位后匹配 `TYPE_*.json` 文件名 |
| `layer.update_symbol` / `layer.set_renderer` 的 target.value | 使用该字段的实际原始值 |
| 所有说明文字中的"GB编码" | 改为实际字段说明 |

> **示例**：POI 图层数据同时有 `TYPE` 字段（String, 10, POIDomain）与 `GB` 字段
> 1. ⚠️ POI 图层（点几何 + TYPE 字段）→ **直接使用 TYPE**，**禁止**选用 GB（即使 GB 字段存在）
> 2. 符号匹配：`140102` → 补0到6位 `140102` → 匹配 `TYPE_140102_省级行政地名.json`
> 3. 后续 POI 流程（10.4 符号 / 10.5 标注 / 10.6 合并）均使用 TYPE 字段

**步骤3 — 匹配决策树（按优先级执行）：**

| 优先级 | 判断依据 | 匹配方式 |
|--------|---------|---------|
| 1 | 图层名直接命中映射表 | 查 CIM-quick-reference.md §Part 6 要素类型与符号对应表 |
| 2 | 几何类型 + 关键字段组合推断 | 点+TYPE+disp_level→POI（**优先 TYPE，禁止 GB**）/ 线+CLASID→境界线 / 线+GB→公路/铁路 / 面+GB→居民地 / 面+KIND/NAME→绿地（绿地无 GB/ELEMID 字段） |
| 3 | 图层名模糊匹配 | lrrl→铁路、lrdl→公路、hydl→水系线、hyda→水系面、resa→居民地、VEGA→绿地、APROPL→行政区划、ABOULN→境界线 |

**步骤4 — 输出匹配结果：**

对每个图层输出以下结构化结果：

| 匹配项 | 来源 |
|--------|------|
| 要素类型 | 查 要素类型映射表（CIM-quick-reference.md §Part 6） |
| 几何类型 | 步骤2 geometryType |
| 符号类型 | CIMLineSymbol / CIMPolygonSymbol / CIMPointSymbol |
| 渲染方式 | SimpleRenderer（统一色）/ UniqueValueRenderer（分类色） |
| 分类字段 | 由步骤2c确定（GB / TYPE / CLASID / ELEMID等，从步骤2 fields[] + 步骤2c检查确认） |
| 字段映射参数 | `VALUE_FIELD {分类字段} {分类字段}` 或 `""`（简单渲染器） |
| 标注字段 | NAME / Name / 无（从步骤2 fields[] 确认；**注意 ⛔ 禁标类图层一律无标注**） |

**步骤4b — ⛔ 类型驱动完整流程（最重要规则，禁止图层名驱动）**

> ⚠️ **【核心原则 — 类型驱动，而非图层名驱动】**
> - 用户每次输入的数据名称都可能不同（如"北京POI__抽稀"、"中国城镇"、"兴趣点"、"POI点"、"地名点"等），**禁止**仅凭图层名是否与"经验中的图层名"一致来决定流程。
> - **只要在步骤1~4 中判定出该图层属于某类要素（如"地名地址与兴趣点"），就必须完整执行该类要素对应的全部子流程**，不得因图层名不在已知示例中而跳过或只做部分步骤。
> - 判断依据：**几何类型 + 字段特征**（见步骤2c / 步骤3 决策树），而非图层名。

**判定类型 → 必须执行的完整流程（缺一不可）：**

| 判定要素类型 | 判定特征（几何 + 字段） | 必须执行的完整流程 |
|:---|:---|:---|
| 地名地址与兴趣点（POI/城镇/地名） | Point + TYPE字段(6位) + 特征字段（disp_level/NAME/area_name/符号等） | ① 10.4 符号批量更新（中文label + 比例尺，优化版优先）→ ② 10.5 标注配置（含无符号类）→ ③ 10.6 同类合并（按预定义组） |
| 公路 | Line + GB(420xxx/430xxx/440xxx) + RN/RTEG | 10.7 公路流程（UniqueValue + 19类 + 24标注） |
| 铁路 | Line + GB(410xxx) + RN | 10.7 铁路流程（UniqueValue + ⛔禁标） |
| 水系线 | Line + GB(210000~260000) + NAME | 10.7 水系线（Simple + 2标注） |
| 水系面 | Polygon + GB(210000~260000) + NAME | 10.7 水系面（Simple + 2标注） |
| 境界线 | Line + GB(610200/620201/620202/630201) + CLASID | 10.7 境界线（UniqueValue + ⛔禁标） |
| 居民地 | Polygon + GB(310xxx) + CLASID | 10.7 居民地（UniqueValue + ⛔禁标） |
| 绿地 | Polygon + 图层名/字段提示（KIND/NAME） | 10.7 绿地（Simple + ⛔禁标） |
| 行政区划 | Polygon + 无分类字段（仅NAME） | 10.7 行政区划（Simple + ⛔禁标） |

> ⛔ **强制规则：**
> 1. **判定类型后必须执行该类型的全部子流程**，任一子步骤缺失（如只配标注不符号化、只符号化不设中文label/比例尺、符号化后不合并）即视为流程违规，必须回退补做。
> 2. **地名地址与兴趣点类型特别注意**：即使该图层主要用于标注（如"中国城镇"以 area_name 标注为主），其**渲染器仍必须完整执行 Part 10.4 的 apply_class_style**（中文 label + 与 symbol_scales.json 一致的比例尺），不允许只配置标注。
> 3. **符号化前记录初始唯一值列表**（set_renderer 后、符号匹配前的 get_renderer 结果），供 Part 10.5 标注匹配使用（符号化会移除无符号类，但无符号类仍需标注）。
**步骤5 — 实战示例：**

**示例A：ABOULN 境界线（线要素 + UniqueValueRenderer）**
```
图层：ABOULN
分析：geometryType=Polyline, fields含CLASID(String/6)+NAME(String/60)+GB(Integer)
匹配：要素映射表（quick-ref §6） → ABOULN=境界线 → CIMLineSymbol → UniqueValueRenderer按GB（实战以GB为准，CLASID编码为参考）
结果：要素类型=境界线, 分类字段=GB
⛔ 标注：境界线图层禁止标注
```

**示例B：APROPL 行政区划（面要素 + SimpleRenderer）**
```
图层：APROPL
分析：geometryType=Polygon(34要素), fields仅含NAME(String/60)，无GB/CLASID/ELEMID
匹配：要素映射表（quick-ref §6） → APROPL=行政区划 → CIMPolygonSymbol → SimpleRenderer(统一色)
结果：要素类型=行政区划, 渲染器=SimpleRenderer
⛔ 标注：行政区划面图层禁止标注（即使有 NAME 字段）
```

**示例C：hyda 水系面（面要素 + SimpleRenderer）**
```
图层：hyda
分析：geometryType=Polygon(2818要素), fields含GB(Integer)+NAME(String/60)
匹配：要素映射表（quick-ref §6） → hyda=水系面 → CIMPolygonSymbol → SimpleRenderer(天蓝统一色)
结果：要素类型=水系面, 渲染器=SimpleRenderer
标注：NAME字段，weihd魏碑体蓝色标注，HorizontalInPolygon面内放置
```

**示例D：hydl 水系线（线要素 + SimpleRenderer）**
```
图层：hydl
分析：geometryType=Polyline(13349要素), fields含GB(Integer)+NAME(String/60)
匹配：要素映射表（quick-ref §6） → hydl=水系线 → CIMLineSymbol → SimpleRenderer(天蓝统一色/0.375pt)
结果：要素类型=水系线, 渲染器=SimpleRenderer
标注：NAME字段，weihd魏碑体蓝色标注，River型OffsetCurved放置
注意：hydl虽有GB字段(210000-260000范围用于标注过滤)，但模板使用SimpleRenderer统一天蓝色实线
```

**示例E：lrdl 公路（线要素 + UniqueValueRenderer，双字段标注）**
```
图层：lrdl
分析：geometryType=Polyline(63001要素), fields含GB(Integer)+RN(String/7)+NAME(String/60)+RTEG(String/4)+TYPE(String/20)
匹配：要素映射表（quick-ref §6） → lrdl=公路 → CIMLineSymbol → UniqueValueRenderer按GB分类（标准 19 类，本次数据 15 个 GB 唯一值）
结果：要素类型=公路, 分类字段=GB
标注：NAME(名称)+RN(编号)双字段，24个LabelClass，SimHei/Arial字体，General型CenteredCurvedOnLine放置
符号：边线+主线双层符号，4大色系，0-13档alternateSymbols(L7→L8单→双层转折)
```

**示例F：lrrl 铁路（线要素 + UniqueValueRenderer，双层叠加符号，⛔ 禁止标注）**
```
图层：lrrl
分析：geometryType=Polyline(665要素), fields含GB(Integer)+RN(String/7)+NAME(String/60)
匹配：要素映射表（quick-ref §6） → lrrl=铁路 → CIMLineSymbol → UniqueValueRenderer按GB分类(410000-410202)
结果：要素类型=铁路, 分类字段=GB
⛔ 标注：铁路线图层禁止标注（电子地图标准强制规则）。切勿配置 labelClasses 或 set_label_class。
符号：黑白交替短横线——底层白色虚线+上层灰色实线（SymbolLayerDrawing双层叠加），GB分类码410000-410202
```

**示例G：北京_建筑物轮廓 居民地（面要素 + UniqueValueRenderer，非标图层名）**
```
图层：北京_建筑物轮廓
分析：geometryType=Polygon(222942要素), fields含CLASID(String/50)+GB(Integer)，无NAME字段
匹配：要素映射表（quick-ref §6） → 无直接命中 → 优先级2：Polygon+GB→居民地 → CIMPolygonSymbol → UniqueValueRenderer按GB分类
结果：要素类型=居民地, 分类字段=GB
⛔ 标注：居民地面图层禁止标注（即使有 NAME 字段）
注意：非标图层名("北京_建筑物轮廓")无法通过优先级1直接命中，需走优先级2字段推断匹配
```

**示例H：北京_绿地 绿地面（面要素 + SimpleRenderer，非标图层名）**
```
图层：北京_绿地
分析：geometryType=Polygon(4537要素), fields含NAME(String/100)+KIND(String/4)，无ELEMID字段
匹配：要素映射表（quick-ref §6） → 无直接命中 → 优先级2：Polygon+NAME+KIND，图层名含"绿地"→绿地
结果：要素类型=绿地, 渲染器=SimpleRenderer
符号：统一草绿填充 RGB(187,215,141) 无描边
⛔ 标注：绿地面图层禁止标注（即使有 NAME 字段）
注意：非标图层名("北京_绿地")走优先级2+3组合匹配（字段推断+模糊匹配）
```

**示例I：POI兴趣点图层（点要素 + UniqueValueRenderer，非标图层名，以"北京POI__抽稀"为例）**
```
图层：北京POI__抽稀（示例）
分析：geometryType=Point(9791要素), fields含TYPE(String)+NAME(String)+disp_level(Double)+符号(String)+Code(Double)
匹配：要素映射表（quick-ref §6） → 无直接命中 → 优先级2：Point+TYPE+NAME+disp_level → 典型POI结构 → 优先级3：图层名含"POI"确认
结果：要素类型=地名地址与兴趣点, 分类字段=TYPE
符号：CIMCharacterMarker(Public字体图标，对应191个TYPE符号定义)+CIMVectorMarker(乡镇圆点)，8个DisplayFilter按disp_level分级(L11-L18)
标注：NAME字段，19个LabelClass（按 Part 10.5 whereClause 匹配数据后配置），Python自动换行，TTB竖排
注意：POI是唯一使用Point几何+TYPE分类字段的图层，disp_level字段控制L11-L18显示层级分级；匹配完成后 → 进入 **Part 10.4「POI 图层电子地图符号批量更新」**（POI 不适用 10.7 八图层速查表）
```

> **关键规则**：
> - **简单渲染器图层**（水系线/水系面/行政区划面/绿地面）：`symbology_fields` 参数传空字符串 `""`，切勿传 `"null"` 字符串，否则 GP 工具将报 ERROR 800。
> - **字段名必须确认存在**：先通过步骤2确认字段存在，再决定符号化方案。
> - **如需显示标注**：仅对允许标注的图层（公路/水系线/水系面/POI）使用 Pro内置工具 `layer.enable_labels` 开启标注，或在 Python CIM API 脚本中显式设置 `layer_def.showLabels = True`。**禁标类图层（铁路/境界线/居民地/绿地/行政区划）不得开启。**

---

