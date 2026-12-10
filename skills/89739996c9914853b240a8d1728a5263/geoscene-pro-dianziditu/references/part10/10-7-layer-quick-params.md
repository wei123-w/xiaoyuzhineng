# 10.7 各图层类型电子地图制图参数速查表

> 本文为 part10 分章文件（内容原样保留，含子节）。

### 10.7 各图层类型电子地图制图参数速查表

> **【结构说明】** 原版 10.7~10.14 八段同构实战流程（公路/铁路/水系线/境界线/居民地/绿地/水系面/行政区划）已合并为本节：
> - **一张通用执行模板**（下方 10.7.1）+ **一张图层参数总表**（10.7.2）+ **各图层特有注意事项**（10.7.3）。
> - 各图层**通用工具清单**（layer.get_layers / layer.get_fields / layer.get_renderer / layer.set_renderer / style.get_symbol / layer.update_symbol / layer.set_scale_range / layer.set_label_class / layer.get_labels / layer.get_symbol_layers / shell / ask）不再逐段重复。
> - 每图层"对照原始 JSON 验证 + 检查清单"的通用项（**C1~C8**，见 10.7.4）已统一为通用检查清单，各图层差异项在 10.7.3 单独列出。

### 10.7.1 通用执行模板（八图层共用）

对任意图层执行电子地图标准制图，按以下 7 步执行（禁标类图层跳过 Step 5）：

```
Step 0 — 环境检测（强制）：Pro 智能助理连通（layer.get_layers 探测）+ 字体检测（`Public_V3.1.ttf` / `左斜体.ttf`；⛔ `Public_V2.0.ttf` 默认不装）
  ↓
Step 1 — 图层分析与符号匹配：layer.get_layers / layer.get_info / layer.get_fields
         → 按 Part 10.1 匹配决策树 → 查 10.7.2 参数表确认：几何类型 / 渲染方式 / 分类字段 / 标注规则
  ↓
Step 2 — 读取符号渲染标准定义：shell 读取 10.7.2 表中的标准 JSON 路径（⚠️ UTF8 编码；路径以 skill 根目录为基准固定拼接，读取前 `Test-Path` 校验，见 `references/prerequisites.md` §资源定位）
  ↓
Step 3 — 从符号库获取符号：style.get_symbol
         参数：symbolName = JSON 中 symbolname/label 字段值
               path = 符号库文件的绝对路径（如 resources/符号库/电子地图制图符号库.stylx）
         ⚠️ 注意：参数名使用驼峰命名（symbolName，非 symbol_name）
         ⚠️ 对于 skill 资源目录下的外部 .stylx 文件，必须使用 path 参数指定完整路径
         ⚠️ 仅当符号库已加载到工程中时，才可用 styleName 参数替代 path
         → 主符号 + 全部备选符号（如有）
  ↓
Step 4 — 设置渲染器：
         ├── UniqueValue 类（公路/铁路/境界线/居民地）：layer.set_renderer { renderer:"UniqueValue", options:{ field:"GB", showOther:false } }
         │        → layer.update_symbol 逐类更新：symbol + label + minScale/maxScale + alternateSymbols（一次性传完整，禁止分批）
         │        → 无匹配类：layer.update_symbol { remove:true }（需用户确认）
         └── SimpleRenderer 类（水系线/水系面/绿地/行政区划）：layer.set_renderer { renderer:"Simple", options:{ symbol:{...} } }
                  → layer.set_scale_range 设置可见范围（minScale/maxScale 直接对应 JSON，null→0，禁止调换）
  ↓
Step 5 — 标注配置：仅允许标注的图层（公路 24 类 / 水系线 2 类 / 水系面 2 类）→ 按 Part 10.5 工作流
         ⛔ 禁标图层（铁路/境界线/居民地/绿地/行政区划）→ 跳过，不调用 set_label_class
  ↓
Step 6 — 对照原始 JSON 验证：
         ├── layer.get_renderer（Type/Summary/Fields/类数）
         ├── layer.get_symbol / layer.get_symbol_layers（符号类型/颜色/图层顺序）
         ├── layer.get_labels（标注类数量与属性，禁标类应无有效标注）
         └── shell 全量自动化比对（Label/HasAlternate/MinScale/MaxScale/备选符号数与 JSON 标准定义）
  ↓
Step 7 — 检查清单（10.7.4 通用项 + 10.7.3 图层特有项）逐项勾选；任一未通过 → 回退对应 Step 重做
```

