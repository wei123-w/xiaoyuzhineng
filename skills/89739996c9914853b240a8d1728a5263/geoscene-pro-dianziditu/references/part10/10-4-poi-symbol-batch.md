# 10.4 地名地址与兴趣点（POI/城镇/地名）图层电子地图符号批量更新（优化版 + 原始版）

> 本文为 part10 分章文件（内容原样保留，含子节）。

### 10.4 地名地址与兴趣点（POI/城镇/地名）图层电子地图符号批量更新（优化版 + 原始版）

> ⚠️ **【适用图层 — 类型驱动，禁止图层名驱动】**
> 本流程适用于**所有在 Part 10.1 中被判定为"地名地址与兴趣点"类型的图层**——判定依据是 **Point 几何 + TYPE 字段（6位编码）**，与图层名无关。
> 典型实例（仅为示例，禁止照搬图层名）：北京POI__抽稀（POI）、中国城镇（地名地址）、PLAPT（地名）等。
> **只要判定为"地名地址与兴趣点"类型，无论图层名是什么，都必须完整执行本流程：10.4 符号（中文label+比例尺）→ 10.5 标注（含无符号类）→ 10.6 同类合并。**
>

> 💡 **DisplayFilter 不在本流程内**：10.1 示例把 POI 描述为"8 个 DisplayFilter(L11-L18)"，那是电子地图标准的**可选增强**，只在用户提出"太密/太拥挤/分级显示"时按 Part 11 的 POI 密度处理协议配置。**首次制图不强制配 DisplayFilter**，本流程只做符号/标签/比例尺/合并。

---



> ⚠️ **优先级规则：**
> 1. ✅ **优先使用优化版流程**（10.4.1）— 流程更短、执行更快、兼容性更好，使用 `management.MatchLayerSymbologyToAStyle` 配合 `.stylx` 符号库匹配符号，再用 `symbol_scales.json` 批量设置标签和比例尺
> 2. ⚠️ **仅在优化版流程执行失败时**（如 `.stylx` 文件不存在、`symbol_scales.json` 缺失、工具报错等），才回退到原始版流程（10.4.2）
> 3. 两个流程的**最终效果一致**，都是应用电子地图标准符号 + 中文标签 + 比例尺控制

---

### 10.4.1 优化版流程（优先使用）

本优化流程通过两个步骤取代原有的逐文件 JSON 读取方式：
1. **符号匹配**：使用 `management.MatchLayerSymbologyToAStyle` 直接将图层字段值与 `.stylx` 符号库匹配
2. **标签 + 比例尺设置**：使用 `symbol_scales.json` 中的预定义数据，通过 `layer.apply_class_style` 批量更新

**适用场景：**
- POI 图层已有 UniqueValue 渲染器（按 TYPE 字段分类）
- Skill 资源目录中存在 `resources/符号库/电子地图制图符号库.stylx` 符号库文件
- Skill 资源目录中存在 `resources/电子地图标准CIM定义/地名地址与兴趣点/显示级别/symbol_scales.json`

**前提条件（与原始流程相同）：**
- GeoScene Pro 环境已就绪
- **必需字体**：`Public_V3.1.ttf`（家族名 `Public`）+ `左斜体.ttf`；⛔ **`Public_V2.0.ttf` 默认不装**（与 V3.1 家族同名，且缺 21 个 `characterIndex`），且必须已通过环境检测1 的三道验收
- 符号库**无需**预先加载到工程：`MatchLayerSymbologyToAStyle` 的 `in_style` 直接传 `.stylx` 绝对路径

#### 工作流

> ⚠️ **路径说明**：以下所有步骤中涉及的资源文件路径（`.stylx` 符号库、`symbol_scales.json`）均为**基于 Skill 根目录的相对路径**。
> 由于 Shell 工作目录不等于 skill 根目录，**必须先在 Step 0 中解析成完整路径**，后续步骤一律使用解析后的完整路径。

---

**Step 0 — 资源定位（强制前置步骤）**

> 📌 资源路径规则见 `references/prerequisites.md` §资源定位：**以 skill 根目录为基准的固定相对路径 + 存在性校验**。禁止递归搜索兜底（命中结果取决于文件系统遍历顺序，不确定）。

