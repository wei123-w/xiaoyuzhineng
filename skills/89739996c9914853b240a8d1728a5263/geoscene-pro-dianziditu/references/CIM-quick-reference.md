# CIM 快速参考手册

> 本文档是从 SKILL.md 提取的 CIM V3 知识库摘要（Part 1-9），涵盖制图工作流中常用的 CIM 结构、符号模式、标注配置、渲染器、电子地图映射等。

---

## Part 1: CIM V3 架构总览
> 完整规范见 `references/CIM-architecture.md`

### 1.1 CIM文档类型体系

| 文档类型 | 扩展名 | 根类型 | 用途 |
|---------|--------|--------|------|
| 图层文件 | .lyrx | CIMLayerDocument | 单一或多个图层的符号/渲染/标注定义 |
| 地图文件 | .mapx | CIMMapDocument | 完整地图（图层列表+地图属性） |
| 布局文件 | .pagx | CIMLayoutDocument | 页面布局（图框、图例、比例尺等） |
| 书签文件 | .bkmx | CIMBookmarkDocument | 空间书签集合 |
| 项目文件 | .aprx | CIMGISProject | 完整项目（地图+布局+数据连接） |

### 1.2 CIM核心继承链

```
CIMDefinition (name, URI, sourceURI, sourceModifiedTime, metadataURI, useSourceMetadata, sourcePortalUrl)
  └── CIMLayerDefinition (+ attribution, description, layerElevation, expanded, layerType, maxScale, minScale,
       transparency, visibility, popupInfo, blendingMode, showLegends, displayCacheType, layerEffects...)
        └── CIMFeatureLayerDefinition (+ autoGenerateFeatureTemplates, featureTable, selectable,
             selectionColor, selectionSymbol, displayFilters, featureSortInfos...)
              └── CIMFeatureLayer (type: "CIMFeatureLayer")
```

### 1.3 符号体系

**符号类型 → 符号层类型对应规则：**

| 符号类型 | 可包含的符号层类型 |
|---------|----------------|
| CIMPointSymbol | CIMMarker系列(CIMVectorMarker, CIMPictureMarker, CIMCharacterMarker), CIMStroke, CIMFill |
| CIMLineSymbol | CIMStroke系列(CIMSolidStroke, CIMPictureStroke, CIMDashStroke), CIMMarker |
| CIMPolygonSymbol | CIMFill系列(CIMSolidFill, CIMHatchFill, CIMGradientFill, CIMPictureFill), CIMStroke, CIMMarker |

**符号层分类：**
- **CIMMarker**: 绘制点状图形 → anchorPoint, anchorPointUnits, rotation, size, markerPlacement
  - CIMVectorMarker → frame, markerGraphics[] (CIMMarkerGraphic → geometry + CIMPolygonSymbol)
  - CIMCharacterMarker → characterIndex, fontFamilyName, fontStyleName
  - CIMPictureMarker → URL/base64编码图片
- **CIMStroke**: 绘制线状图形 → width, capStyle, joinStyle, miterLimit, color
  - CIMSolidStroke（实线）, CIMScaledStroke, CIMPictureStroke
- **CIMFill**: 绘制面状填充 → color, enable
  - CIMSolidFill（纯色填充）, CIMHatchFill, CIMGradientFill, CIMPictureFill

### 1.4 颜色模型

所有颜色继承自 `CIMColor`，包含 `colorSpace` 和 `values[]` 属性。
Alpha通道是values数组的最后一个值（0-100百分比，100=完全不透明）。

```json
// RGB颜色 - 最常用
{"type": "CIMRGBColor", "values": [255, 0, 0, 100]}  // 红色，100%不透明

// HSV颜色 - 适合色相变化
{"type": "CIMHSVColor", "values": [0, 100, 100, 100]}  // 红色

// HSL颜色
{"type": "CIMHSLColor", "values": [0, 100, 50, 100]}

// CMYK颜色 - 印刷用
{"type": "CIMCMYKColor", "values": [0, 100, 100, 0, 100]}

// Gray颜色
{"type": "CIMGrayColor", "values": [128, 100]}
```