> ⚠️ **通用关键规则（八图层适用）：**
> 1. **只匹配数据中实际存在的 GB 值**：只对 `layer.get_renderer` 返回的 UniqueClasses 中存在的分类进行符号化，**禁止**添加数据中不存在的分类
> 2. **必须设置 showOther=false**：关闭"其他"类别
> 3. **符号来源于符号库**：所有符号 CIM 定义必须通过 `style.get_symbol` 从电子地图制图符号库获取，不得自行构造
> 4. **备选符号必须完整一次性传入**：`layer.update_symbol` 每次调用必须同时传完整 `symbol` + `alternateSymbols`，禁止分批设置（防止缺少备选符号）
> 5. **比例尺必须程序化生成**（规则8）：从 JSON 读取，禁止手动转录；用 `[double]` 保留浮点精度
> 6. **label 用中文**：从 JSON 的 label 字段读取
> 7. **修改需确认**：update_symbol / set_renderer / remove 等修改操作执行前必须经用户确认
> 8. **参数嵌套规范**：所有业务参数嵌套在工具的 `parameters` 对象内（踩坑 #8）

### 10.7.2 图层参数总表

| 图层代码 | 要素类型 | 几何 | 渲染方式 | 分类字段 | 标准 JSON 路径 | 符号库符号名 | 主符号比例尺范围 | 备选符号 | 标注规则 |
|:---|:---|:---:|:---|:---|:---|:---|:---|:---:|:---|
| lrrl | 铁路 | Line | UniqueValue(GB) | GB (410000~410202) | 铁路_线/符号渲染/symbols.json | 单线标准轨 等 8 类（与 label 同名） | 1155583.42 ~ 1127（**扁平 `minScale/maxScale`**） | 无 | ⛔ 禁止 |
| lrdl | 公路 | Line | UniqueValue(GB) | GB (420xxx/430xxx/440xxx) | 公路_线/符号渲染/gb_alternatesymbols.json | 国道L18/省道L18/...（`symbol.symbolname`，标准 **19 类**） | L18 最精细（`symbol.minscale/maxscale`，如国道 2257~1127） | 各类别 0~13 档（L5~L17） | ✅ 24 类（名称+编号） |
| hydl | 水系线 | Line | SimpleRenderer | 无（GB 仅标注过滤 210000~260000） | 水系_线/符号渲染/symbols.json | 水系-水系线L2-L18（`symbolname`） | 147914677.6 ~ 1127 | 无 | ✅ 2 类（weihd） |
| ABOULN | 境界线 | Line | UniqueValue(GB) | GB (610200/620201/620202/630201) | 境界线/符号渲染/jj_alternatesymbols.json | 已定国界、中朝国界、跳绘线L9-L10 等 | **逐类不同**：620201/620202 = 1155583.42~288895.85；630201 = 9244667.36~288895.85；610200 = null→0~1127 | 630201 为 1 档、620201/620202 各 **5 档**、610200 无 | ⛔ 禁止 |
| resa | 居民地 | Polygon | UniqueValue(GB) | GB (310200/310300/310500/310501) | 居民地_面/符号渲染/jmd_alternatesymbols.json | 建筑物楼块L17-L18（主）/ 建筑物楼块L15-L16（备） | 4514 ~ 1127 | 1 档（L15-L16） | ⛔ 禁止 |
| VEGA | 绿地 | Polygon | SimpleRenderer | 无 | 绿地_面/符号渲染/symbols.json | 绿地L11-L18 | 288895.85 ~ 1127 | 无 | ⛔ 禁止 |
| hyda | 水系面 | Polygon | SimpleRenderer | 无（GB 仅标注过滤 210000~260000） | 水系_面/符号渲染/symbols.json | 水系-水系面L1-L18 | null→0 ~ 1127 | 无 | ✅ 2 类（weihd） |
| APROPL | 行政区划 | Polygon | SimpleRenderer | 无 | 行政区划_面/符号渲染/symbols.json | 全球陆地面L1-L18 | null→0 ~ 1127 | 无 | ⛔ 禁止 |