执行任何符号化操作前，先做一次存在性校验，**产出两个变量**：`$stylxPath`（符号库完整路径）、`$scalesPath`（比例尺配置完整路径）——后续所有步骤只引用这两个变量，不再出现 a/b 子步骤。

```pwsh
# 以 skill 根目录为基准的固定相对路径（<skillRoot> 为 skill 包根目录）
$stylxPath  = "<skillRoot>/resources/符号库/电子地图制图符号库.stylx"
$scalesPath = "<skillRoot>/resources/电子地图标准CIM定义/地名地址与兴趣点/显示级别/symbol_scales.json"

$missing = @()
foreach ($p in @($stylxPath, $scalesPath)) {
    if (Test-Path $p) {
        Write-Host "OK : $((Resolve-Path $p).Path)"
    } else {
        Write-Host "MISSING: $p"
        $missing += $p
    }
}
if ($missing.Count -eq 0) {
    # 校验通过后固化为完整路径，供后续 Step 直接使用
    $stylxPath  = (Resolve-Path $stylxPath).Path
    $scalesPath = (Resolve-Path $scalesPath).Path
    Write-Host "STYLX  = $stylxPath"
    Write-Host "SCALES = $scalesPath"
} else {
    Write-Host "❌ 资源缺失，请检查 skill 包完整性后重试"
}
```

> ⚠️ **失败处理**：若 `$stylxPath` 缺失 → 标记"符号库文件缺失"，回退到原始版流程（10.4.2）。
> 若 `$scalesPath` 缺失 → 标记"比例尺配置文件缺失"，跳过 Step 3-6，回退到原始版。
> 两者都缺失 → 停止并提示用户检查 skill 包，不要用其他文件顶替。

---
**Step 1 — 确认渲染器为 UniqueValue 类型（若尚未设置）**

```json
工具：layer.set_renderer
参数：{
  "layerName": "目标POI图层名",
  "renderer": "UniqueValue",
  "options": {
    "field": "TYPE",
    "showOther": false
  }
}
```

如果图层已按 TYPE 字段设为 UniqueValue 渲染器且 `showOther=false`，跳过此步。

---

**Step 2 — 使用电子地图制图符号库匹配符号**

```json
工具：management.MatchLayerSymbologyToAStyle
参数：{
  "in_layer": "目标POI图层名",
  "match_values": "TYPE",
  "in_style": "{Step 0 产出的 $stylxPath}"
}
```

> **路径取值**：`in_style` 必须是 **Step 0 校验并 `Resolve-Path` 后的 `$stylxPath` 完整路径**（例：`<skillRoot>\resources\符号库\电子地图制图符号库.stylx`），不要传相对路径。
>
> 此工具将 TYPE 字段值与 `.stylx` 中的符号名称进行匹配，自动为每个 TYPE 编码分配对应的 Public 字体图标（符号库中 191 个 6 位 TYPE 名称与 `symbol_scales.json`、`TYPE_*.json` 完全对应）。

---

**Step 3 — 读取 symbol_scales.json**

```powershell
# 使用 Step 0 产出的 $scalesPath
$content = Get-Content -Path $scalesPath -Raw -Encoding UTF8
$scales = $content | ConvertFrom-Json

# 输出示例确认读取成功
$scales | Select-Object -First 5 | Format-Table TYPE, label, minScale, maxScale -AutoSize
```

> **路径取值**：`$scalesPath` 为 Step 0 校验并 `Resolve-Path` 后的完整路径（例：`<skillRoot>\resources\电子地图标准CIM定义\地名地址与兴趣点\显示级别\symbol_scales.json`）。

文件结构示例：
```json
[
  { "TYPE": "061502", "label": "公墓", "minScale": 9028, "maxScale": 1127 },
  { "TYPE": "070102", "label": "三级甲等医院", "minScale": 72223.96, "maxScale": 1127 },
  ...
]
```

> ⚠️ **注意**：minScale/maxScale 可能为**浮点值**（如 18055.99、72223.96），脚本中必须用 `[double]` 而非 `[int]` 转换，否则精度丢失（见 Step 5+6 的强制规则）。

---

