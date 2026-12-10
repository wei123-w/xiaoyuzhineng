# CIM V3 架构详解

## 文档体系结构

### 根类型与文件格式

| 文档类型 | 扩展名 | 根JSON类型 | 说明 |
|---------|--------|-----------|------|
| 图层文件 | .lyrx | CIMLayerDocument | 包含图层定义、二进制引用、颜色配置 |
| 地图文件 | .mapx | CIMMapDocument | 包含地图定义+图层定义 |
| 布局文件 | .pagx | CIMLayoutDocument | 包含布局+地图+图元 |
| 书签文件 | .bkmx | CIMBookmarkDocument | 空间书签集合 |
| 项目文件 | .aprx | CIMGISProject | 完整项目文件 |
| 演示文件 | .prsx | CIMPresentationDocument | 演示文稿 |

### CIMVersion 基类
```json
{
  "version": "3.5.0",   // 文档版本
  "build": 57366         // 构建号
}
```

## CIM定义继承体系

### CIMDefinition (根基类)
所有CIM对象的基类，提供标识和溯源信息。

| 属性 | 类型 | 说明 |
|------|------|------|
| name | string | 名称（地图中显示） |
| URI | string | 系统生成的唯一标识符（CIMPATH格式） |
| sourceURI | string | 外部来源URI（portal item等） |
| sourceModifiedTime | TimeInstant | 来源最后修改时间 |
| metadataURI | string | 元数据URI |
| useSourceMetadata | boolean | 是否使用数据源元数据 |
| sourcePortalUrl | string | Portal来源URL |

### CIMLayerDefinition (图层基类)
CIMDefinition的子类，所有图层类型的基础。

**CIMDefinition属性 + 以下属性：**

| 属性 | 类型 | 默认值 | 说明 |
|------|------|-------|------|
| attribution | string | "" | 归属文本 |
| description | string | "" | 描述 |
| layerElevation | CIMLayerElevationSurface | - | 高程表面配置 |
| expanded | boolean | false | 内容面板中是否展开 |
| layer3DProperties | CIM3DLayerProperties | - | 3D属性 |
| layerMasks | string[] | [] | 遮罩图层URI列表 |
| layerType | MapLayerType | "Operational" | 图层类型 |
| maxScale | double | 0 | **拉近极限**：分母**小于**此值（放得更大）时隐藏；数值**较小**；0=不限制 |
| minScale | double | 0 | **拉远极限**：分母**大于**此值（缩得更远）时隐藏；数值**较大**；0=不限制 |
| showLegends | boolean | true | 是否显示图例 |
| transparency | double | 0 | 透明度百分比 |
| visibility | boolean | true | 是否可见 |
| displayCacheType | DisplayCacheType | "Permanent" | 显示缓存类型 |
| layerTemplate | CIMLayerTemplate | - | 图层模板 |
| popupInfo | CIMPopupInfo | - | 弹出信息 |
| showPopups | boolean | true | 是否显示弹出 |
| serviceLayerID | long | -1 | 服务发布ID |
| blendingMode | BlendingMode | "Alpha" | 混合模式(Alpha/None) |
| searchable | boolean | - | 是否可搜索 |
| refreshRate | double | -1 | 刷新间隔 |
| enableLayerEffects | boolean | false | 是否启用图层效果 |
| layerEffects | CIMLayerEffect[] | - | 图层效果列表 |

### DisplayCacheType枚举
- Permanent(0): 永久缓存
- InSession(1): 会话内缓存
- None(2): 无缓存
- MaxAge(3): 最大缓存时间

### CIMFeatureLayerDefinition → CIMFeatureLayer
```json
{
  "type": "CIMFeatureLayer",
  // CIMDefinition + CIMLayerDefinition 属性
  "autoGenerateFeatureTemplates": true,
  "featureTable": { "type": "CIMFeatureTable", ... },
  "selectable": true,
  "selectionColor": { ... },
  "selectionSymbol": { ... },
  "displayFilters": [...],
  "featureSortInfos": [...],
  "renderer": { ... },
  "labelClasses": [...]
}
```

### CIMDataConnection
```json
{
  "type": "CIMStandardDataConnection",
  "workspaceConnectionString": "D:\\Data\\China100.gdb",
  "workspaceFactory": "FileGeodatabase",
  "dataset": "",
  "featureClass": "RESPT_PT"
}
```

### CIMWorkspaceConnection
```json
{
  "type": "CIMWorkspaceConnection",
  "path": "D:\\Data\\China100.gdb",
  "connectionType": "Local"
}
```

## CIMMap 完整属性

CIMMap = **继承** CIMDefinition + CIMStandaloneTableContainer；**组合** `mapDefinition`（CIMMapDefinition）。⚠️ 不是"CIMMap 继承 CIMMap"，也不是继承 CIMMapDefinition。

### CIMMap 部分属性
| 属性 | 说明 |
|------|------|
| defaultCamera | 默认相机位置 |
| illumination | 光照属性 |
| layers | string[] 图层URI数组 |
| defaultViewingMode | Map/Scene/Global/Local |
| mapType | Map(0)/Scene(1)/Basemap(2)等 |
| locators | 定位器数组 |
| customElevationSurfaceLayers | 自定义高程表面 |

### CIMMapDefinition 关键属性
| 属性 | 说明 |
|------|------|
| backgroundColor | 背景色 |
| spatialReference | 坐标系 |
| defaultExtent | 默认范围 |
| defaultScale | 默认比例尺 |
| referenceScale | 参考比例尺 |
| scales | CIMScale[] 命名比例尺列表 |
| generalPlacementProperties | 通用标注放置属性 |
| attribution | 归属文本 |
| clipToFullExtent | 裁切到完整范围 |
| enableWraparound | 环绕显示 |
| simulateOverprint | 模拟叠印 |
| colorModel | Additive(0)/Subtractive(1) 颜色模型 |
| RGBColorProfile | RGB颜色配置文件名 |
| CMYKColorProfile | CMYK颜色配置文件名 |

## CIMGroupLayer

```json
{
  "type": "CIMGroupLayer",
  "name": "图层组",
  "uRI": "CIMPATH=__1/group.json",
  "expanded": true,
  "visibility": true,
  "layerType": "Operational",
  "transparency": 0,
  "showLegends": true,
  "subLayers": ["子图层URI1", "子图层URI2"]
}
```

## CIMGraphicsLayer

```json
{
  "type": "CIMGraphicsLayerDefinition",
  "elementStorageURI": "",
  "referenceScale": 0,
  "selectable": true
}
```

## CIMAnnotationLayerDefinition

```json
{
  "type": "CIMAnnotationLayerDefinition",
  "barrierWeight": "High",
  "drawGeometry": "All",
  "drawUnplacedAnnotation": false,
  "symbolSubstitutionType": "None",
  "massColorSubstitute": { ... }
}
```
