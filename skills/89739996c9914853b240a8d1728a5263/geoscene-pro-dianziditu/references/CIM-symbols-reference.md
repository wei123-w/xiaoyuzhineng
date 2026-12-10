# CIM符号完整参考

## 符号类型体系

### 符号类型 → 可包含的符号层类型

| 符号类型 | CIM类型 | Marker层 | Stroke层 | Fill层 |
|---------|---------|----------|----------|--------|
| 点符号 | CIMPointSymbol | ✅ | ✅ | ✅ |
| 线符号 | CIMLineSymbol | ✅ | ✅ | - |
| 面符号 | CIMPolygonSymbol | ✅ | ✅ | ✅ |
| 文本符号 | CIMTextSymbol | - | - | - |
| 3D网格 | CIMMeshSymbol | - | - | - |

## CIMSymbolLayer 基类属性

| 属性 | 类型 | 说明 |
|------|------|------|
| animations | [] | 动画列表 |
| effects | [] | 几何效果列表 |
| enable | boolean | 是否启用 |
| name | string | 层名称 |
| colorLocked | boolean | 颜色是否锁定（不可被渲染器修改） |
| primitiveName | string | 原语名称 |
| overprint | Overprint | 叠印设置 |

## CIMMarker 符号层基类属性

继承 CIMSymbolLayer，增加：

| 属性 | 类型 | 说明 |
|------|------|------|
| anchorPoint | Point | 锚点位置 {x, y} |
| anchorPointUnits | string | "Relative"/"Absolute" |
| rotation | double | 旋转角度 |
| size | double | 大小（点） |
| offsetX/Y/Z | double | 偏移 |
| markerPlacement | CIMMarkerPlacement | 标记放置 |

## Marker层详细类型

### CIMVectorMarker（矢量标记 - 最常用）

```json
{
  "type": "CIMVectorMarker",
  "enable": true,
  "size": 12,
  "anchorPoint": { "x": 0, "y": 0 },
  "anchorPointUnits": "Relative",
  "frame": { "xmin": -6, "ymin": -6, "xmax": 6, "ymax": 6 },
  "markerGraphics": [{
    "type": "CIMMarkerGraphic",
    "geometry": {
      "type": "Polygon",
      "rings": [[[0,6],[6,0],[0,-6],[-6,0],[0,6]]]
    },
    "symbol": {
      "type": "CIMPolygonSymbol",
      "symbolLayers": [
        { "type": "CIMSolidFill", "enable": true, "color": {...} },
        { "type": "CIMSolidStroke", "enable": true, "width": 0.5, "color": {...} }
      ]
    }
  }]
}
```

**关键属性：**
- `frame`: 符号边界框 {xmin, ymin, xmax, ymax}，所有内部几何基于此坐标系
- `markerGraphics`: 图形数组，每个包含geometry(几何形状)+symbol(填充/描边)
- `anchorPoint`: (0,0)为中心，(-0.5, -0.5)为左下角，使用Relative时基于frame

### CIMCharacterMarker（字符标记）

```json
{
  "type": "CIMCharacterMarker",
  "enable": true,
  "fontFamilyName": "Arial",
  "fontStyleName": "Regular",
  "characterIndex": 64,
  "size": 14,
  "color": { "type": "CIMRGBColor", "values": [0, 0, 0, 100] }
}
```

### CIMPictureMarker（图片标记）

```json
{
  "type": "CIMPictureMarker",
  "enable": true,
  "size": 12,
  "sourceURL": "path/to/image.png",
  "rotateWithTransform": false
}
```

## Stroke层详细类型

### CIMSolidStroke（实线 - 最常用）

```json
{
  "type": "CIMSolidStroke",
  "enable": true,
  "width": 1.5,
  "color": { "type": "CIMRGBColor", "values": [0, 0, 0, 100] },
  "capStyle": "Butt",
  "joinStyle": "Round",
  "miterLimit": 10,
  "lineStyle3D": "Strip"
}
```

**capStyle枚举：** Butt(0), Round(1), Square(2)
**joinStyle枚举：** Round(0), Miter(1), Bevel(2)

### 复合线符号模式（道路）
```json
{
  "type": "CIMLineSymbol",
  "symbolLayers": [
    { "type": "CIMSolidStroke", "enable": true, "width": 8, "color": { "type": "CIMRGBColor", "values": [255, 255, 255, 100] } },
    { "type": "CIMSolidStroke", "enable": true, "width": 5, "color": { "type": "CIMRGBColor", "values": [255, 165, 0, 100] } }
  ]
}
```
底部宽白线+上层窄彩色线，模拟道路边线效果。

