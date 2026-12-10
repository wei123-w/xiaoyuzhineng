# CIM地图文档完整参考

## CIMMapDocument (.mapx)

```json
{
  "type": "CIMMapDocument",
  "version": "3.5.0",
  "build": 57366,
  "mapDefinition": { ... },           // CIMMap + CIMMapDefinition
  "layerDefinitions": [ ... ],         // 所有图层定义数组
  "binaryReferences": [ ... ],         // 二进制引用
  "tableDefinitions": [ ... ],         // 独立表定义
  "linkChartDefinitions": [ ... ],     // 链接图定义
  "timelineDefinitions": [ ... ],     // 时间轴定义
  "videoDefinitions": [ ... ],         // 视频定义
  "elevationSurfaceLayerDefinitions": [ ... ]  // 高程表面定义
}
```

## CIMLayerDocument (.lyrx)

```json
{
  "type": "CIMLayerDocument",
  "version": "3.5.0",
  "build": 57366,
  "layers": ["CIMPATH=__1/layername.json"],  // 图层URI数组
  "tables": [],                               // 表URI数组
  "layerDefinitions": [{ ... }],               // 图层定义数组
  "binaryReferences": [],                     // 二进制引用
  "tableDefinitions": [],                     // 表定义
  "RGBColorProfile": "",                      // RGB颜色配置文件
  "CMYKColorProfile": ""                      // CMYK颜色配置文件
}
```

## CIMLayoutDocument (.pagx)

```json
{
  "type": "CIMLayoutDocument",
  "version": "3.5.0",
  "build": 57366,
  "binaryReferences": [ ... ],
  "layerDefinitions": [ ... ],
  "mapDefinitions": [ ... ],
  "tableDefinitions": [ ... ],
  "layoutDefinition": { ... },        // CIMLayout
  "linkChartDefinitions": [ ... ],
  "timelineDefinitions": [ ... ],
  "videoDefinitions": [ ... ],
  "elevationSurfaceLayerDefinitions": [ ... ]
}
```

## CIMMap

地图/场景核心定义。**继承** `CIMDefinition`（含 name/uRI 等）+ `CIMStandaloneTableContainer`；**组合** `mapDefinition`（`CIMMapDefinition`，地图背景色/坐标系/比例尺等），二者不是继承关系。

### CIMMap 属性
| 属性 | 类型 | 说明 |
|------|------|------|
| defaultCamera | CIMViewCamera | 默认相机 |
| illumination | CIMIlluminationProperties | 光照 |
| layers | string[] | 图层URI数组（有序） |
| stereoProperties | CIMMapStereoProperties | 立体属性 |
| defaultViewingMode | MapViewingMode | Map/Scene/Global/Local |
| mapType | MapType | Map(0)/Scene(1)/Basemap(2)/NetworkDiagram(3)/ContainmentMap(4)/LinkChart(5) |
| locators | CIMLocator[] | 定位器 |
| mapContexts | string[] | 地图上下文提示 |
| groundElevationSurfaceLayer | string | 地面高程表面URI |
| customElevationSurfaceLayers | string[] | 自定义高程表面URI |
| animationViewTracks | CIMViewTrack[] | 动画视图轨道 |
| defaultVisualEffect | VisualEffect | 默认视觉效果 |
| defaultColorVisionDeficiencyMode | ColorVisionDeficiencyType | 色盲模式 |
| weatherEffect | WeatherEffect | 天气效果 |
| customProperties | CIMStringMap[] | 自定义属性 |

