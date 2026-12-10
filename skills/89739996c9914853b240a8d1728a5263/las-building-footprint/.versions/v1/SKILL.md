---
agent_created: true
disable: false
name: "las-building-footprint"
description: "从点云（LAS 文件）提取建筑物矢量面（Footprint），包含 LAS 数据集创建、建筑物分类、栅格化、空洞填充及规则化等完整流程。触发词：点云建筑物提取、LAS建筑面、点云分类建筑、从LiDAR生成建筑轮廓、building footprint from lidar。当用户需要将激光点云数据转换为建筑物多边形矢量时使用此技能。工具调用中，用户如无特殊说明，使用工具的默认设置。"
security-level: 0
---

# 点云生成建筑物面

从 LiDAR 点云（LAS 文件）自动提取并生成规则化的建筑物矢量面。

## 输入要求

| 参数 | 类型 | 说明 |
|------|------|------|
| LAS 文件 | .las 或 .laz | 一个或多个激光点云文件 |
| 输出路径 | 字符串 | 输出目录 |
| 建筑物输出名 | 字符串 | 最终建筑物面要素类名称 |

## 执行前确认机制（强制）

> 本技能以下每个独立步骤（步骤 1 / 1b / 2 / 2b / 3 / 4 / 5 / 6 / 7 / 8 / 9）在执行前，**必须**先调用 `ask` 工具向用户展示该步骤的说明，并在获得用户确认后才能继续执行。

**ask 调用规范：**
1. 在开始执行某个独立步骤前，调用 `ask` 工具，`question` 中须包含：
   - 当前步骤编号（如“正在执行步骤 1 / 1b / 2 …”）；若存在跨技能/上级流程上下文，按用户示例表述为“第 X 步中的第 Y 步”（例如由本技能步骤 9 触发 lod2-slpk-builder 时，可表述为“正在执行第 9 步（生成白膜）中的第 1 步”）；
   - 该步骤要执行的操作内容（做什么、使用哪个工具）；
   - 请求用户确认是否继续。
2. `ask` 的 `type` 使用 `confirm`（确认/继续）；若需用户提供输入（如输出路径、分类码），可结合 `text` 输入。
3. 仅当用户确认继续后，才执行该步骤对应的 GP 工具调用；若用户取消/否定，则暂停流程并询问用户下一步意向。

> 若某步骤本身即为用户确认/交互步骤（如步骤 8 的结果检查、步骤 9 的白膜生成确认），其“执行前确认”可与该步骤自身的用户交互合并进行，避免重复询问。

## 完整工作流程

### 步骤 1：创建 LAS 数据集

> **🔔 执行前确认（强制）**：调用 `ask` 工具告知用户：“正在执行步骤 1/9——创建 LAS 数据集：将输入的 LAS/LiDAR 点云文件合并为 LAS 数据集（management.CreateLasDataset），为后续分类与栅格化做准备。是否确认继续？” 用户确认后方可执行本步骤。

使用 `management.CreateLasDataset` 将多个 LAS 文件合并为数据集：

```
工具名：management.CreateLasDataset
参数顺序：
  1. in_las_files        - LAS 文件路径（分号分隔，反斜杠）
  2. out_las_dataset     - 输出 LAS 数据集路径 (.lasd)
  3. spatial_reference   - 空间参考（可选，默认继承）
```

**示例调用：**
```json
{
  "toolName": "management.CreateLasDataset",
  "parameters": [
    "E:\\Data\\file1.las;E:\\Data\\file2.las",
    "E:\\Data\\output.lasd",
    ""
  ]
}
```

### 步骤 1b：点云生成 DSM

> **🔔 执行前确认（强制）**：调用 `ask` 工具告知用户：“正在执行步骤 1b/9——点云生成 DSM：使用 conversion.LasDatasetToRaster 将步骤 1 生成的 LAS 数据集转为 DSM 高程栅格（0.2m 分辨率），用于后续建筑面提取与白膜生成。是否确认继续？” 用户确认后方可执行本步骤。

使用 `conversion.LasDatasetToRaster` 将 LAS 数据集转为 DSM 栅格（高程值域）：

