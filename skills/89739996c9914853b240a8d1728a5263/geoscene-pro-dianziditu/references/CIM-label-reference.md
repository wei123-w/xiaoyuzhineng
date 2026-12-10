# CIM标注完整参考

## CIMLabelClass - 标注类

```json
{
  "type": "CIMLabelClass",
  "name": "类 1",                       // 默认名为"类 1"，从getDefinition()写入
  "ID": 0,                               // 标注类ID
  "expression": "def FindLabel([NAME]): ...",   // 标注表达式字符串（本技能标准资源全部为 Python 引擎）
  "expressionEngine": "Python",          // 取值：Python / Arcade / JScript（本技能标准资源统一用 Python）
  "featuresToLabel": "AllVisibleFeatures",  // 标准资源实际取值，见下方枚举
  "priority": 0,                         // 优先级（0最高）
  "textSymbol": { ... },                // 文本符号
  "whereClause": "",                     // SQL过滤
  "visibility": true,                    // 是否可见
  "labelPlacement": { ... }             // 放置属性（标准或Maplex）
}
```

**expressionEngine枚举：** Python, Arcade, JScript
**featuresToLabel枚举：** AllVisibleFeatures（本技能 47 个标准标注 JSON 的实际取值）, All, Selected, Visible

## CIMStandardLabelPlacementProperties

标准标注引擎放置属性。

| 属性 | 类型 | 说明 |
|------|------|------|
| featureWeight | long | 要素权重（0-1000） |
| labelWeight | long | 标注权重（0-1000） |
| numLabelsOption | string | 部分标注/全标注/无重复 |
| conflictResolution | string | 冲突解决策略 |
| placementType | string | Point/Line/Area放置类型 |

## CIMMaplexLabelPlacementProperties

Maplex标注引擎放置属性（功能更强）。

### 通用属性

| 属性 | 类型 | 说明 |
|------|------|------|
| alignmentType | string | Straight/Curved/Horizontal |
| featureType | string | Point/Line/Polygon |
| lineType | string | General/Street/Contour/River |
| conflictResolution | string | 标注冲突解决 |
| grainSize | MaplexUnit | 标注间距粒度 |
| reduceFontSizeStrategy | string | 缩减字号策略 |
| stepBetweenLabels | MaplexUnit | 标注间步距 |
| tolerance | MaplexUnit | 容差 |
| unit | MaplexUnit | 单位 |

### MaplexUnit枚举
Map, MM, Inch, Point, Percentage

### MaplexPointPlacementMethod枚举
- CenteredOnPoint
- AroundPoint
- TopLeft, TopCenter, TopRight
- RightTop, RightBottom
- BottomRight, BottomCenter, BottomLeft
- LeftBottom, LeftTop

### MaplexLineFeatureType枚举
- General: 通用线要素
- Street: 街道
- StreetAddressRange: 带地址范围的街道
- Contour: 等高线
- River: 河流

### MaplexPolygonPlacementMethod枚举
- HorizontalInPolygon: 面内水平放置
- StraightInPolygon: 面内直线放置
- CurvedInPolygon: 面内曲线放置
- HorizontalAroundPolygon: 面周围水平放置
- RepeatAlongBoundary: 沿边界重复放置
- CurvedAroundPolygon: 面周围曲线放置

## CIMTextSymbol - 文本符号

```json
{
  "type": "CIMTextSymbol",
  "blockAlignment": "Center",          // 对齐方式
  "height": 10,                        // 文本高度（点）
  "horizontalAlignment": "Center",    // 水平对齐
  "verticalAlignment": "Center",      // 垂直对齐
  "fontFamilyName": "Microsoft YaHei", // 字体族
  "fontStyleName": "Regular",         // 字体样式
  "fontType": "Regular",               // Regular/Bold/Italic/BoldItalic
  "haloSize": 1.5,                     // 光晕大小
  "symbol": {                          // ⚠️ 文字颜色在 symbol（CIMPolygonSymbol）里，不是直接 color
    "type": "CIMPolygonSymbol",
    "symbolLayers": [{
      "type": "CIMSolidFill",
      "enable": true,
      "color": { "type": "CIMRGBColor", "values": [0, 0, 0, 100] }
    }]
  },
  "haloSymbol": { ... },              // 光晕/晕圈效果
  "glyphPlacement": { ... },         // 字形放置
  "shadowSymbol": { ... }             // 阴影效果
}
```

> ⛔ **CIMTextSymbol 没有 `color` 属性，也没有 `fontSize` 属性**。文字颜色必须写在 `symbol`（CIMPolygonSymbol）→ `symbolLayers[0].color` 里，字号用 `height`（点值）。
> 完整访问路径（Python CIM API）：
> `labelClass.textSymbol.symbol`（CIMTextSymbol）→ `.symbol.symbolLayers[0].color`
> 详见 `part11/11-cim-api-steps.md` §11.1.7「文字颜色路径」与 §11.1.8 的路径差异表。

### 光晕效果 (haloSymbol)
```json
{
  "type": "CIMSymbolReference",
  "symbol": {
    "type": "CIMPolygonSymbol",
    "symbolLayers": [{
      "type": "CIMSolidFill",
      "enable": true,
      "color": { "type": "CIMRGBColor", "values": [255, 255, 255, 100] }
    }]
  }
}
```

> ⚠️ **实测踩坑**：在 `.lyrx` 文件中，部分图层的 `haloSymbol` **直接是 CIMPolygonSymbol**，没有 CIMSymbolReference 包装。即：
> - 规范：`CIMSymbolReference → CIMPolygonSymbol → symbolLayers`
> - 实测：`CIMPolygonSymbol` 直接 → `symbolLayers`
> 
> 如果按规范路径 `halo.symbol.symbolLayers` 遍历不到颜色，尝试直接用 `halo.symbolLayers`。

### 阴影效果 (shadowSymbol)
```json
{
  "type": "CIMSymbolReference",
  "symbol": {
    "type": "CIMPolygonSymbol",
    "symbolLayers": [{
      "type": "CIMSolidFill",
      "enable": true,
      "color": { "type": "CIMRGBColor", "values": [0, 0, 0, 50] }
    }]
  }
}
```

## 标注旋转

### CIMMaplexRotationProperties
```json
{
  "type": "CIMMaplexRotationProperties",
  "rotationType": "Geographic",   // Geographic(0)/Arithmetic(1)
  "rotationField": "ANGLE",
  "alignmentType": "Straight",
  "visualVariableInfoZ": {
    "type": "CIMVisualVariableInfo",
    "visualVariableInfoType": "Expression",  // None(0)/Expression(1)/Random(2)
    "valueExpressionInfo": {
      "type": "CIMExpressionInfo",
      "expression": "$feature.ANGLE",
      "returnType": "Numeric"
    }
  }
}
```

**rotationType：**
- Geographic: 0度=正北，顺时针
- Arithmetic: 0度=正东，逆时针

## 标注缩放

当使用referenceScale时，标注不随地图缩放变化。
通过 `generalPlacementProperties` 控制标注引擎行为。

## BarrierWeight枚举（标注障碍权重）
- None(0): 不作为障碍
- Low(1): 低权重
- Medium(2): 中等权重
- High(3): 高权重

## CIMGeneralPlacementProperties
```json
{
  "type": "CIMGeneralPlacementProperties",
  "placementEngine": "Standard"  // Standard/Maplex
}
```

> ⚠️ 类型名必须带 `CIM` 前缀（`CIMGeneralPlacementProperties`）；写成 `GeneralPlacementProperties` 会写出无效定义且不报错。
