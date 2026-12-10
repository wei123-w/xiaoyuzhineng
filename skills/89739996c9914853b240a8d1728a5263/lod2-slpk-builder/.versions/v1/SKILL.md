---
agent_created: true
name: "lod2-slpk-builder"
description: "从建筑物面（Shapefile/GDB）和 DSM 数字表面模型生成 LOD2 三维白膜，并导出为 SLPK（Scene Layer Package）格式。触发词：生成三维白膜、LOD2建筑、SLPK、白膜生成、3D建筑模型。当用户需要从DSM和建筑物矢量数据创建三维白膜模型时使用此技能。"
security-level: 0
---

# LOD2 三维白膜生成器

从建筑物面和 DSM 生成 LOD2 级别的三维白膜 SLPK 文件。

## 输入要求

| 参数 | 类型 | 说明 |
|------|------|------|
| 建筑物面 | Shapefile (.shp) 或 File GDB 要素类 | 建筑轮廓矢量数据 |
| DSM | 栅格数据集 | 数字表面模型（高程数据） |
| LOD 级别 | 字符串 | 默认为 `LOD2.0` |
| 输出路径 | 字符串 | SLPK 输出目录（通常为工程目录或 GDB） |
| 输出名称 | 字符串 | 输出文件名（不含扩展名） |

## 执行前确认机制（强制）

> 本技能以下每个独立步骤（步骤 1 / 1' / 2 / 2' 及附注的特殊转换）在执行前，**必须**先调用 `ask` 工具向用户展示该步骤的说明，并在获得用户确认后才能继续执行。

**ask 调用规范：**
1. 在开始执行某个独立步骤前，调用 `ask` 工具，`question` 中须包含：
   - 当前步骤编号（如“正在执行步骤 1 / 1' / 2 …”）；若本技能是由 las-building-footprint 的步骤 9（确认是否生成白膜）触发调用，按用户示例表述为“第 X 步中的第 Y 步”，如“正在执行第 9 步（生成白膜）中的第 1 步——提取 LOD2 建筑”；
   - 该步骤要执行的操作内容（做什么、使用哪个工具）；
   - 请求用户确认是否继续。
2. `ask` 的 `type` 使用 `confirm`（确认/继续）；若需用户提供输入（如输出路径、坐标系），可结合 `text` 输入。
3. 仅当用户确认继续后，才执行该步骤对应的工具调用；若用户取消/否定，则暂停流程并询问用户下一步意向。

> 步骤 1'（加载 LOD2 多面体到场景）与步骤 2'（加载 SLPK 到场景）虽为紧随生成步骤的“必做”加载操作，同样属于独立步骤，执行前也需调用 `ask` 向用户确认。

## 调用方式

本技能通过 **GeoScene Pro 内置工具**直接调用地理处理（GP）工具执行，不依赖外部 MCP 服务。

**⚠️ 参数传递格式（重要）**：使用 `client_tool_execute` 调用工具时，`parameters` 必须是 **JSON 对象（按参数名传值）**，例如：
```json
{
  "tool_name": "3d.ExtractLOD2Buildings",
  "parameters": { "in_height_source": "...", "in_features": "..." }
}
```
**禁止使用数组按位置传参**（会报 `Invalid arguments JSON` 错误）。参数名以 `client_tool_get_detail` 返回的 schema 为准，不要臆造参数名。

常用内置工具：
- 执行 GP 工具：`3d.ExtractLOD2Buildings`、`management.Create3DObjectSceneLayerPackage`
- 添加数据到地图：`layer.add_layer`
- 获取工程/地图上下文：`getContext`、`project.get_info`、`layer.get_info`
- 确认工具/参数：`client_tool_search`、`client_tool_get_detail`（务必先查 schema 再传参）

## 执行前检查

执行任何 GP 工具前，先确认：

1. **输入数据存在且路径正确**：通过 `getContext` / `layer.get_info` 获取图层实际磁盘路径，必要时用 `gdb.ListFeatureClasses` 确认 GDB 内容。
2. **当前活动地图为 3D 场景**：`getContext` 返回的 activeMapName 应对应三维场景；若为 2D 地图，提示用户先切换到三维场景再继续。
3. **确认工具与参数 schema**：每个 GP 工具调用前先用 `client_tool_get_detail` 获取参数定义，按参数名传值。
4. **输出命名避免覆盖**：若目标位置已有同名输出（如工程中已有 `LOD2_Buildings`），应使用新名称（如 `Grenada_LOD2_Buildings`）或在用户确认后覆盖。