**ColorSpaceType枚举：** RGB(1), CMYK(2), Gray(3), HSV(4), HLS(5), XYZ(7), LAB(8), Spot(9)

### 1.5 渲染器体系

**CIMRenderer继承链：**
```
CIMRenderer
  └── CIMVisualVariableRenderer (+ visualVariables[])
       ├── CIMSimpleRenderer (+ symbol, label, alternateSymbols[])
       ├── CIMUniqueValueRenderer (+ fields[], groups[], colorRamp, valueExpressionInfo)
       ├── CIMClassBreaksRenderer (+ field, breaks[], colorRamp, classificationMethod)
       ├── CIMProportionalRenderer
       ├── CIMHeatMapRenderer (+ radius, colorScheme, maxPixelIntensity)
       ├── CIMDotDensityRenderer
       ├── CIMChartRenderer
       └── CIMDictionaryRenderer
```

**CIMSimpleRenderer** - 所有要素同一符号：
```json
{
  "type": "CIMSimpleRenderer",
  "symbol": { "type": "CIMSymbolReference", "symbol": { ... } },
  "label": "图例标签",
  "description": "描述",
  "alternateSymbols": []
}
```

**CIMUniqueValueRenderer** - 按字段值分组渲染：
```json
{
  "type": "CIMUniqueValueRenderer",
  "fields": ["CLASSID"],
  "defaultSymbol": { ... },
  "defaultLabel": "其他",
  "useDefaultSymbol": true,
  "groups": [{
    "classes": [{
      "symbol": { ... },
      "values": ["4100"],
      "label": "高速公路"
    }]
  }],
  "valueExpressionInfo": {
    "type": "CIMExpressionInfo",
    "expression": "$feature.CLASSID",
    "returnType": "String"
  }
}
```

**CIMClassBreaksRenderer** - 分级渲染：
```json
{
  "type": "CIMClassBreaksRenderer",
  "field": "POPULATION",
  "classificationMethod": "NaturalBreaks",
  "breaks": [{
    "symbol": { ... },
    "upperBound": 10000,
    "label": "< 10,000"
  }],
  "minimumBreak": 0,
  "colorRamp": { ... }
}
```

**ClassificationMethod枚举：** DefinedInterval(0), EqualInterval(1), GeometricalInterval(2), Manual(3), NaturalBreaks(4), Quantile(5), StandardDeviation(6)

**CIMExpressionInfo** - Arcade表达式容器：
```json
{
  "type": "CIMExpressionInfo",
  "title": "名称",
  "expression": "$feature.FIELD_NAME",
  "name": "expression_name",
  "returnType": "String"
}
```

**CIMSymbolReference** - 符号引用包装器：
```json
{
  "type": "CIMSymbolReference",
  "symbol": { "type": "CIMPointSymbol", ... },
  "symbolName": "MySymbol",
  "minScale": 0,
  "maxScale": 0,
  "scaleDependentSizeVariation": []
}
```

---

## Part 2: 符号构建模式
> 完整规范见 `references/CIM-symbols-reference.md`

### 2.1 矢量标记符号（最常用点符号）

```json
{
  "type": "CIMPointSymbol",
  "symbolLayers": [{
    "type": "CIMVectorMarker",
    "enable": true,
    "size": 12,
    "anchorPoint": { "x": 0, "y": 0 },
    "anchorPointUnits": "Relative",
    "frame": { "xmin": -5, "ymin": -5, "xmax": 5, "ymax": 5 },
    "markerGraphics": [{
      "type": "CIMMarkerGraphic",
      "geometry": {
        "rings": [[[0,5],[5,0],[0,-5],[-5,0],[0,5]]],
        "type": "Polygon"
      },
      "symbol": {
        "type": "CIMPolygonSymbol",
        "symbolLayers": [
          { "type": "CIMSolidFill", "enable": true, "color": {"type":"CIMRGBColor","values":[255,0,0,100]} },
          { "type": "CIMSolidStroke", "enable": true, "width": 0.5,
            "color": {"type":"CIMRGBColor","values":[0,0,0,100]},
            "capStyle": "Round", "joinStyle": "Round" }
        ]
      }
    }]
  }]
}
```