> 📌 **符号名取值规则（按图层分别取，别一律读 `label`）**：
> - 公路 / 境界线 / 居民地 → `symbol.symbolname`（主）+ `alternatesymbol[].symbolname`（备选）
> - **铁路** → `label`（该 JSON 没有 `symbolname` 字段，8 类的 `label` 与符号库名同名）
> - **水系线 / 水系面 / 绿地 / 行政区划** → **`symbolname`**（这几个 JSON 只有 `symbolname`，**没有 `label` 字段**）
> - **POI（实测，最容易踩）** → 符号库里 POI 条目的名称是 **6 位 TYPE 编号**（191 个全部在库），**不是中文 `label`**（148/191 个中文名在库中查无，如 `中餐厅` 在库里叫 `中餐馆`）。所以 POI **不要**拿 `label` 去 `style.get_symbol`：优先直接用 JSON 内嵌的 `symbol`（见 10-4.2），确需走符号库时按 **TYPE 编号**取名。
>
> ⚠️ 另注意比例尺字段名不统一：公路/境界线/居民地用 `symbol.minscale/maxscale`，铁路/水系/绿地/行政区划用**扁平的 `minScale/maxScale`**；值为 `null` → 按 `0` 处理。

### 10.7.3 各图层特有注意事项

**铁路（lrrl）— 对应 6.1 表铁路行：**
1. 符号为电子地图标准"黑白花杠"：底层白色虚线 1.2pt（CIMGeometricEffectDashes[6,8]）+ 上层灰色实线 1.65pt（colorLocked）
2. 8 个标准类（410000 铁路总类 / 410100-410103 标准轨 / 410200-410202 窄轨），各子类符号 CIM 定义一致
3. **非标准编码识别**：数据中可能混入道路类编码（如 430101/430102），JSON 中无对应符号 → 向用户展示并确认处理（推荐 remove:true）；**移除前必须先告知剩余可见要素数**（规则见 10.7.3 境界线条 4）
4. 验证用 `layer.get_symbol_layers` 确认图层顺序：组1（白虚线）在下层、组2（灰实线）在上层（后绘覆盖前绘）
5. ⛔ 禁止标注（labelClasses 应为空）

**公路（lrdl）：**
1. **必须完整设置 alternate symbols**：13 档备选（L5~L17）一次性传入，禁止分批（踩坑 #15）
2. **【关键】主符号（symbol）自身必须设置 minScale/maxScale，且值取 JSON 的 symbol.minscale/maxscale，严禁用备选符号的覆盖范围**：
   - ⚠️ `layer.update_symbol` 的 `minScale/maxScale` 参数设置的是**主符号自身**的比例尺范围（tool 说明：minScale/maxScale（主符号自身的比例尺）），**不是**该类整体/备选符号的覆盖范围
   - ✅ 正确：国道L18 主符号 minScale=2257, maxScale=1127（= JSON symbol.minscale/maxscale）
   - ❌ 错误：把主符号 minScale 设成备选 L5 的 min（18489334.72）→ 主符号 L18 会在几乎全部比例尺下作为 fallback 显示，覆盖备选切换效果（踩坑 #21）
   - 代码：`update_symbol(layer, target={value:GB}, symbol=主符号CIM, minScale=[double]JSON.symbol.minscale, maxScale=[double]JSON.symbol.maxscale, alternateSymbols=[...])`