## 强制要求：每个工具运行后加载产品到当前三维场景

**每执行完一个生成/转换工具（如 LOD2 提取、SLPK 导出）后，必须立即将生成的输出产品加载到当前三维场景中**，便于用户即时查看验证。使用 `layer.add_layer` 工具：

```
工具名：layer.add_layer
参数：
  1. dataPath     - 必填，生成产品的磁盘绝对路径（GDB 要素类 / .slpk / .lyrx / .shp / 栅格）
  2. displayName  - 可选，TOC 内容窗格中的显示名
```

**示例调用（加载 LOD2 多面体要素类）：**
```json
{
  "tool_name": "layer.add_layer",
  "parameters": { "dataPath": "D:\\test\\三维助手演示工程\\三维助手演示工程.gdb\\Grenada_LOD2_Buildings", "displayName": "Grenada_LOD2_Buildings" }
}
```

**示例调用（加载 SLPK 场景图层包）：**
```json
{
  "tool_name": "layer.add_layer",
  "parameters": { "dataPath": "D:\\test\\三维助手演示工程\\Grenada_LOD2.slpk", "displayName": "Grenada_LOD2_SLPK" }
}
```

> 注意事项：
> - `dataPath` 为生成工具的 `out_feature_class` / `out_slpk` 等实际输出路径，务必使用反斜杠 `\\`。
> - 加载后可使用 `layer.zoom_to` 缩放到产品范围，便于查看。

## 工作流程

> 主流程：**步骤 1（提取 LOD2）→ 步骤 2（导出 SLPK）**。附注中的"要素转 Multipatch"仅在特殊情况下需要。

### 步骤 1：提取 LOD2 建筑

> **🔔 执行前确认（强制）**：调用 `ask` 工具告知用户：“正在执行步骤 1/2——提取 LOD2 建筑：使用 3d.ExtractLOD2Buildings 从 DSM 和建筑物面生成 LOD2 多面体要素类（Multipatch）。是否确认继续？” 用户确认后方可执行本步骤。
> 本步骤执行完成后，执行步骤 1'（将生成的 LOD2 多面体要素类通过 layer.add_layer 加载到当前三维场景）前，也须调用 `ask` 工具告知用户：“正在执行步骤 1'/2——加载 LOD2 多面体到场景：将生成的 LOD2 多面体要素类加载到当前三维场景以便查看。是否确认继续？” 用户确认后执行。

使用 `3d.ExtractLOD2Buildings` 工具从 DSM 和建筑物面生成 3D 要素类（**输出本身即为 Multipatch 多面体要素类**）：

```
工具名：3d.ExtractLOD2Buildings
参数（按名称传值，以 client_tool_get_detail 返回的 schema 为准）：
  1. in_height_source      - 必填，DSM 栅格路径（反斜杠）
  2. in_features           - 必填，建筑物面路径（反斜杠）
  3. out_feature_class     - 输出要素类路径（schema 虽标可选，实际必须提供，否则无输出）
  4. level_of_detail       - 必填，LOD 级别（如 "LOD2.0"）
  5. smoothness_level      - 必填，平滑度级别（0.0~1.0，默认 0.5）
  6. extraction_accuracy   - 必填，提取精度（LOW / MEDIUM / HIGH，默认 MEDIUM）
```

**示例调用（对象格式）：**
```json
{
  "tool_name": "3d.ExtractLOD2Buildings",
  "parameters": {
    "in_height_source": "D:\\test\\三维助手演示工程\\三维助手演示工程.gdb\\Grenada_dsm_surface",
    "in_features": "D:\\test\\三维助手演示工程\\三维助手演示工程.gdb\\Grenada3DBuildings_roofform",
    "out_feature_class": "D:\\test\\三维助手演示工程\\三维助手演示工程.gdb\\Grenada_LOD2_Buildings",
    "level_of_detail": "LOD2.0",
    "smoothness_level": 0.5,
    "extraction_accuracy": "MEDIUM"
  }
}
```