### 2.2 实线符号

```json
{
  "type": "CIMLineSymbol",
  "symbolLayers": [{
    "type": "CIMSolidStroke",
    "enable": true,
    "width": 1.5,
    "capStyle": "Butt",
    "joinStyle": "Round",
    "miterLimit": 10,
    "color": { "type": "CIMRGBColor", "values": [0, 0, 0, 100] },
    "lineStyle3D": "Strip"
  }]
}
```

### 2.3 纯色填充+描边面符号

```json
{
  "type": "CIMPolygonSymbol",
  "symbolLayers": [
    {
      "type": "CIMSolidFill",
      "enable": true,
      "color": { "type": "CIMRGBColor", "values": [200, 230, 200, 100] }
    },
    {
      "type": "CIMSolidStroke",
      "enable": true,
      "width": 0.5,
      "color": { "type": "CIMRGBColor", "values": [100, 100, 100, 100] },
      "capStyle": "Round",
      "joinStyle": "Round"
    }
  ]
}
```

### 2.4 字符标记符号

```json
{
  "type": "CIMPointSymbol",
  "symbolLayers": [{
    "type": "CIMCharacterMarker",
    "enable": true,
    "fontFamilyName": "Arial",
    "fontStyleName": "Regular",
    "characterIndex": 64,
    "size": 14,
    "color": { "type": "CIMRGBColor", "values": [0, 0, 0, 100] }
  }]
}
```

### 2.5 渐变填充

```json
{
  "type": "CIMPolygonSymbol",
  "symbolLayers": [{
    "type": "CIMGradientFill",
    "enable": true,
    "gradientAngle": 0,
    "gradientPercentage": 100,
    "gradientRatio": 0.5,
    "colorRamp": {
      "type": "CIMLinearContinuousColorRamp",
      "fromColor": { "type": "CIMRGBColor", "values": [255, 255, 255, 100] },
      "toColor": { "type": "CIMRGBColor", "values": [0, 0, 255, 100] }
    }
  }]
}
```

---

## Part 3: 标注配置模式
> 完整规范见 `references/CIM-label-reference.md`

### 3.1 CIMLabelClass结构

```json
{
  "type": "CIMLabelClass",
  "name": "类 1",
  "expression": "def FindLabel([NAME]): ...",
  "expressionEngine": "Python",
  "featuresToLabel": "AllVisibleFeatures",
  "priority": 0,
  "textSymbol": {
    "type": "CIMSymbolReference",
    "symbol": {
      "type": "CIMTextSymbol",
      "blockAlignment": "Center",
      "height": 10,
      "horizontalAlignment": "Center",
      "verticalAlignment": "Center",
      "fontFamilyName": "Microsoft YaHei",
      "fontStyleName": "Regular",
      "fontType": "Regular",
      "haloSize": 1.5,
      "haloSymbol": {
        "type": "CIMPolygonSymbol",
        "symbolLayers": [{
          "type": "CIMSolidFill",
          "enable": true,
          "color": { "type": "CIMRGBColor", "values": [255, 255, 255, 100] }
        }]
      },
      "symbol": {
        "type": "CIMPolygonSymbol",
        "symbolLayers": [{
          "type": "CIMSolidFill",
          "enable": true,
          "color": { "type": "CIMRGBColor", "values": [0, 0, 0, 100] }
        }]
      }
    }
  },
  "whereClause": "",
  "visibility": true,
  "labelPlacement": {
    "type": "CIMMaplexLabelPlacementProperties"
  }
}
```

### 3.2 Maplex标注放置

**点要素放置方法 (MaplexPointPlacementMethod)：**
- CenteredOnPoint, AroundPoint, Eight cardinal directions (TopLeft, TopCenter, TopRight, RightTop, RightBottom, BottomRight, BottomCenter, BottomLeft, LeftBottom, LeftTop)

**线要素放置方法 (MaplexLineFeatureType)：**
- General, Street, StreetAddressRange, Contour, River