```
工具名：conversion.LasDatasetToRaster
参数顺序：
  1. in_las_dataset       - 步骤1生成的 LAS 数据集路径 (.lasd)
  2. out_raster           - 输出栅格路径（.tif 格式）
  3. value_field          - 值字段，使用高程：ELEVATION
  4. interpolation_type   - 插值类型（默认，可传空）
  5. data_type            - 数据类型（默认，可传空）
  6. sampling_type        - 采样类型，使用像元大小：CELLSIZE
  7. sampling_value       - **采样值设置为 0.2**
```

**示例调用：**
```json
{
  "toolName": "conversion.LasDatasetToRaster",
  "parameters": [
    "E:\\Data\\output.lasd",
    "E:\\Data\\dsm.tif",
    "ELEVATION",
    "",
    "",
    "CELLSIZE",
    "0.2"
  ]
}
```

**参数说明**：
- **value_field**：固定为 `ELEVATION`（高程），用于生成 DSM
- **sampling_value**：设置为 `0.2`（0.2m 分辨率，比建筑足迹栅格更精细）
- 其余参数使用默认值

### 步骤 2：分类 LAS 建筑物

> **🔔 执行前确认（强制）**：调用 `ask` 工具告知用户：“正在执行步骤 2/9——检查 LAS 分类状态：使用 management.LasDatasetStatistics 检查点云中是否已包含建筑物分类码（6_Building）。若未分类，本步骤还将执行步骤 2b（使用 3d.ClassifyLasBuilding 进行建筑物分类），执行 2b 前也会再次调用 ask 向您确认。是否确认继续？” 用户确认后方可执行本步骤。

先使用 `management.LasDatasetStatistics` 生成统计信息，检查 `lasStats_stats.csv` 中是否已包含 `6_Building` 分类码。如果已分类，跳过此步骤。

如需分类，使用深度学习模型：
```
工具名：3d.ClassifyLasBuilding
参数顺序：
  1. in_las_dataset       - LAS 数据集路径
  2. dlpk_model           - 深度学习模型文件 (.dlpk)
  3. class_codes          - 分类代码
```
> 注：需确认 `3d.ClassifyLasBuilding` 工具是否可用。若不存在，需用户在 Pro 中手动执行分类或提供替代方案。

### 步骤 3：创建 LAS 数据集图层

> **🔔 执行前确认（强制）**：调用 `ask` 工具告知用户：“正在执行步骤 3/9——创建 LAS 数据集图层：使用 management.MakeLasDatasetLayer 创建仅含建筑物点的图层（按分类码过滤），为后续栅格化做准备。是否确认继续？” 用户确认后方可执行本步骤。

使用 `management.MakeLasDatasetLayer` 创建仅含建筑点的图层，代表建筑物的分类值可通过LasDatasetStatistics 或检查现有的 lasStats_stats.csv获取。

```
工具名：management.MakeLasDatasetLayer
参数顺序：
  1. in_las_dataset       - LAS 数据集路径
  2. out_layer            - 图层名称
  3. class_codes          - 代表建筑物的分类值。可反馈给用户自己输入，也可通过LasDatasetStatistics 或检查现有的 lasStats_stats.csv获取。
  4. return_values        - 回波值过滤（可选，空则不过滤）
```

**示例调用：**
```json
{
  "toolName": "management.MakeLasDatasetLayer",
  "parameters": [
    "E:\\Data\\output.lasd",
    "Buildings_Layer",
    "6",
    ""
  ]
}
```

### 步骤 4：LAS 点统计转栅格

> **🔔 执行前确认（强制）**：调用 `ask` 工具告知用户：“正在执行步骤 4/9——LAS 点统计转栅格：使用 management.LasPointStatsAsRaster 将仅含建筑点的图层统计为栅格（0.5m 像元），生成建筑足迹栅格。是否确认继续？” 用户确认后方可执行本步骤。

步骤3中生成的仅含建筑物的点云图层，使用 `management.LasPointStatsAsRaster` 将建筑点统计为栅格：

```
工具名：management.LasPointStatsAsRaster
参数顺序：
  1. in_las_dataset       - 步骤3生成的仅包含建筑物的LAS 数据集或图层
  2. out_raster           - 输出栅格路径，栅格格式为tif
  3. method               - 统计方法，默认使用最常见类代码
  4. sampling_type        - 采样类型，默认使用像元大小
  5. sampling_value       - **采样值默认设置为0.5**

```