3. **备选符号比例尺必须程序化生成**：从 JSON `alternatesymbol[].minscale/maxscale` 逐档读取（规则8），禁止手动抄写/复制其他类别的范围；不同类别备选档数不同（国道13档 L5~L17 / 省道10档 L8~L17 / 县道9档 L9~L17 / 乡道7档 L10~L17 / 村道6档 L12~L17 / 次干道3档 L15~L17），复制相邻类别会错位（踩坑 #21）
4. 色系对照：高速 420901/420902 紫 / 国道 4201xx+430200 橙 / 省道 4202xx 黄 / 县道 4203xx+430501 黄绿 / 乡道 420400 白灰 / 村道 420800+440200+440300+440600 白灰 / 街道次干道 430502+430503 白灰 / 机耕路 440100 白灰(0档) / 内部道路 430600 白灰(0档)
5. 无备选符号的分类（如 440100 机耕路 alternatesymbol 为空数组）→ 只设主符号（minScale/maxScale 也取 JSON symbol.minscale/maxscale）
6. 标注：24 类（名称类 [Name]/[NAME] + 编号类 [RN]，见 10.5.1）
7. **标准 19 类清单**（`gb_alternatesymbols.json` 实有，请以此为准，勿凭记忆裁剪）：

| GB | label | 主符号名 | 备选档数 |
|:---|:---|:---|:---:|
| 420101 / 420102 | 建成国道 / 建筑中国道 | 国道L18 | 13 |
| 420201 / 420202 | 建成省道 / 建筑中省道 | 省道L18 | 10 |
| 420301 / 420302 | 建成县道 / 建筑中县道 | 县道L18 | 9 |
| 420400 | 乡道 | 乡道L18 | 7 |
| 420800 | 村道 | 村道L18 | 6 |
| 420901 / 420902 | 建成高速 / 建筑中高速 | 高速公路L18 | 13 |
| 430200 | 快速路 | 城市快速路(环路)L18 | 13 |
| 430501 | 街道-主干道 | 县道L18 | 9 |
| 430502 / 430503 | 街道-次干道 / 街道-支线 | 其他道路L18 | 3 |
| 430600 | 内部道路 | 内部道路 | 0 |
| 440100 | 机耕路（大路） | 机耕路 | 0 |
| 440200 / 440300 / 440600 | 乡村路 / 小路 / 栈道 | 村道L18 | 6 |

> ⚠️ 区分两个数：**标准 19 类**（符号库全集）≠ **某数据集实际 GB 唯一值数**（如"15 个"，随数据而定）。只处理数据中实际存在的 GB 值。
**水系线（hydl）：**
1. SimpleRenderer 浅蓝实线 width=0.375pt RGB(171,198,239,100)
2. 标注 2 类：L11-L12（whereClause `GB >= 210000 And GB < 260000`，[NAME]，priority 41，288895.85~72223.96）/ L13-L18（无 whereClause，[Name]，priority 40，72223.96~1127）
3. 标注放置 Maplex OffsetCurvedFromLine（沿线偏移弧形）；weihd 魏碑体 9pt RGB(14,122,173)，白色光晕 0.75
   > 📌 `weihd` 就是 `resources/fonts/左斜体.ttf` 的**英文家族名**（该文件同时声明 `weihd` / `左斜体`），不是另一个字体；字体未装时这两个水系标注会回退成默认字体。
4. ⚠️ 标注表达式大小写与 JSON 一致（[NAME] vs [Name]）