**面要素放置方法 (MaplexPolygonPlacementMethod)：**
- HorizontalInPolygon, StraightInPolygon, CurvedInPolygon, HorizontalAroundPolygon, RepeatAlongBoundary, CurvedAroundPolygon

**MaplexUnit：** Map, MM, Inch, Point, Percentage

### 3.3 标注旋转

```json
{
  "rotation": {
    "type": "CIMMaplexRotationProperties",
    "rotationType": "Geographic",
    "rotationField": "ANGLE",
    "alignmentType": "Straight",
    "visualVariableInfoZ": {
      "type": "CIMVisualVariableInfo",
      "visualVariableInfoType": "Expression",
      "valueExpressionInfo": {
        "type": "CIMExpressionInfo",
        "expression": "$feature.ANGLE"
      }
    }
  }
}
```

---

## Part 4: 图层定义模式

### 4.1 CIMFeatureLayer完整结构

```json
{
  "type": "CIMFeatureLayer",
  "name": "图层名称",
  "uRI": "CIMPATH=__1/layername.json",
  "sourceModifiedTime": null,
  "useSourceMetadata": true,
  "description": "",
  "layerElevation": {
    "type": "CIMLayerElevationSurface",
    "elevationSurfaceLayerURI": ""
  },
  "expanded": true,
  "layerType": "Operational",
  "maxScale": 0,
  "minScale": 0,
  "showLegends": true,
  "transparency": 0,
  "visibility": true,
  "displayCacheType": "Permanent",
  "showPopups": true,
  "serviceLayerID": -1,
  "blendingMode": "Alpha",
  "autoGenerateFeatureTemplates": true,
  "featureTable": {
    "type": "CIMFeatureTable",
    "dataConnection": {
      "type": "CIMStandardDataConnection",
      "workspaceConnectionString": "",
      "workspaceFactory": "FileGeodatabase",
      "dataset": "dataset_name",
      "featureClass": "feature_class_name"
    }
  },
  "renderer": {
    "type": "CIMSimpleRenderer",
    "symbol": { ... }
  },
  "labelClasses": [...]
}
```

### 4.2 CIMGroupLayer

```json
{
  "type": "CIMGroupLayer",
  "name": "图层组名称",
  "uRI": "CIMPATH=__1/groupname.json",
  "expanded": true,
  "visibility": true,
  "layerType": "Operational",
  "transparency": 0,
  "showLegends": true,
  "subLayers": ["子图层URI1", "子图层URI2"]
}
```

### 4.3 图层比例尺可见性

> 📌 **语义以 `core-rules.md` §8.1 为准**（本节只讲取值，不另立说法）：`minScale` 是**拉远极限**（分母**大于**它就隐藏，数值**较大**）；`maxScale` 是**拉近极限**（分母**小于**它就隐藏，数值**较小**）。恒有 `minScale >= maxScale`；某一侧为 `0` 表示该侧不限制。

- `minScale`（拉远极限，数值较大）：拉远到分母大于此值后隐藏
- `maxScale`（拉近极限，数值较小）：拉近到分母小于此值后隐藏
- 典型设置（**取电子地图标准阶梯的真实值，勿自造**）：
  - L11：minScale=288895.85, maxScale=144447.93
  - L14：minScale=36111.98, maxScale=18055.99
  - L18：minScale=2257, maxScale=1127
  > ⚠️ 本技能全部图层的比例尺一律从 `resources/电子地图标准CIM定义/` 的 JSON 程序化读取（规则8）；POI 分级的 8 级取 `11-poi-density-protocol.md`「唯一权威表」，不要用"1:5万=50000"这类整数近似值代替。

---

## Part 5: 文档结构
> 完整规范见 `references/CIM-map-document-reference.md`

### 5.1 .lyrx文件（CIMLayerDocument）

```json
{
  "type": "CIMLayerDocument",
  "version": "3.5.0",
  "build": 57366,
  "layers": ["CIMPATH=__1/layername.json"],
  "tables": [],
  "layerDefinitions": [{ "type": "CIMFeatureLayer", ... }],
  "binaryReferences": [],
  "tableDefinitions": [],
  "RGBColorProfile": "",
  "CMYKColorProfile": ""
}
```