**关键参数说明**：
- **sampling_value**：建议范围 **0.5~1**
  - 值偏小 → 空洞较多，建筑内部可能有孔
  - 值偏大 → 边界扩张，建筑面积可能被夸大

**示例调用：**
```json
{
  "toolName": "management.LasPointStatsAsRaster",
  "parameters": [
    "E:\\Data\\output.lasd",
    "E:\\Data\\building_footprint_raster",
    "PREDOMINANT_CLASS",
    "CELLSIZE",
    "0.5"
  ]
}
```

### 步骤 5：填充栅格空洞

> **🔔 执行前确认（强制）**：调用 `ask` 工具告知用户：“正在执行步骤 5/9——填充栅格空洞：使用 management.GenerateRasterFromRasterFunction 结合 ElevationVoidFillFunction 栅格函数模板（fill_void.rft.xml）填充 DSM 栅格中的空洞，生成 dsm_filled.tif，供后续白膜（LOD2）生成使用。是否确认继续？” 用户确认后方可执行本步骤。

使用 `management.GenerateRasterFromRasterFunction` GP 工具，结合栅格函数模板（`ElevationVoidFillFunction` 高程空洞填充）填充 DSM 栅格中的空洞：

```
工具名：management.GenerateRasterFromRasterFunction
参数顺序：
  1. raster_function              - 栅格函数模板完整路径（.rft.xml 格式）
  2. out_raster_dataset           - 输出栅格路径（.tif 格式）
  3. raster_function_arguments    - 栅格函数参数（值表），将模板的 Raster 参数设置为步骤1b生成的 DSM 栅格路径
  4. raster_properties            - 栅格属性（可选，空则默认）
  5. format                       - 输出栅格格式：TIFF
  6. process_as_multidimensional  - 是否按多维处理：NO
```

**栅格函数模板路径（关键，必须动态拼接）：**

模板文件位于本技能 `las-building-footprint` 的 `resources` 子目录下，文件名为 `fill_void.rft.xml`，相对路径为：

```
las-building-footprint\resources\fill_void.rft.xml
```

> ⚠️ **禁止硬编码模板路径**。执行时必须根据当前用户环境中本技能的实际安装路径动态拼接完整路径：
> 1. 获取当前技能 `las-building-footprint` 的安装根目录（即包含 `SKILL.md` 与 `resources` 文件夹的目录）；
> 2. 在其后拼接 `\resources\fill_void.rft.xml` 得到模板完整路径。
>
> 拼接结果示例：
> ```
> D:\Program Files\GeoSceneProAIService\skills\las-building-footprint\resources\fill_void.rft.xml
> ```

**模板说明：**
- 函数类型：`ElevationVoidFillFunction`（高程空洞填充）
- `ShortRangeIDWRadius`：-1（自动）
- `MaxVoidWidth`：20（最大空洞宽度为 20 米）
- `Raster`：输入 DSM 栅格（模板中为空，执行时通过 `raster_function_arguments` 传入）

**示例调用：**
```json
{
  "toolName": "management.GenerateRasterFromRasterFunction",
  "parameters": [
    "<技能安装目录>\\las-building-footprint\\resources\\fill_void.rft.xml",
    "E:\\Data\\dsm_filled.tif",
    "Raster E:\\Data\\dsm.tif",
    "",
    "TIFF",
    "NO"
  ]
}
```

**参数说明：**
| 参数 | 说明 |
|------|------|
| `raster_function` | 栅格函数模板完整路径（由当前技能安装目录动态拼接 `\resources\fill_void.rft.xml` 得到） |
| `out_raster_dataset` | 输出栅格路径（.tif 格式） |
| `raster_function_arguments` | 值表（Table）：将模板中的 `Raster` 参数设为步骤1b输出的 DSM 栅格路径，格式为 `Raster <DSM路径>`；模板内置参数（`ShortRangeIDWRadius`、`MaxVoidWidth`）已固化，无需重复设置 |
| `format` | 输出格式：`TIFF` |
| `process_as_multidimensional` | 按二维处理：`NO` |

