# Part 10 工作流程 — 索引与快速总表

> Part 10 详细流程已分章存放于 `references/part10/`。本文档收录：
> ① 7 步通用执行模板（各图层共用）② 图层参数总表 ③ 类型驱动规则（核心原则）④ 章节导航。
> 进入 Part 10 后先读本文档，按图层类型/任务打开对应分章，勿整册通读（节省 token）。

## Part 10: 工作流程

### 通用执行模板（各图层共用，禁标类跳过 Step 5）

```
Step 0 — 环境检测：Pro智能助理连通探测 + 字体检测 → references/environment-detection.md
  ↓
Step 1 — 图层分析：layer.get_layers / get_info / get_fields
         → 按类型判定（优先 几何+字段，非图层名驱动！）
         → 查下方图层参数表确认：几何类型/渲染方式/分类字段/标注规则
  ↓
Step 2 — 读取符号渲染标准定义（shell，UTF8编码；路径以 skill 根目录为基准，见 prerequisites.md「资源定位」）
  ↓
Step 3 — 从符号库获取符号：style.get_symbol
         参数：symbolName = JSON中 symbolname/label 字段值
               path = 符号库文件的绝对路径（如 resources/符号库/电子地图制图符号库.stylx）
         ⚠️ 注意：参数名使用驼峰命名（symbolName，非 symbol_name）
         ⚠️ 对于 skill 资源目录下的外部 .stylx 文件，必须使用 path 参数指定完整路径
         ⚠️ 仅当符号库已加载到工程中时，才可用 styleName 参数替代 path
         ⚠️ POI 例外：符号库里 POI 条目名是 6 位 TYPE 编号（不是中文 label）→ POI 优先直接用 JSON 内嵌 symbol，见 10.4
  ↓
Step 4 — 设置渲染器：
         ├─ UniqueValue类(公路/铁路/境界线/居民地)：set_renderer→update_symbol逐类(symbol+label+比例尺+alternateSymbols一次性传入)
         └─ SimpleRenderer类(水系线/水系面/绿地/行政区划)：set_renderer→set_scale_range(minScale/maxScale,null→0)
  ↓
Step 5 — 标注配置：允许标注(公路24/水系线2/水系面2/POI 19)→Part 10.5工作流 ⛔禁标类跳过
  ↓
Step 6 — 对照JSON验证：get_renderer/get_symbol/get_labels + shell全量自动化比对
  ↓
Step 7 — 检查清单逐项勾选（C1~C8），任一未通过→回退重做
```

> ⚠️ 通用规则：只匹配数据实际存在的GB值 + showOther=false + 符号来源符号库(禁自构造) + 比例尺shell程序化生成([double]浮点精度)；主符号minScale/maxScale取JSON symbol.minscale/maxscale（禁填备选覆盖范围，踩坑#21） + label用中文 + 备选符号一次性传入 + 修改需确认 + 参数嵌套在parameters对象内
> 💡 **首次制图 vs 批量改色边界**：Part 10 的 `update_symbol逐类` 是**首次从符号库建立符号**（每类需要单独指定符号+比例尺，合理且必要）；Part 12 的"禁止逐类 update_symbol"针对的是**对已有符号批量改色**（只需改颜色，逐类调用低效且易漏备选符号）。两者不冲突。

### 图层参数总表

| 图层 | 要素类型 | 几何 | 渲染方式 | 分类字段 | 符号库名 | 备选符号 | 标注 |
|:---|:---|:---:|:---|:---|:---|:---:|:---|
| 地名地址与兴趣点 | POI | Point | UniqueValue(TYPE) | TYPE(6位) | 191个TYPE字符图标 + symbol_scales.json | 无 | ✅ 19类（按whereClause匹配） |
| lrrl | 铁路 | Line | UniqueValue(GB) | GB(410000~410202) | 8类黑白花杠 | 无 | ⛔禁标 |
| lrdl | 公路 | Line | UniqueValue(GB) | GB(420/430/440) | 19类+0~13档备选 | 0~13档 | ✅24类(名+编) |
| hydl | 水系线 | Line | Simple | 无(GB仅标注过滤) | 浅蓝0.375pt | 无 | ✅2类(weihd) |
| ABOULN | 境界线 | Line | UniqueValue(GB) | GB(61/62/63) | 4类+0~5备选 | 0~5档 | ⛔禁标 |
| resa | 居民地 | Polygon | UniqueValue(GB) | GB(310xxx) | 4类(L17-L18主+L15-L16备) | 1档 | ⛔禁标 |
| VEGA | 绿地 | Polygon | Simple | 无 | 草绿填充 RGB(187,215,141) | 无 | ⛔禁标 |
| hyda | 水系面 | Polygon | Simple | 无(GB仅标注过滤) | 浅蓝填充+描边 | 无 | ✅2类(weihd) |
| APROPL | 行政区划 | Polygon | Simple | 无 | 乳白填充 RGB(245,244,238) | 无 | ⛔禁标 |

