# CIM渲染器完整参考

## 渲染器继承体系

```
CIMRenderer (空基类)
  └── CIMVisualVariableRenderer (+ visualVariables[])
       ├── CIMSimpleRenderer
       ├── CIMUniqueValueRenderer
       ├── CIMClassBreaksRenderer
       ├── CIMProportionalRenderer
       ├── CIMHeatMapRenderer
       ├── CIMDotDensityRenderer
       ├── CIMChartRenderer
       └── CIMDictionaryRenderer
```

## CIMSimpleRenderer - 简单渲染

所有要素使用同一符号。**最常用的渲染器**。

```json
{
  "type": "CIMSimpleRenderer",
  "symbol": {
    "type": "CIMSymbolReference",
    "symbol": { "type": "CIMPointSymbol", ... },
    "alternateSymbols": []        // ⚠️ 备选符号挂在 symbol（CIMSymbolReference）上，不在 renderer 上
  },
  "label": "图例标签",
  "description": "描述文字",
  "patch": "Default",  // PatchShape枚举
  "customPatch": { ... }
}
```

> 📌 **备选符号的位置（容易写错）**：
> - SimpleRenderer → `renderer.symbol.alternateSymbols[]`
> - UniqueValueRenderer → `renderer.groups[i].classes[j].alternateSymbols[]`（CIMUniqueValueClass 继承自 CIMSymbolReference）
> - 都不是 `renderer.alternateSymbols`。

**PatchShape枚举：** Default, Circle, Rectangle, Triangle, Pentagon, Hexagon, Plus, Star, Cross, Diamond, Gear

## CIMUniqueValueRenderer - 唯一值渲染

按字段值对要素分组，每组使用不同符号。

```json
{
  "type": "CIMUniqueValueRenderer",
  "fields": ["CLASSID", "GB"],        // 分类字段数组（最多3个）
  "groups": [{
    "heading": "一级分类标题",
    "classes": [{
      "symbol": { "type": "CIMSymbolReference", ... },
      "values": ["4100", "GB4100"],    // 与fields对应的值数组
      "label": "高速公路",
      "description": ""
    }]
  }],
  "defaultSymbol": { ... },
  "defaultLabel": "其他值",
  "defaultDescription": "",
  "defaultSymbolPatch": "Default",
  "defaultSymbolCustomPatch": { ... },
  "useDefaultSymbol": true,
  "isDefaultSymbolVisible": true,
  "colorRamp": { ... },               // 自动生成颜色时使用的色带
  "styleGallery": "",                 // 样式库名
  "valueExpressionInfo": {            // Arcade表达式（可选，优先于fields）
    "type": "CIMExpressionInfo",
    "expression": "$feature.CLASSID",
    "returnType": "String"
  },
  "polygonSymbolColorTarget": "FillAndOutline",
  "showClassVisibility": true
}
```

**polygonSymbolColorTarget枚举：**
- FillAndOutline: 同时修改填充和描边
- FillOnly: 仅修改填充
- OutlineOnly: 仅修改描边

**重要：** 当fields和valueExpressionInfo同时存在时，valueExpressionInfo优先。

## CIMClassBreaksRenderer - 分级渲染

按数值字段将要素分成多个级别，每级不同符号。

```json
{
  "type": "CIMClassBreaksRenderer",
  "field": "POPULATION",              // 分级字段
  "classBreakType": "GraduatedColor", // GraduatedColor/GraduatedSymbols
  "classificationMethod": "NaturalBreaks",
  "minimumBreak": 0,
  "minimumLabel": "< 1000",
  "backgroundSymbol": { ... },         // 毕业符号背景
  "barrierWeight": "None",
  "heading": "",
  "drawGraduatedSymbolsAboveAllLayers": false,
  // CIMClassBreaksProperties:
  "breaks": [{
    "symbol": { ... },
    "upperBound": 10000,
    "label": "1,000 - 10,000",
    "description": ""
  }, {
    "symbol": { ... },
    "upperBound": 50000,
    "label": "10,000 - 50,000",
    "description": ""
  }],
  "showClassGaps": true,
  "showInAscendingOrder": false,
  "useDefaultSymbol": false,
  "defaultSymbol": { ... },
  "defaultLabel": "> 50,000",
  "numberFormat": { ... },
  // CIMDataNormalization:
  "normalizationField": "AREA",
  "normalizationType": "Field",
  "normalizationTotal": 0,
  // CIMDataExclusion:
  "exclusionClause": "",
  "exclusionSymbol": { ... },
  "useExclusionSymbol": false,
  // ColorRamp:
  "colorRamp": { ... }
}
```

**ClassificationMethod枚举：**
| 值 | 方法 | 说明 |
|----|------|------|
| 0 | DefinedInterval | 自定义间隔 |
| 1 | EqualInterval | 等间隔 |
| 2 | GeometricalInterval | 几何间隔 |
| 3 | Manual | 手动分类 |
| 4 | NaturalBreaks | 自然断裂点（Jenks） |
| 5 | Quantile | 分位数 |
| 6 | StandardDeviation | 标准差 |

**DataNormalizationMethod枚举：**
- None(0): 不归一化
- Field(1): 按字段归一化
- Log(2): 对数归一化
- Percentage(3): 百分比
- SquareRoot(4): 平方根