**Step 4 — 获取当前渲染器，提取所有 TYPE 唯一值**

```json
工具：layer.get_renderer
参数：{ "layerName": "目标POI图层名" }
```

从返回结果的 UniqueClasses 中提取每个类的 `Values[0]`（TYPE 编码）。

---

**Step 4.5 — 展示分析结果并确认（强制，规则10）**

> ⛔ 优化版流程同样受"修改前先确认"约束。在调用 `apply_class_style` 之前，**必须**先向用户展示下列内容并取得确认：

1. 目标图层名称
2. 将应用样式（中文 label + 比例尺）的 TYPE 类数量（= 渲染器唯一值个数）
3. 其中**无匹配标准符号**、将被移除或保持的类数量
4. 总计数量

一次确认即覆盖该批全部类的样式应用；若后续范围变化（增删类、改图层）须重新确认。

---

**Step 5+6（合并）— 用shell自动生成参数并执行 apply_class_style**

> ⛔ **强制规则**：此步骤**禁止**AI手动构造classes数组。必须使用shell脚本从 `symbol_scales.json` 自动生成参数。
> ⛔ **比例尺精度**：`minScale`/`maxScale` 必须用 `[double]` 转换（保留浮点精度），**禁止** `[int]`（会截断 `18055.99` → `18055`）。

**① 从Step 4的get_renderer结果中提取所有TYPE唯一值**

渲染器TYPE列表（如 `["061502", "070102", "100707", ...]`）。

**② shell脚本自动构建classes数组：**

```powershell
# 读取 symbol_scales.json（使用 Step 0 产出的 $scalesPath）
$scales = Get-Content $scalesPath -Raw -Encoding UTF8 | ConvertFrom-Json

# 渲染器TYPE列表（从 get_renderer 的 UniqueClasses[].Values[0] 原样提取）
$rendererTYPEs = @("61502", "70102", "100707", ...)  # ← 替换为实际值（保留原始值，不要自行补0）

# ⛔ 关键：symbol_scales.json 的 TYPE 一律是 6 位，渲染器值可能不足 6 位 → 比较前必须补 0
function Get-PaddedType([string]$t) {
    $t = ([string]$t).Trim().Trim("'").Trim()
    if ($t -match '^\d{1,6}$') { return $t.PadLeft(6, '0') }
    return $t
}

# 自动构建classes数组
$classes = @()
$unmatched = @()
foreach ($type in $rendererTYPEs) {
    $padded = Get-PaddedType $type
    $match  = $scales | Where-Object { $_.TYPE -eq $padded }
    if ($match) {
        $classes += @{
            match     = $type                       # ⚠️ 用图层原始值，不能用补0后的值
            label     = $match.label
            minScale = [double]$match.minScale     # ⚠️ 必须 [double]，保留浮点精度
            maxScale = [double]$match.maxScale
        }
    } else {
        $unmatched += $type
    }
}
# ⛔ 无匹配的类必须**先**列出并处理，禁止静默塞 label=编码 / 比例尺=0
if ($unmatched.Count -gt 0) {
    Write-Host ("❌ 以下 TYPE 在 symbol_scales.json 中无标准条目（多为未补0或编码异常），请先排查再执行: " + ($unmatched -join ', '))
    Write-Host ("   已匹配 {0} 个 / 应为 {1} 个" -f $classes.Count, $rendererTYPEs.Count)
} else {
    # 全部匹配才输出 JSON 供直接传入 layer.apply_class_style
    # ⛔ 单元素数组防退化：必须用 -InputObject 把整个数组当输入（PowerShell 5.1 兼容写法）
    #    直接 `$classes | ConvertTo-Json` 在只有 1 个类时会输出对象 {...} 而不是 [{...}]（已实测）
    #    PS7+ 也可写成 `$classes | ConvertTo-Json -Depth 10 -AsArray`
    ConvertTo-Json -InputObject @($classes) -Depth 10
}
```