**境界线（ABOULN）：**
1. 按 GB 字段分类（实战以 GB 为准，CLASID 编码为参考），标准 4 类：610200 国外地区国界线（**0 备选**）/ 620201 国界线已定界（**5 备选**：全球国界线L1-L2 → L3-L4 → L5 → L6 → L7-L8）/ 620202 国界线未定界（**5 备选**，同上档位）/ 630201 省级界线已定界（**1 备选**：省级行政区划界线L4-L5）
   - ⚠️ **主符号比例尺逐类不同，禁止用同一个值套 4 类**（JSON 实测）：
     - `610200` = `全球国界线L1-L2`，minscale **null → 0**、maxscale 1127
     - `620201` = `已定国界、中朝国界、跳绘线L9-L10`，1155583.42 ~ 288895.85（其备选首档 `全球国界线L1-L2` 的 minscale 同样是 null → 0）
     - `620202` = `未定国界、地区界L9-L10`，1155583.42 ~ 288895.85（同上）
     - `630201` = `省级行政区划界线L6-L10`，9244667.36 ~ 288895.85；唯一备选是 `省级行政区划界线L4-L5`（36978669.43~9244667.36）
2. 已定界=实线（CIMSolidStroke 单/双图层叠加），未定界=虚线（CIMGeometricEffectDashes）
3. 备选符号比例尺逐级衔接（每级 max = 下一级 min）
4. 无匹配类（250200/640201/650201/660201 等）→ 用户确认后 `remove:true`
   - ⚠️ **移除前必须统计并告知用户「移除后该图层剩余可见要素数」**：若该编码是数据主体（实测案例：整层 49/50 要素均为 650201），移除后图层将**完全不可见**，用户会误以为“图层消失”或“制图失败”
   - 必须同时给出替代选项，不得只给 `remove:true`：① 借用相邻级别标准符号（如用 630201 省级界线渲染 650201）② 保留简单细线（自定义、不冒充上级界线，图例标注“非标准编码”）③ 跳过该图层
   - 推荐表述：「标准符号库无此编码。移除后该图层仅剩 N 个要素可见（或完全不可见）。可选：移除 / 借用 XX 符号 / 简单细线区分显示 / 跳过」
5. ⛔ 禁止标注

**居民地（resa）：**
1. 符号：主符号 建筑物楼块L17-L18（深棕描边 0.15pt RGB(100,79,58) + 浅米填充 RGB(231,222,208)）/ 备选 建筑物楼块L15-L16（仅浅米填充无描边，18055.99~4514）
2. 4 类标准（310200 街区 / 310300 单幢房屋、普通房屋 / 310500 高层 / 310501 超高层），符号相同仅 label 不同
3. 只处理数据中实际存在的类（实战数据仅 310300 一个时，只配一个）
4. ⛔ 禁止标注（无 NAME 字段 + 电子地图标准禁标）

**绿地（VEGA）：**
1. SimpleRenderer 浅黄绿填充 RGB(187,215,141) 无描边（无 CIMSolidStroke，与居民地深棕描边不同）
2. 无 GB/ELEMID 分类字段 → 无需唯一值符号化
3. ⛔ 禁止标注（即使有 NAME 字段也不标注）

**水系面（hyda）：**
1. SimpleRenderer 浅蓝填充+描边 0.375pt RGB(171,198,239)
2. 比例尺 null 值处理：`minScale=null` → `set_scale_range` 的 `minScale=0`（无下限）；`maxScale=null` → `maxScale=0`（无上限）。**实测有 null 的是**：水系面（minScale）、行政区划（minScale）、境界线610200（minscale）；⚠️ **绿地不是 null**（288895.85~1127），别照抄本条的 null 处理。
3. 标注 2 类：L11-L12（whereClause `GB >= 210000 And GB < 260000`，[Name]，priority 37，288895.85~72223.96）/ L13-L18（无 whereClause，[Name]，priority 36，72223.96~1127）
4. 标注放置 Maplex HorizontalInPolygon（面内水平放置）
5. ⚠️ **【排障 — `set_label_class` 报"未找到要素图层 'hyda' 或写入失败"】** 若遇到该报错（而图层确实存在），**不要修改 textSymbol 的结构**。水系面标注 JSON 的 `textSymbol` 结构与 POI 标注**完全相同**（`textSymbol{type,symbol}` → `CIMTextSymbol` → `.symbol` = `CIMPolygonSymbol` 承载文字色），因此 10.5 的「cim 必须从 JSON 原样提取、禁止手工挑选字段」规则同样适用。按此顺序排查：
   1. **cim 体积过大 / 表达式转义被破坏**（首选原因，见踩坑 #13、#17）：确认 cim 的 `whereClause` 已去除换行、合并为单行；确认 expression 中 Python 源码的换行转义在 JSON 参数里编码为 `'\\n'`（两个反斜杠）而非 `'\n'`。
   2. **每个类调用时同时传 cim + 简单参数**（`name` / `whereClause` / `minScale` / `maxScale` / `priority` / `visible`），不要只传 cim。
   3. 确认 `textSymbol` 是**整体原样**复制，未手工精简字段。
   4. 以上均不成立时再考虑结构问题，且必须记录实际报错与新结构的对照关系。
   > 正确的标准文字样式（原样提取即可得到）：weihd 字体 / height 9 / 白色光晕 0.75 / 文字色 RGB(14,122,173)。