> 💡 表中为标准图层名，实际工程图层名可能不同（如"北京_建筑物轮廓"=resa、"北京_绿地"=VEGA、"行政区划"=APROPL）。**判定以几何+字段为准（类型驱动规则），不以图层名为准。**
> ⚠️ **本表仅为摘要，唯一权威源是分章 `part10/10-7-layer-quick-params.md` §10.7.2《图层参数总表》**（含标准 JSON 路径、主符号比例尺、备选档数等完整字段）。两者冲突时**以 10.7.2 为准**并回头修正本表。

### 类型驱动规则（⛔ 核心原则，非图层名驱动）

判定为某要素类型后，必须完整执行该类型的全部子流程：

| 判定类型 | 判定特征（几何+字段） | 完整流程 |
|:---|:---|:---|
| POI/地名地址 | Point + TYPE字段(6位) | 10.4符号(中文label+比例尺)→10.5标注(含无符号类)→10.6同类合并(预定义组) |
| 公路 | Line + GB(420/430/440) + RN/RTEG | 10.7 UniqueValue(19类+0~13档备选)→24标注 |
| 铁路 | Line + GB(410xxx) + RN | 10.7 UniqueValue(8类黑白花杠)→⛔禁标 |
| 水系线 | Line + GB(210000~260000) + NAME | 10.7 Simple(浅蓝0.375pt)→2标注(weihd) |
| 水系面 | Polygon + GB(210000~260000) + NAME | 10.7 Simple(浅蓝填充)→2标注(weihd) |
| 境界线 | Line + CLASID + GB(61/62/63) | 10.7 UniqueValue(4类+0~5档备选)→⛔禁标 |
| 居民地 | Polygon + CLASID + GB(310xxx) | 10.7 UniqueValue(4类+备选)→⛔禁标 |
| 绿地 | Polygon + KIND/NAME | 10.7 Simple(草绿)→⛔禁标 |
| 行政区划 | Polygon + NAME(无分类) | 10.7 Simple(乳白)→⛔禁标 |

> POI 流程分叉：优化版(`MatchLayerSymbologyToAStyle`→`apply_class_style`)优先，失败回退原始版(逐文件读JSON→`update_symbol`逐类)，详见 `references/part10/10-4-poi-symbol-batch.md`
> 各图层特有注意事项（铁路非标准编码、公路alternateSymbols、水系面标注排障等）→ `references/part10/10-7-layer-quick-params.md` §10.7.3

---

## 章节导航 — 分章文件在 `references/part10/` 下
> 命名图例：文中 `10.x / 10.x.y` 为原章节编号；分章文件统一为 `10-x`（如 10.5 → `10-5-poi-label-cim.md`）。

首次制图时按入口判断读取所需章节，勿整册通读（节省 token）：

- `part10/10-1-layer-analysis.md` — ### 10.1 图层分析与符号匹配（实战入口）
- `part10/10-2-generate-mapx.md` — ### 10.2 生成mapx地图文件
- `part10/10-3-python-cim-api-mode.md` — ### 10.3 Python CIM API脚本模式
- `part10/10-4-poi-symbol-batch.md` — ### 10.4 地名地址与兴趣点（POI/城镇/地名）图层电子地图符号批量更新（优化版 + 原始版）
- `part10/10-5-poi-label-cim.md` — ### 10.5 POI/地名标注CIM配置工作流（使用 Pro 智能助理内置工具）
- `part10/10-6-poi-merge.md` — ### 10.6 POI 图层同类符号合并（使用 `layer.merge_classes` 内置工具）
- `part10/10-7-layer-quick-params.md` — ### 10.7 各图层类型电子地图制图参数速查表