> **关键说明：**
> - shell脚本从JSON文件**直接读取**minScale/maxScale值，AI无需手写任何数字
> - **先补0再比对**（`61502` → `061502`），否则永远匹配不上 → 比例尺全丢、标签变裸编码
> - 遍历渲染器中所有TYPE编码，确保**无遗漏**
> - 输出的JSON直接作为 `apply_class_style` 的 `classes` 参数；用 `-InputObject @($classes)` 保证只有 1 个类时仍是数组
> - 渲染器有N个值，classes数组就必须有N个条目；**无标准条目的类不得静默兜底**，须列出并确认

**③ 将shell输出的JSON直接传入layer.apply_class_style：**

```json
工具：layer.apply_class_style
参数：{
  "layerName": "目标POI图层名",
  "classes": {shell输出的classes数组}
}
```

**参数说明：**
- `match`：TYPE编码字符串（与渲染器中的Values[0]一致）
- `label`：中文图例标签（从symbol_scales.json读取）
- `minScale`：对应JSON中的minScale（缩小超过此值隐藏）
- `maxScale`：对应JSON中的maxScale（放大超过此值隐藏）

---

**Step 7 — 全量自动化验证（不再抽查）**

使用shell脚本逐项比对每个类的MinScale与symbol_scales.json中的标准值：

```powershell
# ===== 全量自动化验证（修正版：补0 + 计数全覆盖 + Min/Max 双比对）=====
$scales = Get-Content $scalesPath -Raw -Encoding UTF8 | ConvertFrom-Json

function Get-PaddedType([string]$t) {
    $t = ([string]$t).Trim().Trim("'").Trim()
    if ($t -match '^\d{1,6}$') { return $t.PadLeft(6, '0') }
    return $t
}

# actual 侧：由 layer.get_renderer 的返回落盘为 JSON 后读取（禁止手工抄写）
$uniqueClasses = Get-Content "{renderer_actual.json 路径}" -Raw -Encoding UTF8 | ConvertFrom-Json

$errors = 0; $total = 0; $nocmp = 0
foreach ($class in $uniqueClasses) {
    $type   = [string]$class.TYPE
    $padded = Get-PaddedType $type
    $expected = $scales | Where-Object { $_.TYPE -eq $padded }
    if (-not $expected) {
        # ⛔ 少了这一支：原脚本会"跳过且不计数"，于是漏配的类被静默忽略、验证照样通过
        Write-Host "⚠️ $type 在 symbol_scales.json 中无标准条目（不参与比例尺比对，需人工确认）"
        $nocmp++
        continue
    }
    $total++
    $actualMin   = [double]$class.MinScale
    $actualMax   = [double]$class.MaxScale
    $expectedMin = [double]$expected.minScale
    $expectedMax = [double]$expected.maxScale
    if ([math]::Abs($actualMin - $expectedMin) -gt 0.01) {
        Write-Host "❌ $type ($($expected.label)): MinScale=$actualMin (应为$expectedMin)"; $errors++
    }
    if ([math]::Abs($actualMax - $expectedMax) -gt 0.01) {
        Write-Host "❌ $type ($($expected.label)): MaxScale=$actualMax (应为$expectedMax)"; $errors++
    }
}

Write-Host "可对照类: $total | 无标准条目: $nocmp | 渲染器类数: $($uniqueClasses.Count)"
if ($errors -gt 0) {
    Write-Host "❌ 验证失败！$total 个可对照类中 $errors 项比例尺不匹配！需回退修复。"
} elseif ($total -ne $uniqueClasses.Count) {
    Write-Host "❌ 验证未通过：有 $nocmp 个类没有对照上标准条目（补0或数据编码可能有问题）。"
} else {
    Write-Host "✅ 全量验证通过：$total 个类的 Min/Max 比例尺与 symbol_scales.json 完全一致，且无漏配类。"
}
```

验证要点（全量自动化，非抽查）：
- ✅ shell脚本逐项比对通过（0个错误）
- ✅ **参与比对的类数 == 渲染器类数**（否则说明有类没对照上：多半是没补0）
- ✅ 符号为Public字体图标（CIMCharacterMarker，fontFamilyName=Public）
- ✅ 总类别数正确（无意外移除）

> ⚠️ **执行清单**：完成Step 7后必须逐项勾选：
> - ☐ Step 4.5 已向用户展示分析结果并取得确认
> - ☐ 使用shell脚本生成了classes数组（零手工转录）
> - ☐ 全量验证通过（0个错误）
> - ☐ 符号为Public字体图标
> - ☐ 总类别数正确