### CIMMapDefinition 属性
| 属性 | 类型 | 说明 |
|------|------|------|
| backgroundColor | Color | 地图背景色 |
| spatialReference | SpatialReference | 地图坐标系 |
| defaultExtent | Envelope | 默认显示范围 |
| defaultScale | double | 默认比例尺 |
| defaultRotation | double | 默认旋转角度 |
| referenceScale | double | 参考比例尺 |
| scales | CIMScale[] | 命名比例尺列表 |
| snapToScales | boolean | 缩放是否吸附到命名比例尺 |
| scaleFormat | CIMScaleFormat | 比例尺格式 |
| bookmarks | CIMBookmark[] | 书签列表 |
| clipToFullExtent | boolean | 裁切到完整范围 |
| enableWraparound | boolean | 启用环绕显示 |
| includeMaximumInScaleRanges | boolean | 包含最大比例尺 |
| simulateOverprint | boolean | 模拟叠印 |
| colorModel | ColorModel | Additive(0)/Subtractive(1) |
| attribution | string | 归属文本 |
| description | string | 地图描述 |
| generalPlacementProperties | CIMGeneralPlacementProperties | 通用标注放置属性 |
| snappingProperties | CIMSnappingProperties | 捕捉属性 |
| clippingMode | ClippingMode | None(0)/MapExtent(1)/CustomShape(2)/MapSeries(3) |
| layersExcludedFromClipping | string[] | 裁切排除图层 |
| datumTransforms | CIMDatumTransform[] | 坐标变换 |
| groundToGridCorrection | CIMGroundToGridCorrection | 地面到网格校正 |
| useMasking | boolean | 是否使用遮罩 |
| RGBColorProfile | string | RGB颜色配置 |
| CMYKColorProfile | string | CMYK颜色配置 |
| enableNavigationBelowGround | boolean | 地下导航 |
| enable2DRenderingAboveSurface | boolean | 地表以上2D渲染 |
| customFullExtent | Polygon | 自定义完整范围 |
| surfaceColor | Color | 地表颜色 |
| timeDisplay | CIMMapTimeDisplay | 时间显示属性 |
| editingElevation | CIMEditingElevation | 编辑高程 |

### CIMScale
```json
{ "type": "CIMScale", "scale": 1000000 }
```

### MapViewingMode枚举
- Map(0): 2D地图
- Scene(1): 3D场景
- Global(2): 全球场景
- Local(3): 局部场景

## CIMBinaryReference

```json
{
  "type": "CIMBinaryReference",
  "uRI": "CIMPATH=binary/__1/image.png",
  "data": "base64编码数据",
  "object": { ... }  // CIM对象（data的替代方案）
}
```

## CIMViewCamera

```json
{
  "type": "CIMViewCamera",
  "x": 116.4,
  "y": 39.9,
  "z": 0,
  "scale": 1000000,
  "rotation": 0,
  "pitch": 90
}
```

## CIMBookmark

```json
{
  "type": "CIMBookmark",
  "name": "书签名称",
  "groupName": "",
  "camera": { ... },
  "location": { "type": "Envelope", ... },
  "timeExtent": { ... },
  "description": ""
}
```

## CIMMapView

项目中的地图视图配置。

```json
{
  "type": "CIMMapView",
  "viewingMode": "Map",
  "camera": { ... },
  "verticalExaggerationScaleFactor": 1,
  "timeDisplay": { ... },
  "layerRanges": [],
  "rangeSliderSettings": { ... },
  "timeSliderSettings": { ... },
  "floorFilterSettings": { ... },
  "sceneDrawingMode": "Raster",
  "fieldOfView": 55,
  "pauseDrawing": false,
  "visualEffect": { ... },
  "cameraEffect": { ... },
  "postprocessingEffects": [],
  "colorVisionDeficiencyMode": "None"
}
```

## CIMGISProject (.aprx)

```json
{
  "type": "CIMGISProject",
  "views": [{ "type": "CIMMapView", ... }],
  "moduleSettings": [...],
  "projectItems": [...],
  "databaseConnections": [...],
  "serverConnections": [...],
  "folderConnections": [...],
  "viewLayoutXML": "",
  "defaultGeoDatabase": "路径",
  "defaultToolbox": "路径",
  "defaultSpatialReference": "WKT字符串",
  "defaultFolder": "路径",
  "projectMetadata": "路径",
  "readOnly": false,
  "sourceURI": ""
}
```

## CIMProjectItem

```json
{
  "type": "CIMProjectItem",
  "ID": "唯一ID",
  "name": "项目名称",
  "alias": "显示别名",
  "catalogPath": "目录路径",
  "pathHint": "绝对路径",
  "itemType": "类型",
  "propertiesXML": "XML属性",
  "sourceURI": "",
  "sourceModifiedTime": { ... },
  "pathSaveRelative": true
}
```