**ClassBreakType枚举：**
- GraduatedColor(0): 分级颜色
- GraduatedSymbols(1): 分级符号

## CIMHeatMapRenderer - 热力图渲染

```json
{
  "type": "CIMHeatMapRenderer",
  "colorScheme": { ... },
  "field": "WEIGHT_FIELD",            // 权重字段
  "radius": 50,                       // 搜索半径（点单位）
  "rendererQuality": 5,               // 0-10，10最佳
  "heading": "",
  "minLabel": "低密度",
  "maxLabel": "高密度",
  "maxPixelIntensity": 100,
  "pixelIntensityStops": [1, 50, 100],
  "autoAdjustPixelIntensity": true,
  "referenceScale": 0
}
```

## CIMExpressionInfo - Arcade表达式

```json
{
  "type": "CIMExpressionInfo",
  "title": "表达式标题",
  "expression": "$feature.FIELD_NAME",
  "name": "expression_name",
  "returnType": "String"   // Default(0)/String(1)/Numeric(2)
}
```

**ExpressionReturnType枚举：** Default(0), String(1), Numeric(2)

## CIMSymbolReference - 符号引用

```json
{
  "type": "CIMSymbolReference",
  "symbol": { ... },                   // 实际符号对象
  "symbolName": "MySymbol",
  "stylePath": "",                     // 样式路径（保留）
  "primitiveOverrides": [],            // 渲染器传入的原语覆盖
  "minScale": 0,
  "maxScale": 0,
  "scaleDependentSizeVariation": [],
  "minDistance": 0,                     // 3D可见最小距离
  "maxDistance": 0                      // 3D可见最大距离
}
```

## 视觉变量

### CIMVisualVariable (基类)
```json
{ "type": "CIMVisualVariable", "authoringInfo": { ... } }
```

### CIMColorVisualVariable - 颜色变量
```json
{
  "type": "CIMColorVisualVariable",
  "expression": "$feature.POPULATION",
  "colorRamp": { ... },
  "minValue": 0,
  "maxValue": 100000,
  "normalizationField": "",
  "normalizationType": "None",
  "valueExpressionInfo": { ... }
}
```

### CIMColorClassBreaksVisualVariable - 分级颜色变量
```json
{
  "type": "CIMColorClassBreaksVisualVariable",
  "colorChannelTarget": "All",   // SV(0)/All(1)
  "classificationMethod": "NaturalBreaks",
  "breaks": [{ ... }],
  "useClassBreaks": true
}
```

### CIMSizeVisualVariable - 大小变量
```json
{
  "type": "CIMSizeVisualVariable",
  "expression": "$feature.POPULATION",
  "minSize": 4,
  "maxSize": 30,
  "minValue": 1000,
  "maxValue": 100000,
  "valueExpressionInfo": { ... },
  "variableType": "Graduated",    // None(0)/Expression(1)/Random(2)/Proportional(3)/Graduated(4)
  "valueShape": "Circle",        // Unknown(0)/Circle(1)/Square(2)
  "valueUnits": { ... },
  "valueRepresentation": "Radius", // Radius(0)/Area(1)/Distance(2)/Width(3)
  "axis": "AllAxes",             // HeightAxis(0)/WidthAxis(1)/DepthAxis(2)/WidthAndDepthAxes(3)/AllAxes(4)
  "target": "",
  "normalizationField": "",
  "normalizationType": "None",
  "sizeValues": [],
  "dataValues": []
}
```

### CIMSizeClassBreaksVisualVariable - 分级大小变量
```json
{
  "type": "CIMSizeClassBreaksVisualVariable",
  "templateSymbol": { ... },
  "drawSizeMarkerSymbolsAboveAllLayers": false,
  "classificationMethod": "NaturalBreaks",
  "breaks": [{ ... }],
  "useClassBreaks": true
}
```

### CIMTransparencyVisualVariable - 透明度变量
```json
{
  "type": "CIMTransparencyVisualVariable",
  "expression": "$feature.DENSITY",
  "minValue": 0,
  "maxValue": 100,
  "valueExpressionInfo": { ... }
}
```

### CIMRotationVisualVariable - 旋转变量
```json
{
  "type": "CIMRotationVisualVariable",
  "expression": "$feature.ANGLE",
  "valueExpressionInfo": { ... },
  "rotationType": "Geographic",     // Geographic(0)/Arithmetic(1)
  "rotationExpressionZ": { ... }
}
```

## CIMClassBreak - 分级断裂点

```json
{
  "symbol": { "type": "CIMSymbolReference", ... },
  "upperBound": 10000,
  "label": "1,000 - 10,000",
  "description": ""
}
```

## CIMVisualVariableAuthoringInfo

```json
{
  "type": "CIMVisualVariableAuthoringInfo",
  "minSliderValue": 0,
  "maxSliderValue": 100000,
  "theme": ["主题名"],
  "showLegend": true,
  "heading": "",
  "numberOfHistogramBins": 20
}
```

## CIMStringMap - 键值对

```json
{
  "type": "CIMStringMap",
  "key": "key_name",
  "value": "value_string"
}
```