### 5.2 .mapx文件（CIMMapDocument）

```json
{
  "type": "CIMMapDocument",
  "version": "3.5.0",
  "build": 57366,
  "mapDefinition": {
    "type": "CIMMap",
    "name": "地图名称",
    "uRI": "",
    "layers": ["图层URI列表"],
    "defaultViewingMode": "Map",
    "mapType": "Map",
    "backgroundColor": { "type": "CIMRGBColor", "values": [255, 255, 255, 100] },
    "spatialReference": { ... },
    "defaultExtent": { ... },
    "defaultScale": 1000000,
    "referenceScale": 0,
    "scales": [
      { "type": "CIMScale", "scale": 5000000 },
      { "type": "CIMScale", "scale": 2000000 },
      { "type": "CIMScale", "scale": 1000000 }
    ]
  },
  "layerDefinitions": [{ ... }],
  "binaryReferences": []
}
```

> **CIM 标注路径指南**：
> - 文字颜色：`textSymbol.symbol.symbol.symbolLayers[i].color`（易漏一层`.symbol`）
> - 光晕颜色：`textSymbol.symbol.haloSymbol.symbolLayers[i].color`（haloSymbol直接是CIMPolygonSymbol）
> - callout背景：`textSymbol.symbol.callout.backgroundSymbol.symbolLayers[i].color`
> - 这些路径在Python CIM API中通用（注意Python API需要判None）

**MapType枚举：** Map(0), Scene(1), Basemap(2), NetworkDiagram(3), ContainmentMap(4), LinkChart(5)

### 5.3 CIMMapDefinition关键属性

| 属性 | 类型 | 说明 |
|------|------|------|
| backgroundColor | Color | 地图背景色 |
| spatialReference | SpatialReference | 地图坐标系 |
| defaultScale | double | 默认显示比例尺 |
| referenceScale | double | 参考比例尺（符号/标注不随缩放变化） |
| defaultExtent | Envelope | 默认显示范围 |
| scales | CIMScale[] | 命名比例尺列表 |
| clipToFullExtent | boolean | 是否裁切到完整范围 |
| enableWraparound | boolean | 是否启用环绕显示 |
| simulateOverprint | boolean | 是否模拟叠印 |

---

## Part 6: 标准电子地图符号映射

### 6.1 要素类型与符号对应

> **【规则统一说明】**：以下表中"标注规则"以**实战流程（Part 10.7+）为准**：行政区划面 / 绿地面 / 居民地面 / 境界线 / 铁路线 **一律禁止标注**（电子地图标准强制规则）。

| 代码 | 要素类型 | 几何 | 符号类型 | 渲染方式 | 典型样式与标注规则 |
|------|---------|------|---------|---------|-------------------|
| lrrl | 铁路 | Line | CIMLineSymbol | UniqueValue(GB) | 黑白双层叠加符号（白虚线1.2pt+灰实线1.65pt）；**⛔ 禁止标注** |
| lrdl | 公路 | Line | CIMLineSymbol | UniqueValue(GB) | 19类标准4色系（紫高速/橙国道/黄省道/黄绿县道/白灰其他，实战按数据实际存在匹配），边线+主线双层，**0~13档**alternateSymbols（按类别不同）；✅ 最多24个LabelClass（名称+编号） |
| hydl | 水系线 | Line | CIMLineSymbol | SimpleRenderer | 浅蓝实线RGB(171,198,239) 0.375pt；✅ 2个标注类（weihd魏碑体，L11-L12/L13-L18） |
| hyda | 水系面 | Polygon | CIMPolygonSymbol | SimpleRenderer | 浅蓝填充+描边RGB(171,198,239)；✅ 2个标注类（weihd魏碑体，HorizontalInPolygon） |
| resa | 居民地 | Polygon | CIMPolygonSymbol | UniqueValue(GB) | 浅米填充RGB(231,222,208)+深棕描边RGB(100,79,58)，alternateSymbols双档；**⛔ 禁止标注** |
| VEGA/绿地 | 植被/绿地 | Polygon | CIMPolygonSymbol | SimpleRenderer | 浅黄绿RGB(187,215,141)无描边；**⛔ 禁止标注** |
| APROPL | 行政区划 | Polygon | CIMPolygonSymbol | SimpleRenderer | 乳白RGB(245,244,238)（填充=描边同色）；**⛔ 禁止标注** |
| ABOULN | 境界线 | Line | CIMLineSymbol | UniqueValue(GB) | 4类标准编码（610200/620201/620202/630201），已定实线/未定虚线，多级alternateSymbols；**⛔ 禁止标注** |
| POI | 兴趣点 | Point | CIMPointSymbol | UniqueValue(TYPE) | CIMCharacterMarker(Public字体)+CIMVectorMarker(乡镇圆点)，8个DisplayFilter(L11-L18)；✅ **19个**LabelClass（**13 地名** Python + 6 POI Python） |

