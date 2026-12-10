# Part 11 — 11.1.6 修改类型与代码模板（A-J）

> 原 part11-workflow.md 章节（含 Python CIM API 全套 A-J 标准模板），供按需读取。

#### 11.1.6 完整的修改类型与代码模板

**A. 修改SimpleRenderer符号颜色（面/线/点通用）**

```python
# 获取当前CIM定义
cim_lyr = lyr.getDefinition("V3")

# ⛔ 不要假定符号层索引。标准面符号既有 [CIMSolidStroke, CIMSolidFill]
#    （居民地 / 水系面 / 行政区划，描边在下、填充在上），也有单层 [CIMSolidFill]（绿地）。
#    写死 [0] 会把"改填充"变成"改描边"——不报错，但用户只看到颜色没变。
symbol_layers = cim_lyr.renderer.symbol.symbol.symbolLayers
targets = [sl for sl in symbol_layers if sl.type == "CIMSolidFill"] or symbol_layers
for sl in targets:
    sl.color.values = [255, 0, 0, 100]  # 红色，100%不透明（面改填充 / 线点改自身）
# 注：点要素若为 CIMCharacterMarker / CIMVectorMarker，颜色挂在其嵌套符号上
#     （marker.symbol(CIMPolygonSymbol).symbolLayers[0].color），此时改 marker.symbol 那一层，不要改 marker 自身。

lyr.setDefinition(cim_lyr)
```

**B. 修改线符号线宽和端点样式**

```python
cim_lyr = lyr.getDefinition("V3")
symbol_layer = cim_lyr.renderer.symbol.symbol.symbolLayers[0]
symbol_layer.width = 2.5            # 线宽 2.5pt
symbol_layer.capStyle = "Round"     # 端点样式: Round/Butt/Square
symbol_layer.joinStyle = "Miter"    # 连接样式: Round/Miter/Bevel
lyr.setDefinition(cim_lyr)
```

**C. 修改标注文字样式（⚠️ 必须参考参考文档实际 JSON 结构，不可猜测属性路径）**

```python
cim_lyr = lyr.getDefinition("V3")

for label_class in cim_lyr.labelClasses:
    # ⚠️ labelClasses 元素已是 CIMLabelClass 对象，无需 getDefinition()
    # textSymbol 在 Python CIM API 中是 CIMSymbolReference，需 .symbol 解包到 CIMTextSymbol
    ts = label_class.textSymbol.symbol  # CIMTextSymbol

    # 修改字体（textSymbol 是 CIMSymbolReference → .symbol 才是 CIMTextSymbol）
    ts.fontFamilyName = "SimHei"
    ts.height = 12                     # ⚠️ 字号字段是 height，CIM 没有 fontSize
    ts.fontStyleName = "Regular"

    # 修改文字填充颜色：
    # CIMTextSymbol.symbol = CIMPolygonSymbol → symbolLayers[0] = 文字填充色
    ts.symbol.symbolLayers[0].color.values = [100, 79, 58, 100]

    # 修改光晕颜色（需判空：部分 LabelClass 可能 haloSymbol 为 None）
    if ts.haloSymbol is not None:
        ts.haloSymbol.symbolLayers[0].color.values = [255, 255, 255, 85]

lyr.setDefinition(cim_lyr)
```

**D. 修改标注表达式（默认 Python 引擎；Arcade 仅按需）**

> ⚠️ **引擎约定**：`resources/电子地图标准CIM定义/` 下 47 个标注 JSON 的 `expressionEngine` 全部是 `Python`。**默认用 Python**；Arcade 仅在用户明确要求时使用，且必须同时改 `expression` 与 `expressionEngine`。换行转义陷阱见踩坑 #17。