#### 回退规则

**明确回退条件（满足任一即可）：**
1. `.stylx` 符号库文件不存在或无法加载 → 回退到原始版 Step 2-3（逐文件读取 JSON 符号）
2. `symbol_scales.json` 文件不存在或格式错误 → 跳过 Step 3-6，直接使用原始版的方式读取 `/符号渲染/` 目录下的 JSON 文件获取标签和比例尺
3. `MatchLayerSymbologyToAStyle` 工具执行报错（非预期结果） → 回退到原始版 Step 0-5
4. `layer.apply_class_style` 执行后类别数量异常减少（如丢失超过 5 个类） → 回退到原始版逐类 `layer.update_symbol` 方式

> **关键原则**：优化版失败时**必须有明确的回退路径**，不得在失败后卡住流程。应自动切换到原始版继续执行。

---

### 10.4.2 原始版流程（优化版失败时回退到此版本）

本流程用于对 GeoScene Pro 中点要素 POI 图层的 **UniqueValue（唯一值）渲染器**进行批量符号更新。
通过读取 `resources/电子地图标准CIM定义/地名地址与兴趣点/符号渲染/` 目录下的 191 个 JSON 符号定义文件，
将图层中指定字段（如 `TYPE`）的每个唯一值类别替换为对应的 CIM 符号，并同步更新图例标签（Label）为中文名称。

**适用场景：**
- 已有 POI 点图层，使用 UniqueValue 渲染器基于 TYPE 字段分类
- 已有 JSON 格式的 CIM 符号定义文件（`resources/电子地图标准CIM定义/地名地址与兴趣点/符号渲染/TYPE_*.json`）
- 需要将 JSON 中的 CIM 符号批量应用到图层，并设置中文图例标签
- 需要移除没有对应符号文件的类别

**依赖条件：**
- JSON 符号文件目录：`resources/电子地图标准CIM定义/地名地址与兴趣点/符号渲染/`
- 文件名格式：`TYPE_{6位编码}_{中文名称}.json`（编码为6位数字，不足6位补0）
- JSON 结构：`{ "TYPE": "编码", "label": "名称", "symbol": CIMPointSymbol }`（`symbol` 直接为 CIMPointSymbol 对象，无外层 CIMSymbolReference 包装）

#### 强制流程协议

本流程定义的全部步骤构成一个 **封闭流程**。执行时必须严格按照以下步骤顺序操作，不得跳过、合并或更改顺序。

**规则：**
1. **必须按步骤顺序执行**，不得跳过步骤 1 直接做步骤 2
2. **先感知环境**：执行图层操作前必须获取当前上下文（工程、地图、图层列表）
3. **先查后改**：获取当前渲染器 → 建立映射 → 再执行更新
4. **修改操作（update_symbol / set_renderer）必须经用户确认**，但查询性操作（get_renderer、shell 读文件）可自动执行
5. **TYPE 编码补0规则**：图层中 TYPE 字段值若不足6位，前缀补0后再与 JSON 文件名中的编码进行匹配（详见 Part 6 中的 TYPE 编码补0匹配规则）

#### 工作流

**Step 0 — 确认工程与图层状态**

```
工具：project.get_info
工具：map.get_active
工具：layer.get_layers    → 确认目标 POI 图层存在于当前地图中
```

**Step 1 — 获取渲染器 & 提取所有唯一 TYPE 编码**

```
工具：layer.get_renderer
参数：{ "layerName": "目标POI图层名" }
```

从返回结果的 UniqueClasses 数组中，逐一提取每个类的 Values[0]（即 TYPE 编码值），得到 **所有需要渲染的 TYPE 编码列表**。

> 示例结果：["30203", "61502", "100707", "110101", "130001", ...]

**Step 2 — 查找 JSON 符号文件，建立编码-名称-符号映射**
> 📌 路径以 **skill 根目录**为基准固定拼接：`<skillRoot>/resources/电子地图标准CIM定义/地名地址与兴趣点/符号渲染/`。读取前用 `Test-Path` 校验；失败即报"资源缺失"并停止，**不做递归搜索**（见 `references/prerequisites.md` §资源定位）。