> **完整参考知识**：各图层的电子地图标准 CIM 结构（符号、渲染、标注、GB 编码范围、JSON 骨架）以 `resources/电子地图标准CIM定义/` 下的标准 JSON 定义（符号渲染/标注/显示级别）为准。

### 6.2 多比例尺显示策略

| 层级 | 比例尺范围 | 显示内容 |
|------|-----------|---------|
| L4 | 1:500万+ | 省级行政区划、主要河流、铁路干线 |
| L8 | 1:100万-1:500万 | 地级市、主要公路、水系、省级边界 |
| L12 | 1:5万-1:100万 | 县级行政区划、县道、详细水系、居民地 |
| L16 | 1:5000-1:5万 | 乡镇、村级道路、建筑物、详细POI |

---

## Part 7: 视觉变量
> 完整规范见 `references/CIM-renderers-reference.md`

### 7.1 视觉变量类型

| 变量类型 | CIM类型 | 控制属性 |
|---------|---------|---------|
| 颜色 | CIMColorVisualVariable / CIMColorClassBreaksVisualVariable | 颜色随属性变化 |
| 大小 | CIMSizeVisualVariable / CIMSizeClassBreaksVisualVariable | 大小随属性变化 |
| 透明度 | CIMTransparencyVisualVariable | 透明度随属性变化 |
| 旋转 | CIMRotationVisualVariable | 旋转角度随属性变化 |

### 7.2 SizeVisualVariable示例

```json
{
  "type": "CIMSizeVisualVariable",
  "visualVariableInfoType": "Graduated",
  "expression": "$feature.POPULATION",
  "minSize": 4,
  "maxSize": 30,
  "minValue": 1000,
  "maxValue": 100000,
  "valueExpressionInfo": {
    "type": "CIMExpressionInfo",
    "expression": "$feature.POPULATION",
    "returnType": "Numeric"
  }
}
```

---

## Part 8: 颜色色带

### 8.1 色带类型

| 色带类型 | CIM类型 | 说明 |
|---------|---------|------|
| 线性连续 | CIMLinearContinuousColorRamp | CIELAB线性过渡 |
| 极坐标连续 | CIMPolarContinuousColorRamp | HSV色轮路径过渡 |
| 随机HSV | CIMRandomHSVColorRamp | HSV范围内随机 |
| 固定离散 | CIMFixedColorRamp | 预定义离散颜色列表 |
| 多段组合 | CIMMultipartColorRamp | 多个色带组合 |

---

## Part 9: 几何效果

几何效果动态改变符号几何形状。通过符号层的 `effects` 属性应用。

```json
{
  "type": "CIMSolidStroke",
  "enable": true,
  "width": 1,
  "effects": [{
    "type": "CIMGeometricEffectBuffer",
    "size": 2
  }]
}
```

> ⚠️ 效果类型名必须带 `CIM` 前缀（`CIMGeometricEffectBuffer` / `CIMGeometricEffectDashes` / `CIMGeometricEffectOffset` / `CIMGeometricEffectMove` / `CIMGeometricEffectRotate` / `CIMGeometricEffectTaperedPolygon` / `CIMGeometricEffectWave` 等）；漏掉前缀会写出无效定义且**不报错**。