```python
cim_lyr = lyr.getDefinition("V3")

# Python 引擎表达式：源码中每行以「反斜杠 + n」分隔，
# 而需要"输出里带换行"的地方写成两个反斜杠 + n（见下方 '\\n'）
new_expr = (
    "def FindLabel([NAME]):\n"
    "    if len([NAME]) > 6:\n"
    "        mid = len([NAME]) // 2\n"
    "        return [NAME][:mid] + '\\n' + [NAME][mid:]\n"
    "    else:\n"
    "        return [NAME]"
)

for label_class in cim_lyr.labelClasses:
    # ⚠️ labelClasses 元素已是 CIMLabelClass 对象，直接访问 expression
    label_class.expression = new_expr
    label_class.expressionEngine = "Python"

lyr.setDefinition(cim_lyr)
```

> Arcade 备选（仅当用户明确要求）：`label_class.expression = "$feature.NAME"` 且 `label_class.expressionEngine = "Arcade"`。

**E. 修改UniqueValueRenderer中特定分类的符号**

```python
cim_lyr = lyr.getDefinition("V3")
renderer = cim_lyr.renderer

# 遍历所有group和class找到目标
for group in renderer.groups:
    for cls in group.classes:
        if cls.values and "4101" in cls.values:  # 按分类值定位
            cls.symbol.symbol.symbolLayers[0].color.values = [255, 165, 0, 100]  # 橙色
            cls.label = "高速公路（修改后）"

lyr.setDefinition(cim_lyr)
```

**F. 添加新的UniqueValue分类**

```python
cim_lyr = lyr.getDefinition("V3")

# 新建分类符号（复制现有符号作为模板）
import copy
new_symbol = copy.deepcopy(cim_lyr.renderer.groups[0].classes[0].symbol)
new_symbol.symbol.symbolLayers[0].color.values = [128, 0, 128, 100]

# 新建分类
new_class = {
    "type": "CIMUniqueValueClass",
    "values": ["9999"],
    "label": "新增类别",
    "patch": "Default",
    "symbol": new_symbol,
    "visible": True
}

# 添加到现有group或新建group
cim_lyr.renderer.groups[0].classes.append(new_class)
lyr.setDefinition(cim_lyr)
```

**G. 修改图层比例尺可见范围**

```python
cim_lyr = lyr.getDefinition("V3")
cim_lyr.minScale = 500000   # 拉远极限：分母 > 500000（更远）时隐藏 → 即 1:50万 以内（更近）可见
cim_lyr.maxScale = 20000    # 拉近极限：分母 < 20000（更近）时隐藏 → 即 1:2万 以外（更远）可见
lyr.setDefinition(cim_lyr)
```

> 📌 语义以 `core-rules.md` §8.1 为准：`minScale` 数值**较大**、`maxScale` 数值**较小**，恒有 `minScale >= maxScale`；任一侧为 `0` 表示不限制。（原注释把 minScale 写成"1:50万以下可见"是反的，已修正。）

**H. 修改图层透明度**

```python
cim_lyr = lyr.getDefinition("V3")
cim_lyr.transparency = 30   # 30%透明度
lyr.setDefinition(cim_lyr)
```

**I. 修改面符号描边**

```python
cim_lyr = lyr.getDefinition("V3")
# 面符号描边：按 type 取 CIMSolidStroke（标准面符号里描边可能是 [0] 也可能是 [1]，绿地则根本没有描边）
stroke = next((sl for sl in cim_lyr.renderer.symbol.symbol.symbolLayers
               if sl.type == "CIMSolidStroke"), None)
if stroke is None:
    print("该符号没有 CIMSolidStroke（如绿地无描边）——需先追加描边层，不要写死索引")
else:
    stroke.width = 1.0
    stroke.color.values = [50, 50, 50, 100]
    stroke.capStyle = "Round"
    stroke.joinStyle = "Round"
lyr.setDefinition(cim_lyr)
```

**J. 切换标注放置策略**

```python
cim_lyr = lyr.getDefinition("V3")
for label_class in cim_lyr.labelClasses:
    # ⚠️ labelClasses 元素已是 CIMLabelClass 对象，直接访问属性
    label_class.labelPlacement.pointPlacementMethod = "AroundPoint"  # 点标注
    # label_class.labelPlacement.lineFeatureType = "River"           # 线标注
    # label_class.labelPlacement.polygonPlacementMethod = "HorizontalInPolygon"  # 面标注
lyr.setDefinition(cim_lyr)
```