使用 shell（PowerShell）列出 JSON 符号目录下的所有文件：

```powershell
Get-ChildItem -Path "resources/电子地图标准CIM定义/地名地址与兴趣点/符号渲染/" -Filter "*.json" | ForEach-Object { $_.BaseName }
```

文件名解析规则：`TYPE_{6位编码}_{中文名称}.json`，提取 `{6位编码}` 和 `{中文名称}`。

**匹配流程：**

```
for each 图层TYPE值:
    补0到6位 → 得到 6位编码
    在 JSON 文件名中查找匹配的 6位编码
    如果匹配：
        记录：{ 图层原始TYPE值, 6位编码, 中文名称, CIMPointSymbol }
    如果不匹配：
        记录到"无匹配列表"
```

**映射表结构示例：**

| 图层原始值 | 补0后 | 匹配文件名 | 中文名称 |
|:---------:|:-----:|:----------:|:--------:|
| 61502 | 061502 | TYPE_061502_公墓.json | 公墓 |
| 70102 | 070102 | TYPE_070102_三级甲等医院.json | 三级甲等医院 |
| ... | ... | ... | ... |

**Step 3 — 逐一读取 JSON 文件，提取 CIM 符号和中文名称**

对于每个匹配的 TYPE 编码，使用 shell 读取 JSON 文件：

```powershell

# ⚠️ 必须使用 -Encoding UTF8 参数！JSON 文件中包含中文字段（label），
# 不加 UTF8 参数时 PowerShell 默认使用系统编码（GBK），
# 中文字符会乱码导致 ConvertFrom-Json 解析失败。
$path = "resources/电子地图标准CIM定义/地名地址与兴趣点/符号渲染/TYPE_{6位编码}_{名称}.json"
$content = Get-Content -Path $path -Raw -Encoding UTF8
$json = $content | ConvertFrom-Json
$symbol = $json.symbol | ConvertTo-Json -Depth 10 -Compress  # symbol 直接是 CIMPointSymbol，无需解包
$label = $json.label
```

提取 `symbol`（即 CIMPointSymbol 对象）和 `label`（中文名称）。

> **注意**：JSON 中的 `symbol` **直接**是 CIMPointSymbol 对象，无需通过 CIMSymbolReference 解包，可直接传入 `set_renderer` 的 `classes[].symbol` 参数。

**Step 4 — 向用户展示分析结果并确认**

在用 `ask`（confirm 类型）向用户确认前，**必须先展示分析结果**：

1. **有对应符号文件的编码列表**（含中文名称）
2. **无对应符号文件的编码列表**（将被移除或保持）
3. 总计数量

确认内容：
- 目标图层名称
- 有匹配的编码数量（将被更新）
- 无匹配的编码数量（将被移除或保持）
- 是否确认执行

**Step 5 — 执行更新（使用 `layer.update_symbol` 逐类更新）**

使用 **`layer.update_symbol` 配合 `target.value` 逐类更新**，分别处理匹配类和不匹配类。

> **选择原因**：`layer.set_renderer` 的批量模式在复杂 UniqueValue 渲染器（大量类别）场景下，`showOther` 和 classes 参数的组合存在兼容性问题。改用 `layer.update_symbol` 逐类更新，每个类独立操作，精确可控。

**分两阶段执行：**

---

**阶段 5A — 更新有匹配的 TYPE 类**

对每个匹配的 TYPE 编码，依次调用 `layer.update_symbol`：

```
工具：layer.update_symbol
参数：
  layerName: "目标POI图层名"
  target: { "value": "61502" }       # 唯一值类的字段值（图层原始值）
  symbol: { CIMPointSymbol 对象 }     # 从 JSON 文件提取的完整符号
  label: "公墓"                       # 中文图例标签
  minScale: 9028                    # 拉远极限（分母大于此值即隐藏；数值较大）
  maxScale: 1127                    # 拉近极限（分母小于此值即隐藏；数值较小）
```