> ⚠️ 本步骤为耗时操作，可能触发 60s host 超时。**超时 ≠ 失败**，任务在后台继续执行，处理方式见「常见问题 → 工具执行超时」。
> ⚠️ `smoothness_level`、`extraction_accuracy` 虽在 schema 中标为必填，但存在默认值，缺省报错时按默认值补传即可。

**✅ 工具运行后必做：** 立即使用 `layer.add_layer` 将生成的 LOD2 多面体要素类加载到当前三维场景：
```json
{
  "tool_name": "layer.add_layer",
  "parameters": { "dataPath": "D:\\test\\三维助手演示工程\\三维助手演示工程.gdb\\Grenada_LOD2_Buildings", "displayName": "Grenada_LOD2_Buildings" }
}
```

### 步骤 2：导出 SLPK

> **🔔 执行前确认（强制）**：调用 `ask` 工具告知用户：“正在执行步骤 2/2——导出 SLPK：使用 management.Create3DObjectSceneLayerPackage 将 LOD2 多面体要素类导出为场景图层包（.slpk）。是否确认继续？” 用户确认后方可执行本步骤。
> 本步骤执行完成后，执行步骤 2'（将生成的 .slpk 场景图层包通过 layer.add_layer 加载到当前三维场景）前，也须调用 `ask` 工具告知用户：“正在执行步骤 2'/2——加载 SLPK 到场景：将生成的 .slpk 场景图层包加载到当前三维场景以便查看。是否确认继续？” 用户确认后执行。

使用 `management.Create3DObjectSceneLayerPackage` 工具将 Multipatch 数据转换为 SLPK：

```
工具名：management.Create3DObjectSceneLayerPackage
参数（按名称传值，以 schema 为准）：
  1. in_dataset               - 必填，输入多面体要素图层/要素类或 3D 对象要素图层
  2. out_slpk                 - 输出场景图层包（.slpk）
  3. out_coor_system          - 必填，输出坐标系（默认与输入数据集坐标系一致；可通过 getContext / 图层信息获取输入坐标系后传值，如 WGS84、3857、CGCS2000 或投影坐标系）
  4. transform_method         - 必填，地理变换（输入与输出基准面不同时使用，可留空 ""）
  5. texture_optimization     - 必填，纹理优化（可按目标平台选择，可留空 ""）
  6. target_cloud_connection  - 可选，目标云连接（.acs，不生成 i3sREST 时传空 ""）
```

**示例调用（对象格式）：**
```json
{
  "tool_name": "management.Create3DObjectSceneLayerPackage",
  "parameters": {
    "in_dataset": "D:\\test\\三维助手演示工程\\三维助手演示工程.gdb\\Grenada_LOD2_Buildings",
    "out_slpk": "D:\\test\\三维助手演示工程\\Grenada_LOD2.slpk",
    "out_coor_system": "3857",
    "transform_method": "",
    "texture_optimization": "",
    "target_cloud_connection": ""
  }
}
```

> 说明：
> - `out_coor_system`、`transform_method`、`texture_optimization` 在工具定义中标记为必填，实际执行时 `transform_method` 与 `texture_optimization` 可传空字符串由工具自动处理。
> - **`out_coor_system` 默认取输入数据集（in_dataset）的坐标系**；仅当用户明确指定其他坐标系时才覆盖默认值。
> - ⚠️ 本步骤可能耗时，超时处理同步骤 1。

**✅ 工具运行后必做：** 立即使用 `layer.add_layer` 将生成的 `.slpk` 场景图层包加载到当前三维场景：
```json
{
  "tool_name": "layer.add_layer",
  "parameters": { "dataPath": "D:\\test\\三维助手演示工程\\Grenada_LOD2.slpk", "displayName": "Grenada_LOD2_SLPK" }
}
```

### 附注：要素转 Multipatch（仅特殊情况下需要）

> **🔔 执行前确认（强制）**：仅在特殊情况下执行本附注步骤，执行前必须调用 `ask` 工具告知用户：“正在执行附注步骤——要素转 Multipatch：使用 3d.FeatureToMultipatch 将输入要素类转为 Multipatch 多面体。是否确认继续？” 用户确认后方可执行。