**行政区划（APROPL）：**
1. SimpleRenderer 乳白填充 RGB(245,244,238)（描边与填充同色）
2. 无 GB/CLASID 分类字段（仅 NAME）→ 无需唯一值符号化
3. ⛔ 禁止标注（即使有 NAME 字段，省级名称也不标注）

### 10.7.4 通用检查清单（C1~C8，各图层必检项）

| 编号 | 检查项 | 通过条件（通用） | 通过条件（图层差异） |
|:---:|:------|:--------|:--------|
| C1 | 渲染器类型 | `layer.get_renderer` 返回的 Type 与 10.7.2 表一致 | UniqueValue：铁路 / 公路 / 境界线 / 居民地；SimpleRenderer：水系线 / 水系面 / 绿地 / 行政区划 |
| C2 | 分类数 | UniqueValue 类数 = **数据中实际存在的 GB 值个数**（不增不减） | 禁止添加数据中不存在的分类；Simple 图层本项记为 N/A |
| C3 | Label 中文名 | 每个类的 label 与 JSON `label` 字段逐字符一致（中文，非编码） | 铁路 / 公路 / 境界线 / 居民地 |
| C4 | 比例尺一致 | `get_renderer` 各类 minScale/maxScale 与 JSON 的 `symbol.minscale/maxscale`（铁路/水系/绿地/行政区划用扁平 `minScale/maxScale`）**全量**相等（shell 比对，浮点用 `[double]`） | 国道等 2257~1127；**null→0 的实例是：境界线610200、水系面、行政区划**（绿地不是 null，是 288895.85~1127）；铁路 1155583.42~1127 |
| C5 | 无多余分类 | 无 `showOther` 兜底类；无 JSON 中不存在编码的残留类 | `showOther=false`；无匹配类须经用户确认后 `remove:true` |
| C6 | 无标注（禁标类） | ⛔ 禁标类图层 `layer.get_labels` 返回空（labelClasses 为 0，或全部 visibility=false） | 禁标类 = 铁路 / 境界线 / 居民地 / 绿地 / 行政区划；允许标注类本项 N/A，改由 10.5 的标注验证清单覆盖 |
| C7 | 备选符号完整 | 各类 `alternateSymbols` 档数与本类别 JSON 一致，且比例尺逐档衔接（每档 max = 下一档 min） | 公路：国道 13 / 省道 10 / 县道 9 / 乡道 7 / 村道 6 / 次干道 3 / 机耕路·内部道路 0；境界线：620201·620202 各 5、630201 1、610200 无；居民地：1 档 |
| C8 | 主符号比例尺未误用备选范围 | 主符号自身 minScale/maxScale = JSON 对应字段（公路/境界线/居民地取 `symbol.minscale/maxscale`；**铁路取扁平 `minScale/maxScale`**），**不等于**任何备选档的范围（踩坑 #21） | 公路必检；境界线 / 居民地 / 铁路同样适用；null 一律按 0 |

> ⛔ 任一项未通过 → 回退对应 Step 重做，不得进入下一步（规则6）。各图层差异项另见 10.7.3。