> **注意**：
> - `raster_function_arguments` 为值表（Table）类型，参数格式为 `参数名 值`（如 `Raster E:\Data\dsm.tif`）。
> - 执行 `ElevationVoidFillFunction` 需要 Image Analyst 扩展许可可用。
> - 由于模板中的 `Raster` 参数为数据集变量（`IsDataset=true`）且初始为空，必须通过 `raster_function_arguments` 传入步骤1b生成的 DSM 栅格。

### 步骤 6：栅格转面

> **🔔 执行前确认（强制）**：调用 `ask` 工具告知用户：“正在执行步骤 6/9——栅格转面：使用 conversion.RasterToPolygon 将建筑足迹栅格转为原始建筑物矢量面（不简化，保持边界精度）。是否确认继续？” 用户确认后方可执行本步骤。

使用 `conversion.RasterToPolygon` 将栅格转为矢量面：

```
工具名：conversion.RasterToPolygon
参数顺序：
  1. in_raster            - 栅格路径
  2. out_polygon_features - 输出面要素类路径
  3. simplify             - 是否简化线/面（**不勾选 "简化面"**，保持原始边界精度）
  4. raster_field         - 用于转换的栅格字段
```

**示例调用：**
```json
{
  "toolName": "conversion.RasterToPolygon",
  "parameters": [
    "E:\\Data\\building_footprint_raster",
    "E:\\Data\\raw_building_footprints.shp",
    "NO_SIMPLIFY",
    ""
  ]
}
```

> ⚠️ 注意：必须确保 `simplify` 参数设为 **不简化（NO_SIMPLIFY）**

### 步骤 7：规则化建筑物覆盖区

> **🔔 执行前确认（强制）**：调用 `ask` 工具告知用户：“正在执行步骤 7/9——规则化建筑物覆盖区：使用 3d.RegularizeBuildingFootprint 对原始建筑面进行规则化处理，得到规整的建筑物顶面。是否确认继续？” 用户确认后方可执行本步骤。

使用 `3d.RegularizeBuildingFootprint` 对原始建筑面进行规则化处理：

```
工具名：3d.RegularizeBuildingFootprint
参数顺序：
  1. in_features           - 输入原始建筑面
  2. out_feature_class     - 输出规则化建筑面
  3. method                - 规则化方法（中文值：直角 / 直角和对角 / 任意角 / 圆形）
  4. tolerance             - 容差阈值（如 "1 Meters"）
  5. densification         - 密集化（可选，空则默认）
  6. precision             - 精度（默认 0.25）
  7. diagonal_penalty      - 对角惩罚（默认 1.5）
  8. min_radius            - 最小半径（默认 0.1）
  9. max_radius            - 最大半径（默认 1000000）
```

**重要**：method 参数必须使用中文值（"直角"、"直角和对角"、"任意角"、"圆形"），英文值会报错。

## GP 工具调用清单

> 所有 GP 工具均由 **GeoScene Pro 智能助理**在当前 GeoScene Pro 宿主环境中直接调用，不再依赖 MCP 工具（executegp / add_data / is_busy 等）。下文各步骤中的 JSON 示例仅用于说明 GP 工具名、参数顺序与取值。

| 步骤 | 操作 | GP 工具（智能助理直接调用） | 状态 |
|------|------|----------|------|
| 1 | 创建 LAS 数据集 | `management.CreateLasDataset` | ✅ 已验证 |
| 1b | 点云生成 DSM | `conversion.LasDatasetToRaster`（ELEVATION，0.2m） | ✅ 已验证 |
| 2 | 检查 LAS 分类状态 | `management.LasDatasetStatistics` → 读取 `lasStats_stats.csv` | ✅ 已验证 |
| 2b | 分类 LAS 建筑物（如需） | `3d.ClassifyLasBuilding` | ⚠️ 待确认工具可用性 |
| 3 | 创建 LAS 图层（按类码过滤） | `management.MakeLasDatasetLayer` | ✅ 已验证 |
| 4 | LAS 点统计转栅格 | `management.LasPointStatsAsRaster` | ✅ 已验证 |
| 5 | 填充栅格空洞 | `management.GenerateRasterFromRasterFunction`（rft 模板路径按技能目录动态拼接） | ✅ 已验证 |
| 6 | 栅格转面 | `conversion.RasterToPolygon` | ✅ 已验证 |
| 7 | 规则化建筑面 | `3d.RegularizeBuildingFootprint`（method 用中文值） | ✅ 已验证 |
| - | 添加数据到地图 | GeoScene Pro 智能助理（添加数据到地图） | ✅ 已验证 |
| - | 检查 Pro 状态 | GeoScene Pro 智能助理（检查 Pro 状态） | ✅ 已验证 |