`3d.ExtractLOD2Buildings` 的输出**本身就是 Multipatch**，正常流程**不需要**此转换。仅当输入源不是 Multipatch（例如直接输入普通 2D 要素类且未经过步骤 1）时才考虑。若确需执行，请先用 `client_tool_search` 确认工具真实名称与参数 schema（参考名 `3d.FeatureToMultipatch` 未经验证），再按名称传值，执行后同样用 `layer.add_layer` 加载输出。

## GeoScene Pro 内置工具清单

| 步骤 | 操作 | 内置工具 | 状态 |
|------|------|----------|------|
| 1 | 提取 LOD2 建筑 | `3d.ExtractLOD2Buildings` | ✅ 可用 |
| 1' | 加载 LOD2 多面体到场景 | `layer.add_layer` | ✅ 可用（必做） |
| 2 | 导出 SLPK | `management.Create3DObjectSceneLayerPackage` | ✅ 可用 |
| 2' | 加载 SLPK 到场景 | `layer.add_layer` | ✅ 可用（必做） |
| - | 前置：获取上下文/图层路径 | `getContext`、`layer.get_info` | ✅ 可用 |
| - | 确认工具/参数 schema | `client_tool_search`、`client_tool_get_detail` | ✅ 可用 |
| - | 导航到产品范围 | `layer.zoom_to` | ✅ 可用 |

> 每个 GP 工具执行成功后，必须紧跟一次 `layer.add_layer` 将产品加载到当前三维场景。

## 路径格式要求

- **Windows 路径必须使用反斜杠** `\` 或双反斜杠 `\\`
- 示例：`D:\test\三维助手演示工程\三维助手演示工程.gdb\Grenada_dsm_surface`
- 错误示例：`D:/test/...`（会导致数据类型不支持）

## 坐标系一致性原则（默认规则）

**所有输出产品（LOD2 多面体要素类、Multipatch、SLPK）的输出坐标系默认与输入数据坐标系保持一致。** 除非用户明确要求指定其他坐标系（如要求输出 WGS84 / 3857 / CGCS2000），否则遵循以下默认：

- `3d.ExtractLOD2Buildings`：输出要素类自动继承输入坐标系（通常无需单独指定）。
- `management.Create3DObjectSceneLayerPackage`：`out_coor_system` 取输入数据集（in_dataset）的坐标系，可通过 `getContext` / 图层信息获取输入坐标系后再传值；常见取值如 `WGS84`、`3857`（WGS_1984_Web_Mercator_Auxiliary_Sphere）、`CGCS2000` 或投影坐标系（含 WKID）。

> 若用户未明确指定输出坐标系，一律优先采用与输入数据一致的坐标系，避免不必要的坐标转换。

## 常见问题

### 工具执行超时
LOD2 提取和 SLPK 导出均为耗时操作，可能触发 60 秒 host 超时。**超时 ≠ 失败**：GP 任务会在后台继续执行。处理流程：
1. 等待 30~60 秒（使用 wait 工具）。
2. 轮询检查输出是否生成：使用 `gdb.ListFeatureClasses`（传入 GDB 路径）或 shell 检查输出文件（如 `Get-ChildItem <gdb路径> -Filter "*<输出名>*"`；GDB 内出现 `.sr.lock` 表示已开始创建，`.gdbtable` 等物理文件落盘且 lock 消失表示完成）。
3. ⚠️ GP 工具运行期间，GeoScene Pro 主线程繁忙，其他 host 工具请求（如 `gdb.ListFeatureClasses`）可能排队超时，属正常现象，等待后重试即可。

### 参数传递格式错误（Invalid arguments JSON）
`client_tool_execute` 的 `parameters` **必须为 JSON 对象（按参数名）**，不能是数组。报 `Invalid arguments JSON` 时检查是否误用数组传参。

### 必需参数缺失
报 `必需参数缺失或为 null：xxx` 时，用 `client_tool_get_detail` 查看工具 schema，补全所有 `required=true` 的参数（含带默认值的参数，如 `smoothness_level`、`extraction_accuracy`）。

### 工具名不存在
使用 `client_tool_search` 按关键词搜索确认工具是否存在，返回结果格式为 `"name":"xxx.ToolName"`。