### 10.7.5 大批量符号化推荐路径（lyrx 注入法，2026-11-05 新增）

> **适用**：UniqueValue + 多档备选符号图层（公路 —— 标准全集 19 类，备选合计 149 档；单次实测数据 14 类 / 114 档）、境界线、居民地，以及任何需写入符号数 > 20 的场景。
> **不适用**：Simple 图层（直接 `layer.update_symbol`）、类数极少的图层（`style.get_symbol` + `update_symbol` 更直观）。

⛔ **关键 CIM 结构（Pro 6.1 实测，必须遵守）**

| 结构 | 正确位置 | 写错的后果 |
|:---|:---|:---|
| 主符号 | `class['symbol'] = {"type":"CIMSymbolReference","symbol":{...},"minScale":..,"maxScale":..}` | — |
| **备选符号** | **`class['alternateSymbols']`**（即 CIMUniqueValueClass 的属性，每个元素是 CIMSymbolReference） | 若写进 `class['symbol']['alternateSymbols']`（CIMSymbolReference）会被**静默丢弃**：导入成功但备选全丢，缩小后颜色/线型还原 |

> 说明：UniqueValue 类上的备选符号属于 **`CIMUniqueValueClass` 的属性**，不要塞进 `class['symbol']`（那是 `CIMSymbolReference`，写了会被静默丢弃）。⚠️ 但 **Simple 渲染器相反** —— 备选符号挂在 `renderer.symbol.alternateSymbols[]` 上（见 `references/CIM-renderers-reference.md` §CIMSimpleRenderer）。两者不冲突，别把 UniqueValue 的结论套到 Simple 上。

**标准流程（零手工转录，符号直接取自 .stylx）**

```
① layer.set_renderer { renderer:"UniqueValue", options:{ field:"GB", showOther:false } }    # 建立类别骨架
② layer.export_symbology { layerName, lyrxPath }                                             # 导出 base lyrx
③ 脚本：读 .stylx 取符号 → 按标准 JSON 写入 renderer（要点见下）
④ layer.import_symbology { layerName, source:lyrx, updateSymbology:"REPLACE", copyLabels:false }
⑤ 若同时需要标注：把 labelClasses 写进 lyrx + import 时 copyLabels:true，然后**必须**再调 layer.enable_labels
⑥ 回读验证：逐类比对 label / 主符号 min·max / 备选档数 / 逐档比例尺 / 符号层类型·线宽·颜色
```

**脚本要点（踩坑实证）**

- `.stylx` 是 **SQLite**：`select NAME, CONTENT from ITEMS where NAME in (...)`；`NAME` 即 `symbolname/label`，`CONTENT` 为符号 CIM JSON
- `CONTENT` **尾部带额外数据**，直接 `json.loads` 会报 `Extra data`；必须用：
  `obj, _ = json.JSONDecoder().raw_decode(text.lstrip('\ufeff'))`
- 比例尺字段：公路/境界线/居民地 → `symbol.symbolname / symbol.minscale / symbol.maxscale` + `alternatesymbol[].symbolname / minscale / maxscale`（**备选项本身就是符号信息对象，不再套一层 `symbol`**）；铁路/水系/绿地/行政区划 → 扁平 `minScale/maxScale`
- `null` 比例尺一律按 `0` 写入
- 遇历 renderer **所有 group**（`for g in renderer['groups']`），不能只取 `groups[0]`（做过 10.6 合并后会有多组）
- 读 lyrx 用 `utf-8-sig`，写用 `utf-8`
- `import_symbology` **不会自动打开标注**：带 labelClasses 导入后 `showLabels` 仍为 false，必须调 `layer.enable_labels`

**实测收益**：一次导入完成（该次数据为公路 14 类 + 114 档备选；标准全集为 19 类 / 合计 149 档，按数据实际存在的 GB 值取用）；对比逐类 `get_symbol`+`update_symbol` 需传输 84 个符号 JSON、上百档备选，token 成本高一个量级。