## 路径格式要求

- **Windows 路径必须使用反斜杠** `\` 或双反斜杠 `\\`
- 示例：`E:\\DigitalTwinWorkshop2022\\GrenadaMaterials\\dsmtest`
- 错误示例：`E:/DigitalTwinWorkshop2022/...`（会导致数据类型不支持）

## 关键注意事项

### sampling_value 的选择
这是影响最终建筑面质量的关键参数，建议先以 0.7~0.8 试运行，根据结果微调。

### 工具执行超时
步骤 2（分类）和步骤 4（点统计转栅格）可能耗时较长，GP 工具执行会阻塞等待。
请在 GeoScene Pro 界面中监控进度。

### 工具名确认方式
对于标记为 ⚠️ 的占位工具，可通过以下方式确认真实工具名和参数：
1. 通过 GeoScene Pro 智能助理搜索/查询 GP 工具目录，确认工具名称与参数
2. 在 GeoScene Pro 中打开对应工具查看参数界面
3. 查阅 GeoScene Pro 官方文档

## 结果检查与后续流程

### 步骤 8：检查生成的建筑物顶面

> **🔔 执行前确认（强制）**：调用 `ask` 工具告知用户：“正在执行步骤 8/9——检查生成的建筑物顶面：将步骤 7 生成的规则化建筑面添加到地图中展示，并请您检查生成效果（建筑轮廓完整性、边界贴合度、是否误识别）。是否确认继续？” 用户确认后方可执行本步骤。

完成规则化建筑面（步骤 7）后，**必须**将生成的建筑物面添加到地图中展示，并主动向用户确认检查结果：

1. 将最终生成的建筑物顶面（规则化建筑面）添加到当前地图中；
2. 提示用户检查生成效果，重点关注：
   - 建筑轮廓是否完整、是否存在漏检建筑；
   - 建筑边界是否贴合实际、是否明显扩张或收缩；
   - 是否存在非建筑区域被误识别为建筑。

**询问用户是否满意：**

- 若用户**不满意**：根据用户的具体反馈进行修改，常见调整方式包括：
  - 调整步骤 4 的 `sampling_value`（0.5~1 之间增减）后重新生成，并重复后续步骤；
  - 调整步骤 7 的 `tolerance`（容差）等规则化参数后重新规则化；
  - 必要时返回步骤 2 检查 LAS 分类是否准确（如分类不全需重新分类）。

  修改后重新输出结果并再次请用户检查，直至用户满意。

- 若用户**满意**：进入步骤 9。

### 步骤 9：确认是否生成建筑物白膜（LOD2）

> **🔔 执行前确认（强制）**：调用 `ask` 工具告知用户：“正在执行步骤 9/9——确认是否生成建筑物白膜（LOD2）：询问您是否根据步骤 7 的建筑物顶面和步骤 5 的 dsm_filled.tif，调用 lod2-slpk-builder 技能生成白膜。若确认生成，后续进入 lod2-slpk-builder 的每个子步骤（第 1 步提取 LOD2 建筑、第 2 步导出 SLPK 等）前，也会逐一调用 ask 向您确认。是否确认继续？” 用户确认后进入本步骤。

在用户确认建筑物顶面满意后，主动询问用户是否继续生成建筑物三维白膜：

> 是否根据当前生成的建筑物顶面，以及中间过程生成的经过填挖（fill）处理后的 DEM（步骤 5 输出的 `dsm_filled.tif`），调用 `lod2-slpk-builder` 技能生成建筑物白膜（LOD2 / SLPK）？

- 若用户**同意**：调用 `skill` 工具加载并执行 `lod2-slpk-builder` 技能，输入数据为：
  - 建筑物顶面：步骤 7 输出的规则化建筑面要素类；
  - DEM：步骤 5 输出的经过填挖（fill）处理后的 DSM 栅格（`dsm_filled.tif`）。
- 若用户**暂不需要**：流程结束，并告知用户后续可随时再次发起白膜生成。