## Fill层详细类型

### CIMSolidFill（纯色填充 - 最常用）
```json
{ "type": "CIMSolidFill", "enable": true, "color": { "type": "CIMRGBColor", "values": [200, 230, 200, 50] } }
```

### CIMHatchFill（图案填充）
```json
{
  "type": "CIMHatchFill",
  "enable": true,
  "color": { ... },
  "hatchPattern": { "type": "CIMHatchPattern", ... },
  "rotation": 45,
  "separation": 3
}
```

### CIMGradientFill（渐变填充）
```json
{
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
}
```

### CIMPictureFill（图片填充）
```json
{
  "type": "CIMPictureFill",
  "enable": true,
  "sourceURL": "path/to/pattern.png",
  "color": { ... },
  "rotation": 0,
  "scaleX": 1,
  "scaleY": 1
}
```

## CIMTextSymbol
```json
{
  "type": "CIMTextSymbol",
  "blockAlignment": "Center",
  "height": 10,
  "horizontalAlignment": "Center",
  "verticalAlignment": "Center",
  "fontFamilyName": "Microsoft YaHei",
  "fontStyleName": "Regular",
  "fontType": "Regular",
  "symbol": { "type": "CIMPolygonSymbol", "symbolLayers": [ ... ] },
  "glyphPlacement": { ... },
  "haloSymbol": { ... }
}
```

> ⛔ `CIMTextSymbol` **没有** `color` 属性，也**没有** `fontSize` 属性：文字颜色在 `.symbol`（CIMPolygonSymbol）→ `symbolLayers[0].color`，字号用 `height`（点值）。

**haloSymbol（光晕效果）：**
```json
{
  "type": "CIMTextSymbol",
  "haloSymbol": {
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
}
```

## Callout（引线）
类型：
- CIMSimpleLineCallout - 简单线引线
- CIMBalloonCallout - 气球引线
- CIMBackgroundCallout - 背景框引线
- CIMCompositeCallout - 组合引线

## 符号效果 (Symbol Effects)
通过符号层的 `effects` 属性添加。类型名必须带 `CIM` 前缀，常用：
`CIMGeometricEffectBuffer`、`CIMGeometricEffectDashes`、`CIMGeometricEffectOffset`、`CIMGeometricEffectOffsetTangent`、`CIMGeometricEffectMove`、`CIMGeometricEffectRotate`、`CIMGeometricEffectScale`、`CIMGeometricEffectWave`、`CIMGeometricEffectTaperedPolygon`、`CIMGeometricEffectCut`、`CIMGeometricEffectAddControlPoints`。

```json
{
  "type": "CIMSolidStroke",
  "effects": [{
    "type": "CIMGeometricEffectBuffer",
    "size": 2
  }]
}
```

> ⚠️ 漏写 `CIM` 前缀（如 `"GeometricEffectBuffer"`）会写出无效定义，且 `setDefinition` **不报错**（同踩坑 #22 的"静默失败"模式）。

## 颜色色带类型

| 色带类型 | 说明 |
|---------|------|
| CIMLinearContinuousColorRamp | CIELAB线性过渡 |
| CIMPolarContinuousColorRamp | HSV色轮路径过渡 |
| CIMRandomHSVColorRamp | HSV范围随机 |
| CIMFixedColorRamp | 预定义离散颜色 |
| CIMMultipartColorRamp | 多段组合 |

### FixedColorRampArrangementType
- Default(1): 离散颜色列表，通常用于唯一值渲染
- Bivariate(2): 双变量颜色列表

### PolarDirection枚举
- Auto(0): 最短路径
- Clockwise(1): 顺光谱序
- Counterclockwise(2): 逆光谱序

## 符号比例尺变体
CIMSymbolReference支持按比例尺切换符号：
```json
{
  "type": "CIMSymbolReference",
  "symbol": { ... },
  "alternateSymbols": [],  // 备选符号；CIMUniqueValueClass 继承自 CIMSymbolReference，所以类上也有 alternateSymbols（.lyrx 里在 class 级，不在 symbol 内）
  "scaleDependentSizeVariation": [
    { "scale": 100000, "size": 8 },
    { "scale": 50000, "size": 12 },
    { "scale": 10000, "size": 16 }
  ]
}
```