**参数说明：**
- `target.value`：唯一值类的字段值（即 TYPE 编码，使用图层中的原始值，非补0后的值）
- `symbol`：从 JSON 文件提取的完整 `CIMPointSymbol` 对象（直接传入，无需 CIMSymbolReference 包装）
- `label`：图例中显示的中文标签
- `minScale` / `maxScale`：该类的比例尺可见范围

> **注意**：`update_symbol` 每次只能更新一个类，有 N 个匹配的 TYPE 编码就需要调用 N 次。
>
> **参数嵌套规范**：所有业务参数（`layerName`、`target`、`symbol`、`label` 等）**必须**嵌套在工具的 `parameters` 对象内，不可直接放在顶层（参考踩坑 #8）。

---

**阶段 5B — 移除无匹配的 TYPE 类**

对没有对应符号文件的 TYPE 编码，使用 `remove: true` 参数从渲染器中移除该类：

```
工具：layer.update_symbol
参数：
  layerName: "目标POI图层名"
  target: { "value": "30203" }       # 要移除的唯一值类的字段值
  remove: true                       # 设为 true 则从渲染器中移除该类
```

**参数说明：**
- `remove: true`：从 UniqueValue 渲染器中移除指定类，后续 `get_renderer` 不再返回它
- 支持唯一值(UniqueValue)、分级色彩(ClassBreaks)、分级符号渲染器

> **注意**：移除后该 TYPE 值对应的要素将不再显示（除非有 `defaultSymbol` 兜底）。如需保留但隐藏，可使用 `visible: false` 替代移除。

---

**Step 5 执行流程总结：**

```
获取所有 TYPE 编码列表（来自 step 1 的渲染器）
         │
         ├── 有匹配的 TYPE 编码（34 个）
         │      └── for each: layer.update_symbol({ target: {value}, symbol, label, minScale, maxScale })
         │
         └── 无匹配的 TYPE 编码（15 个）
                └── for each: layer.update_symbol({ target: {value}, remove: true })
```

**Step 6 — 验证结果**

```
工具：layer.get_renderer
参数：{ "layerName": "目标POI图层名" }
```

从返回的 UniqueClasses 中抽查几个关键类别，验证：
- **有匹配的类**：Label 已更新为正确的中文名称；Symbol 中的 symbolLayers 已更新为 CIMCharacterMarker（fontFamilyName=Public）
- **无匹配的类**：已从 UniqueClasses 列表中移除，不再出现
- **保留的类**：所有保留的类均具有正确的符号、中文标签和比例尺范围

#### 使用的工具清单

| 工具 | 用途 |
|:----|:-----|
| project.get_info | 获取当前工程信息 |
| map.get_active | 获取当前活动地图 |
| layer.get_layers | 获取图层列表，确认目标图层存在 |
| layer.get_renderer | 获取渲染器信息（提取 UniqueClasses、TYPE 编码和当前符号） |
| layer.set_renderer | （可选）将图层渲染器切换为 UniqueValue 类型（如尚未设置） |
| layer.update_symbol | 逐类更新符号（symbol、label、minScale、maxScale）或移除类（remove: true） |
| shell (PowerShell) | 读取 JSON 文件内容 / 列出目录文件 |
| ask (confirm) | 修改前获取用户确认 |

#### 注意事项

1. **渲染器必须是 UniqueValue 类型**：如果当前渲染器是 Simple 或其他类型，需先用 `layer.set_renderer` 切换为 UniqueValue 渲染器，且必须设置 `showOther=false` 关闭"其他"类别
2. **JSON 文件编码**：必须使用 UTF-8 编码读取，否则中文内容会乱码导致 JSON 解析失败
3. **TYPE 编码补0匹配**：图层 TYPE 值不足6位时补0后再匹配 JSON 文件名，补0不影响图层原始值
4. **符号层级**：JSON 中的 `symbol` 直接就是 CIMPointSymbol 对象，可直接传入 `update_symbol` 的 symbol 参数，无需解包
5. **无对应文件的 TYPE 编码**：使用 `layer.update_symbol` 的 `remove: true` 移除，或 `visible: false` 隐藏
6. **classes 参数限制**：`set_renderer` 的 classes 参数用于"覆盖已存在类别的样式"，不能用来"创建"新分类规则
7. **修改需确认**：所有修改性操作执行前必须经用户确认

---

