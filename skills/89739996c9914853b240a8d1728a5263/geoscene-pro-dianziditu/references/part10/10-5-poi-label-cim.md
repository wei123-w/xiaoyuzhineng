# 10.5 标注 CIM 配置工作流（Pro 智能助理内置工具）

> 适用范围：**POI/地名** 与 **公路线** 的标注配置。POI 部分为主流程；公路线 24 类实战示例见下方 10.5.1。
> 本文件即入口判断表中「配置标注 / 设置标注 / 标注不显示」对应的 10.5 工作流。

> 本文为 part10 分章文件（内容原样保留，含子节）。

### 10.5 POI/地名标注CIM配置工作流（使用 Pro 智能助理内置工具）

> ⛔ **【强制规则 — 禁标类图层禁止标注】** 电子地图标准明确规定以下图层**禁止配置任何标注**：
> - **铁路线（lrrl / 铁路）**、**境界线（ABOULN）**、**居民地面（resa）**、**绿地面（VEGA/绿地）**、**行政区划面（APROPL）**
>
> 在执行标注配置前，必须先检查目标图层类型。如果 `layer.get_info` 返回的图层名或 要素映射表（quick-ref §6）匹配结果为以上任一类型，则**跳过整个 Part 10.5 标注工作流**，不得调用 `layer.set_label_class` 或配置任何 labelClasses。此规则优先级最高，任何情况下不得违反。
>
> 仅以下图层允许标注：**公路线（lrdl）**、**水系线（hydl）**、**水系面（hyda）**、**POI 兴趣点**。

> ⛔ **【强制规则 — 先获取数据全量 TYPE 唯一值（含无符号类），再按 whereClause 匹配】**
> Step 0 必须先获取当前图层的**数据全量 TYPE 唯一值列表**（必须包含"无符号但数据中存在"的类，而非仅渲染器中的类）。

> 关键认知（踩坑教训 2026-08-12）：符号化流程（Part 10.4）会**移除无标准符号的类**（如无对应符号文件的 TYPE 编码），导致 `layer.get_renderer` 返回的渲染器唯一值 **不等于** 数据全量唯一值。而这类"无符号但存在"的 TYPE 往往**仍需要标注**（电子地图标准为其定义了标注类）。若基于渲染器唯一值匹配标注，会**错误跳过**这些标注类——例如 TYPE=140102（中国国家名）无符号，但"中国国家名L3-L4/L5-L7"标注类必须配置（不符号化但需标注）。
>
> ⚠️ **前提校验（否则标了也看不见）**：要素**不被绘制 → 标注也不会被放置**。若该 TYPE 已在 10.4 阶段用 `remove:true` 移出渲染器（10-4 阶段 5B 明确写了"移除后对应要素将不再显示"），那给它配标注等于白配。想让"无符号类"真的显示出来，必须**在 10.4 阶段就决定保留**：保留 `defaultSymbol` 兜底，或给该类一个极简符号（如 4pt 空心点），而不是先移除再指望标注。执行本步前先用 `layer.get_renderer` 确认目标类是否还在渲染器里；已被移除 → 回退到 10.4 补做，不要继续往下配标注。
>
> Step 1 读取标注目录下所有 JSON 文件后，**不得直接全部配置为标注类**。必须逐一检查每个文件的 `whereClause` 属性：
> - 如果数据全量 TYPE 唯一值的**至少一个值**出现在该文件的 `whereClause` 中 → 该文件适用本数据，配置为标注类
> - 如果数据全量 TYPE 唯一值中没有任何值出现在 `whereClause` 中 → 该文件不适用于本数据，**跳过**，不配置
>
> **匹配示例**：
> ```
> 数据全量TYPE唯一值列表（含无符号类）：["030400", "100707", "090205", ...]
> JSON文件 whereClause: "TYPE IN ('030400','030401','090205')"
> → "030400" 和 "090205" 都出现在 whereClause 中 → ✅ 适用，配置该标注类
>
> JSON文件 whereClause: "TYPE = '140102'"
> → 数据中没有任何值 = '140102' → ❌ 不适用，跳过该文件
> ```

> ### 执行流程图
> ```
> 获取数据全量TYPE唯一值列表（含无符号类）
>         │
>         ├── 读取标注目录下所有 JSON 文件
>         │
>         ├── 对每个文件：
>         │      ├── 提取 whereClause
>         │      ├── 检查数据全量TYPE唯一值（含无符号类）是否在 whereClause 中出现
>         │      ├── ✅ 有匹配 → 配置为标注类
>         │      └── ❌ 无匹配 → 跳过该文件
>         │
>         └── 统计：匹配 N 个 / 跳过 M 个 / 总计（以目录实际文件数为准）
> ```

> ⛔ **强制规则 — cim：JSON原样提取，禁止手工挑选字段**
> cim 参数中**禁止**包含以下字段（这些字段通过简单参数传入）：
> - `expression`、`expressionEngine` → 简单参数 `expression`/`engine`
> - `name` → 简单参数 `name`
> - `whereClause` → 简单参数 `whereClause`
> - `minimumScale`、`maximumScale` → 简单参数 `minScale`/`maxScale`
> - `priority` → 简单参数 `priority`
> - `visibility` → 简单参数 `visible`
>
> cim **必须从JSON原样提取**，保留以下所有字段的**完整原始内容**（禁止手工精简）：
> - `"type": "CIMLabelClass"`
> - `"featuresToLabel"` — **原样传入**，如 `"AllVisibleFeatures"`
> - `"maplexLabelPlacementProperties"` — **原样整块传入**，包含全部子字段（thinDuplicateLabels/primaryOffset/rotationProperties/polygonInternalZones等全部保留）
> - `"standardLabelPlacementProperties"` — **原样整块传入**，包含全部子字段（rotationType等全部保留）
> - `"textSymbol"` — 文字样式（SimHei字体、白色光晕等）
> - `"useCodedValue"` — **原样传入**，如 `true`
>
> **⚠️ 关键规则**：`maplexLabelPlacementProperties` 和 `standardLabelPlacementProperties` 必须从JSON文件**原样整体复制**到cim中，不得手工挑选字段。手工挑选必然遗漏字段（如 thinDuplicateLabels、primaryOffset、removeAmbiguousLabels、rotationProperties 等）。
>
> **错误示范**：手工构造maplex仅包含部分字段，遗漏 thinDuplicateLabels/primaryOffset/rotationProperties 等
> **正确做法**：`json.dumps(data["maplexLabelPlacementProperties"])` 原样传入

> ⚠️ **【强制规则 — 标注表达式：字段名匹配 + 换行转义（2026-08-12 踩坑）】**
> 1. **字段名必须与数据实际字段一致**：标注 JSON 的 expression 默认用 `[NAME]`，但 POI/地名数据字段可能是 `area_name`（如中国城镇以 area_name 标注为主，数据无 NAME 字段）。配置前必须用 `layer.get_fields` 核对 expression 引用的字段是否真实存在；不存在则整体替换为实际字段名（含 Python 函数体内全部 `[NAME]`）。
> 2. **Python 换行转义必须保留**：标注 JSON 的 expression 里，Python 源码中的换行由「反斜杠 + n」两个字符表示。传给 `layer.set_label_class` 的 JSON 参数时必须保持为**两个反斜杠**（写作 `'\\n'`），这样 JSON 解析后 Python 源码里仍是「反斜杠 + n」，换行正常；若降级为**一个反斜杠**（`'\n'`），JSON 会把它还原为**真正的换行符**，Python 源码随即变成跨行字符串 → SyntaxError → 标注引擎**静默失败、标注不显示**（execute 成功 ≠ 生效）。
> 3. **配置后必须用 get_labels 验证转义**：返回的 expression 中应能看出**反斜杠 + n**；若显示为「引号 + 真实换行 + 引号」，说明转义已被破坏，必须重配。详见踩坑 #17。

**Step 1 — 获取数据全量TYPE唯一值列表（含无符号类）**

使用 `layer.get_renderer` 获取当前图层的唯一值（UniqueClasses 中的 Values），⚠️ 若渲染器已因符号匹配被精简（无符号类被移除），必须按下方"获取方式"补充无符号类，得到数据全量 TYPE 唯一值：

```
工具：layer.get_renderer
参数：{ "layerName": "目标图层名" }
```

必须包含无符号类：标注匹配必须基于**数据全量 TYPE 唯一值**（含无符号但存在的类），不能仅基于渲染器中的类（符号化会移除无符号类，导致遗漏"不符号化但需标注"的类）。

获取方式（按优先级）：
1. **优先**：若在 Part 10.4 符号化前已记录初始唯一值列表（set_renderer(UniqueValue) 后、符号匹配前的 layer.get_renderer 结果，此时包含全部类），直接使用。
2. **回退**：若渲染器已被符号匹配工具精简（无符号类被移除），用 `layer.get_renderer` 获取当前唯一值，并**额外用 `inspection.sample`（count 取 500~1000）抽样数据源**，将样本中出现的 TYPE 值并入唯一值列表（发现被遗漏的无符号类）。
3. **兜底**：结合渲染器结果 + 抽样结果综合分析，向用户展示全部唯一值（标注哪些有符号、哪些无符号但需标注）后确认。

从结果中提取所有类的 Values[0]（即字段值，TYPE 编码），得到**数据全量 TYPE 唯一值列表**。

> 示例结果：["010100", "020201", "030400", "100707", "090205", ...]

---

**Step 2 — 读取标注定义文件，按 whereClause 匹配**

列出 Resources 对应目录下所有的 `.json` 标注定义文件：

```powershell
# 注：{资源路径} = skill 根目录下的固定相对路径（见 references/prerequisites.md §资源定位）

Get-ChildItem -Path "{资源路径}/" -Filter "*.json" | ForEach-Object { $_.BaseName }
```

对每个 JSON 文件，**逐一检查 whereClause 匹配**。

> ⛔ **【强制规则 — whereClause 必须按三种形态解析，禁止只取"单引号内的值"】**（2026-11-05 修正）
> 资源目录里的 whereClause **不是统一写法**，实测三种形态并存：
>
> | 形态 | 实例（来自 `resources/电子地图标准CIM定义/`） | 只提取单引号值的后果 |
> |:---|:---|:---|
> | ① 字符串 IN 列表 | POI：`TYPE IN ('030701', '090101', ...)` | 可正常提取 |
> | ② **纯数字 IN 列表（无引号）** | 公路：`GB IN (420101, 420102, 430200)` | **提取为空 → 24 个公路标注类全部被误判"不匹配"** |
> | ③ **范围比较（And 连接）** | 水系线/水系面：`GB >= 210000 And GB < 260000` | **取到 210000/260000 两个端点值 → 与实际 GB（如 210101）无交集 → 2+2 类全部被误判"不匹配"** |
>
> **解析算法（四态）**：
> 1. `whereClause` 为空/null → **无条件适用**（全量匹配）；
> 2. 含 `IN (...)` → 取括号内全部 token，**去空格、去单引号**后构成集合 S，与实际值求交集；
> 3. 含 `= 值`（且不含 `>`/`<`） → S = {该值}；
> 4. 含 `>=`/`>`/`<=`/`<` → 按**数值区间**判断：任一实际值满足全部比较条件即匹配。
>
> **另有两个前置处理**：
> - **补0**：比较前把实际值（不足 6 位的数字编码）与 whereClause 里的数字编码**统一补 0 到 6 位**，否则 `30203` 与 `'030701'` 永远不相等（见 `prerequisites.md` §TYPE编码补0匹配）。
> - **无法解析**（既非以上四态）→ 不匹配，并在展示结果里标注"⚠️ 需人工复核"，**不得**静默跳过。

可直接复用的 PowerShell 实现（覆盖本 skill 全部 47 个标注 JSON 的 whereClause 写法，含 2 个空值；**首次使用时先跑一遍下面的自检用例**，三条全为 True 再投入使用）：

```powershell
function Test-WhereClauseMatch {
    param([string]$WhereClause, [string[]]$ActualValues)

    if ([string]::IsNullOrWhiteSpace($WhereClause) -or $WhereClause.Trim() -eq 'null') { return $true }  # ① 空 → 无条件适用

    # 实际值归一化：去引号 + 不足6位补0
    $vals = @()
    foreach ($v in $ActualValues) {
        if ($null -eq $v) { continue }
        $t = ([string]$v).Trim().Trim("'").Trim()
        if ($t -match '^\d{1,6}$') { $t = $t.PadLeft(6, '0') }
        $vals += $t
    }

    # ② IN 列表（有无引号都支持）
    $m = [regex]::Match($WhereClause, '(?i)IN\s*\(([^)]*)\)')
    if ($m.Success) {
        $set = @()
        foreach ($token in ($m.Groups[1].Value -split ',')) {
            $t = $token.Trim().Trim("'").Trim()
            if ($t -match '^\d{1,6}$') { $t = $t.PadLeft(6, '0') }
            $set += $t
        }
        foreach ($v in $vals) { if ($set -contains $v) { return $true } }
        return $false
    }

    # ③ 等值（排除 >= / <= 被误判为等值；等号后的引号可有可无、空格可有可无）
    if ($WhereClause -notmatch '[<>]') {
        $m = [regex]::Match($WhereClause, '=\s*''?(?<v>[^''\s]+)''?')
        if ($m.Success) {
            $t = $m.Groups['v'].Value.Trim("'")
            if ($t -match '^\d{1,6}$') { $t = $t.PadLeft(6, '0') }
            return ($vals -contains $t)
        }
    }

    # ④ 范围比较（>= > <= < 任意组合，And 连接）
    $conds = [regex]::Matches($WhereClause, '(>=|<=|>|<)\s*(\d+(?:\.\d+)?)')
    if ($conds.Count -gt 0) {
        foreach ($v in $vals) {
            $n = 0.0
            if (-not [double]::TryParse($v, [ref]$n)) { continue }
            $ok = $true
            foreach ($c in $conds) {
                $op = $c.Groups[1].Value
                $b  = [double]$c.Groups[2].Value
                if ($op -eq '>=' -and -not ($n -ge $b)) { $ok = $false }
                if ($op -eq '>'  -and -not ($n -gt $b)) { $ok = $false }
                if ($op -eq '<=' -and -not ($n -le $b)) { $ok = $false }
                if ($op -eq '<'  -and -not ($n -lt $b)) { $ok = $false }
            }
            if ($ok) { return $true }
        }
        return $false
    }

    return $false   # 无法解析 → 不匹配，需人工复核
}
```

用法：`Test-WhereClauseMatch -WhereClause $def.whereClause -ActualValues $dataUniqueValues`

**自检用例（贴上函数后先跑这三条，必须全为 True）：**

```powershell
Test-WhereClauseMatch -WhereClause "GB IN (420101, 420102, 430200)"  -ActualValues @("420101")   # True（无引号 IN）
Test-WhereClauseMatch -WhereClause "GB >= 210000 And GB < 260000"    -ActualValues @("210101")   # True（范围）
Test-WhereClauseMatch -WhereClause "TYPE IN ('030701','090101')"     -ActualValues @("30701")    # True（补0后命中）
```

> ⚠️ **特例**：`立交桥.json` 的 `whereClause` 是 `TYPE ='140306'`（**不为空**，按 ③ 处理）；它真正的特殊性在于 `minimumScale`/`maximumScale` **都是 null** → 传 `set_label_class` 时须按 `minScale=0 / maxScale=0`（=不限制）处理，不得直接传 null。全文空 whereClause 的情形以实际文件为准，**不要凭"某个文件是特例"的记忆跳过解析**。

**向用户展示匹配结果：**

```markdown
标注文件匹配结果（基于数据全量 TYPE 唯一值，含无符号类）：

- 匹配 N 个：文件1, 文件2, ...
- 跳过 M 个：文件A, 文件B, ...
- 总计：以标注目录实际文件数为准（POI=19 / 公路=24 / 水系线=2 / 水系面=2）
```

> **注意**：此步骤只需要获取文件列表、读取 CIM 结构和匹配 whereClause，不需要立即配置到图层。**匹配完成并确认后**，才进入 Step 3。

---

**Step 2b — ⚠️ textSymbol 预验证（强制）**

> ⛔ **已犯错误记录（2026-07-28）**：AI 在配置9个标注类时，所有类的 `cim` 参数中使用了相同的 `textSymbol` 模板（字号和颜色均未按 JSON 逐类区分），导致各标注类的字体大小和颜色与电子地图标准不一致。**根因：构造 cim 前未逐类提取并验证 textSymbol 的 `height`（字号）和 `color` 值。**

**在构造每个类的 cim 参数并调用 `layer.set_label_class` 之前，必须先执行以下验证：**

**步骤 A — 用 shell 提取每个匹配 JSON 文件的 textSymbol 关键字段：**

```powershell
$basePath = "{资源路径}/"
$files = @("文件1", "文件2", ...)   # ← 仅限 Step 2 中匹配的文件

foreach ($file in $files) {
    $content = Get-Content -Path "${basePath}${file}.json" -Raw -Encoding UTF8
    $json = $content | ConvertFrom-Json
    $ts = $json.textSymbol.symbol
    $c = $ts.symbol.symbolLayers[0].color.values
    Write-Host ("{0}: height(字号)={1}, color=RGB({2},{3},{4}), haloSize={5}" -f $file, $ts.height, $c[0], $c[1], $c[2], $ts.haloSize)
}
```

**步骤 B — 逐类检查输出结果，确认每个类的 height（字号）和 color 值各不相同（而非所有类相同），且与 JSON 文件内容一致。**

**步骤 C — 只有验证通过后，才允许进入 Step 3 构造 cim 参数。如果发现所有类的 textSymbol 值雷同（如 height、color 完全一样），必须排查原因，不得直接使用统一模板。**

> **重要**：此验证步骤是批量配置多个标注类的关键保障。标注 JSON 本体实测 1.2~3.7KB/个（均 1.9KB），而构造出的完整 cim 参数还会更大（含转义），AI 在手工构造时容易复制同一模板而未逐类更新 textSymbol。通过 shell 预先提取并输出 height（字号）+ color，可确保每类的文字样式来自各自的 JSON 文件。注意 CIM 的字号字段是 `height`，**没有 `fontSize`**。

---

**Step 3 — 使用 layer.set_label_class 配置标注（仅对匹配的文件）**

> ⚠️ **默认完整样式原则**：必须默认使用**完整 CIM 定义**（cim 参数），从JSON文件**原样提取**以下字段放入cim：textSymbol + maplexLabelPlacementProperties（完整子字段，禁止精简）+ standardLabelPlacementProperties（完整子字段）+ featuresToLabel + useCodedValue。仅当完整 CIM 定义传入导致错误且**经用户确认**后，才可降级为基础参数。

对**匹配的文件**逐一使用 `layer.set_label_class` 配置：

> ⛔ **参数取值三条硬规则**：
> 1. `minScale`/`maxScale` 从 JSON 的 `minimumScale`/`maximumScale` **程序化读取**（规则8）；**值为 null 时传 `0`**（=该侧不限制）——实例：`立交桥.json` 的 minimumScale/maximumScale **都是 null**，直接传 null 会失败。
> 2. `whereClause` 传**单行**字符串（把 JSON 里的换行合并掉），不要带 `\n`。
> 3. `cim` 里**不得**再出现 `expression`/`whereClause`/`minimumScale`/`maximumScale`/`priority`/`visibility`/`name`（这些走简单参数）。

**首次设置（replaceAll=true）：**

```
工具：layer.set_label_class
参数：{
  "layerName": "目标图层名",
  "replaceAll": true,
  "classes": [{
    "cim": "{完整CIMLabelClass JSON字符串}",
    "expression": "{标注表达式}",
    "engine": "Python",
    "whereClause": "{WHERE条件}",
    "minScale": "{JSON minimumScale，null→0}",
    "maxScale": "{JSON maximumScale，null→0}",
    "name": "类名称",
    "priority": 优先级,
    "visible": true
  }]
}
```

**逐个追加剩余匹配的标注类（replaceAll=false，默认）：**

后续每个标注类单独调用一次，用 replaceAll=false（默认值）追加。每次只传一个类，禁止用 replaceAll=true 追加，否则会覆盖已有类。

**Step 4 — 验证结果（全量自动化验证）**

标注类配置完成后，使用 shell 脚本逐文件读取 JSON 标准定义，并与 layer.get_labels 返回的图层标注类进行**全量属性比对**。

**4a — 获取图层标注类状态**

```json
工具：layer.get_labels
参数：{ "layerName": "目标图层名" }
```

**4b0 — expression 转义与字段名专项验证（强制，2026-08-12 踩坑）**

配置含 Python 表达式的标注类后，除属性比对外还必须：
1. **核对换行转义**：`layer.get_labels` 返回的 expression 中，`return [X][:mid] + '\n' + ...` 必须是**反斜杠+n**（JSON 中显示 `\n`）。若变成真正的换行符（JSON 中显示 `
` 且 Python 源码跨行），则表达式语法错误、标注静默失败。
2. **核对字段名**：expression 中所有 `[字段名]` 必须存在于 `layer.get_fields` 返回的字段列表（注意数据可能用 `area_name` 而非 `NAME`）。
3. 任一不通过 → 重配该标注类（expression 中 `'\n'` 写为 `'\\n'`），不得视为完成。

**4b — 使用 shell 脚本全量自动化验证**

> ⚠️ **【修正】** 原版脚本硬编码了"公路_线/标注"目录与"24个"（复制残留），现已参数化。`{标注目录实际路径}` 须替换为目标图层对应的标注目录（POI→地名地址与兴趣点/标注，公路→公路_线/标注，水系线→水系_线/标注，水系面→水系_面/标注）。

> ⚠️ **【修正 2026-11-05 — 原脚本是"假验证"，务必用本版】** 原版把 `expected` 和 `actual` **都取自 `$actualLabels`**（同一对象），`$standardDefs` 只用于查类名是否存在 → 7 项属性比对**恒等**，脚本永远打印"✅ 通过"。本版要求：**expected 只从标准 JSON 取，actual 只从工具返回取**，并把 actual 落盘为 JSON 再由脚本读取（禁止手工抄写，规则8）。

> 📌 标注 JSON 读取统一用 `-Encoding UTF8`（PowerShell 会自动跳过 BOM）；若改用 Python 读取，必须 `encoding='utf-8-sig'`——本目录下公路/水系共 **28 个标注 JSON 带 UTF-8 BOM**。

```powershell
# ===== 全量自动化验证脚本（修正版）=====
# 读取标注目录下所有 JSON 文件（⚠️ 目录路径按目标图层替换）
$dir = "{标注目录实际路径}"   # 例如：resources/电子地图标准CIM定义/公路_线/标注

# actual 侧：由 layer.get_labels 的返回**原样落盘**为 UTF-8 JSON（字段名 Name/Expression/ExpressionEngine/WhereClause/MinScale/MaxScale/Priority/Visible）
$actualJsonPath = "{labels_actual.json 路径}"

# ---- 1. 标准定义（key = 标注类 name）----
$standardDefs = @{}
foreach ($file in (Get-ChildItem -Path $dir -Filter "*.json")) {
    $def = Get-Content $file.FullName -Raw -Encoding UTF8 | ConvertFrom-Json
    $mn = 0; if ($null -ne $def.minimumScale) { $mn = [double]$def.minimumScale }
    $mx = 0; if ($null -ne $def.maximumScale) { $mx = [double]$def.maximumScale }
    $standardDefs[[string]$def.name] = [pscustomobject]@{
        expression       = [string]$def.expression
        expressionEngine = [string]$def.expressionEngine
        whereClause      = [string]$def.whereClause
        minScale         = $mn          # null → 0（=不限制），与 set_label_class 的取值口径一致
        maxScale         = $mx
        priority         = [int]$def.priority
        visibility       = [bool]$def.visibility
    }
}

# ---- 2. 实际值（禁止手抄：直接读工具返回落盘文件）----
$actualLabels = Get-Content $actualJsonPath -Raw -Encoding UTF8 | ConvertFrom-Json

# ---- 3. 本次应配置的文件名清单（来自 Step 2 的匹配结果，只写文件名，不含任何属性值）----
$matchedNames = @("文件1", "文件2")   # ← 替换为 Step 2 输出的匹配文件名（不含 .json）

# ---- 4. 逐类比对 ----
$errors = @(); $total = 0; $pass = 0
$seen = @()

foreach ($label in $actualLabels) {
    $name = [string]$label.Name
    $seen += $name
    if (-not $standardDefs.ContainsKey($name)) {
        $errors += "❌ 多出的标注类（标准 JSON 中无同名文件）: $name"
        continue
    }
    $std = $standardDefs[$name]

    $amn = 0; if ($null -ne $label.MinScale) { $amn = [double]$label.MinScale }
    $amx = 0; if ($null -ne $label.MaxScale) { $amx = [double]$label.MaxScale }

    $props = @(
        @{prop="expression";       std=$std.expression;       act=[string]$label.Expression},
        @{prop="expressionEngine"; std=$std.expressionEngine; act=[string]$label.ExpressionEngine},
        @{prop="whereClause";      std=$std.whereClause;      act=[string]$label.WhereClause},
        @{prop="minScale";         std=$std.minScale;         act=$amn},
        @{prop="maxScale";         std=$std.maxScale;         act=$amx},
        @{prop="priority";         std=$std.priority;         act=[int]$label.Priority},
        @{prop="visibility";       std=$std.visibility;       act=[bool]$label.Visible}
    )

    foreach ($p in $props) {
        $total++
        $eq = $false
        if ($p.std -is [double] -or $p.act -is [double]) {
            $eq = ([math]::Abs([double]$p.std - [double]$p.act) -lt 0.01)   # 浮点容差
        } else {
            $eq = ([string]$p.std -eq [string]$p.act)
        }
        if ($eq) { $pass++ } else { $errors += "❌ $name.$($p.prop): 标准=$($p.std) 实际=$($p.act)" }
    }
}

# ---- 5. 反向检查：应配置但没配的（含"无符号类"漏配）----
foreach ($n in $matchedNames) {
    if ($seen -notcontains $n) { $errors += "❌ 漏配标注类: $n" }
}

Write-Host "===== 标注配置验证报告 ====="
Write-Host "总属性检查: $total | 通过: $pass | 失败项: $($errors.Count)"
if ($errors.Count -gt 0) {
    $errors | ForEach-Object { Write-Host $_ }
    Write-Host "❌ 验证未通过！需回退修正。"
} else {
    Write-Host "✅ 全量验证通过：$($actualLabels.Count) 个标注类的 7 项属性与标准 JSON 逐项一致，且匹配清单无漏配。"
}
```

> 📌 **为什么必须落盘**：`layer.get_labels` 的返回是结构化数据，直接让 AI 抄进 `$actualLabels` 等于把"实际值"和"标准值"都从同一个来源手工转录，验证就退化成自证（这正是原脚本失效的根源）。落盘后由脚本比对，AI 只负责给路径。

**验证清单（逐项勾选）：**

| 序号 | 检查项 | 检查方法 | 通过条件 |
|:---:|:-------|:--------|:--------|
| 1 | 标注类总数 | 统计 layer.get_labels 返回的类数量 | 等于**匹配的文件个数**（非目录全部文件数） |
| 2 | 类名称（name） | 逐类比对 | 与 JSON 文件 name 一致 |
| 3 | 标注表达式（expression） | 逐类比对 | 与 JSON 文件 expression 一致 |
| 4 | 表达式引擎（expressionEngine） | 逐类比对 | 与 JSON 文件 expressionEngine 一致 |
| 5 | 过滤条件（whereClause） | 逐类比对 | 与 JSON 文件 whereClause 一致 |
| 6 | 最小比例尺（minScale） | 逐类比对 | 与 JSON 文件 minimumScale 一致（**null 按 0 计**） |
| 7 | 最大比例尺（maxScale） | 逐类比对 | 与 JSON 文件 maximumScale 一致（**null 按 0 计**） |
| 8 | 优先级（priority） | 逐类比对 | 与 JSON 文件 priority 一致 |
| 9 | 可见性（visibility） | 逐类比对 | 均为 true |
| 10 | 无遗漏类 | 检查匹配的 JSON 文件是否全部配置 | 所有匹配文件均对应一个标注类 |
| 11 | 无符号类标注覆盖 | 逐一核对数据全量 TYPE（含无符号类）是否有对应标注类 | 无符号但有数据的 TYPE，只要电子地图标准存在对应标注类，必须已配置（不符号化但需标注） |

> ⚠️ **注意**：layer.get_labels 不返回 textSymbol 内部属性（字体、字号、颜色、光晕等），因此无法直接通过工具验证 textSymbol 属性。但可通过以下方式间接确认：
> - ✅ layer.set_label_class 调用返回成功（无报错），说明 cim 已正确写入
> - ✅ 每个类使用独立的 cim（从各自 JSON 文件提取），height（字号）和 color 已通过 Step 2b 预验证
> - ✅ 如需直接验证 → 在 GeoScene Pro 中打开图层属性 → 标注 → 符号，查看具体文字样式

> 使用的工具清单与注意事项：`layer.get_renderer`（取唯一值）、`layer.set_label_class`（配置标注）、`layer.get_labels`（验证）、`shell`（读 JSON/验证）、`ask`（确认）；注意事项同 Part 10.4.2 的通用规则（UTF-8 读取、先查后改、修改需确认），另见 10.5 正文强制规则（whereClause 匹配、cim 原样提取、textSymbol 预验证）。

---

### 10.5.1 公路线图层标注配置实战示例

本小节记录了公路线图层（lrdl）标注配置的完整实战流程，可作为 Part 10.5 通用工作流在公路线场景下的具体执行参考。

**适用场景：**
- 公路线图层（lrdl），已使用 UniqueValue 渲染器按 GB 字段分类（标准符号库定义 **19 类**，见 10.7.3；本次数据出现 15 个 GB 唯一值）
- 资源目录存在 公路_线/标注/ 下的 JSON 标注定义文件（24个文件）
- 需要为道路配置 NAME 名称标注和 RN 编号标注，按比例尺分级显示

**本次数据中的 15 个 GB 唯一值（注意：公路线标准全集为 19 类，见 10.7.3；这里只是该数据实际出现的值）：**

| GB值 | 道路类型 | 色系 |
|:----:|:--------:|:----:|
| 420101 | 建成国道 | 🟠 橙色 |
| 420102 | 建筑中国道 | 🟠 橙色 |
| 420201 | 建成省道 | 🟡 黄色 |
| 420202 | 建筑中省道 | 🟡 黄色 |
| 420301 | 建成县道 | 🟢 黄绿 |
| 420302 | 建设中县道 | 🟢 黄绿 |
| 420400 | 乡道 | ⚪ 白灰 |
| 420800 | 村道 | ⚪ 白灰 |
| 420901 | 建成高速 | 🟣 紫色 |
| 430200 | 快速路 | 🟠 橙色 |
| 430501 | 街道-主干道 | 🟢 黄绿 |
| 430502 | 街道-次干道 | ⚪ 白灰 |
| 440100 | 机耕路（大路） | ⚪ 白灰 |
| 440200 | 乡村路 | ⚪ 白灰 |
| 440300 | 小路 | ⚪ 白灰 |

**24 个标注 JSON 文件匹配结果：**

| 文件类别 | 文件数 | whereClause | 匹配结果 |
|:---------|:-----:|:------------|:--------:|
| 城市快速路、国道名称L11~L18 | 4个 | GB IN (420101, 420102, 430200) | ✅ 匹配 |
| 城市快速路、国道编号L11-L18 | 1个 | GB IN (420101, 420102, 430200) | ✅ 匹配 |
| 省道名称L12~L18 | 4个 | GB IN (420201, 420202) | ✅ 匹配 |
| 省道编号L11-L18 | 1个 | GB IN (420201, 420202) | ✅ 匹配 |
| 高速公路名称L10~L18 | 5个 | GB IN (420901, 420902) | ✅ 匹配（420901 在数据中） |
| 高速公路编号L11-L18 | 1个 | GB IN (420901, 420902) | ✅ 匹配 |
| 县道名称L13~L18 | 3个 | GB = 420301 | ✅ 匹配 |
| 乡镇村道名称L14~L18 | 3个 | GB = 420400 | ✅ 匹配 |
| 街道主干道名称L16~L18 | 2个 | GB = 430501 | ✅ 匹配 |

**执行流程：**

> ⚠️ **【强制规则 — 标注表达式：字段名匹配 + 换行转义（2026-08-12 踩坑）】**
> 1. **字段名必须与数据实际字段一致**：标注 JSON 的 expression 默认用 `[NAME]`，但 POI/地名数据字段可能是 `area_name`（如中国城镇以 area_name 标注为主，数据无 NAME 字段）。配置前必须用 `layer.get_fields` 核对 expression 引用的字段是否真实存在；不存在则整体替换为实际字段名（含 Python 函数体内全部 `[NAME]`）。
> 2. **Python 换行转义必须保留**：标注 JSON 的 expression 里，Python 源码中的换行由「反斜杠 + n」两个字符表示。传给 `layer.set_label_class` 的 JSON 参数时必须保持为**两个反斜杠**（写作 `'\\n'`），这样 JSON 解析后 Python 源码里仍是「反斜杠 + n」，换行正常；若降级为**一个反斜杠**（`'\n'`），JSON 会把它还原为**真正的换行符**，Python 源码随即变成跨行字符串 → SyntaxError → 标注引擎**静默失败、标注不显示**（execute 成功 ≠ 生效）。
> 3. **配置后必须用 get_labels 验证转义**：返回的 expression 中应能看出**反斜杠 + n**；若显示为「引号 + 真实换行 + 引号」，说明转义已被破坏，必须重配。详见踩坑 #17。

**Step 1 — 获取数据全量TYPE唯一值列表（含无符号类）**

```json
工具：layer.get_renderer
参数：{ "layerName": "lrdl" }
```

从返回的 UniqueClasses 中提取每个类的 Values[0]，得到所有 GB 值。

**Step 1b — 按 whereClause 匹配标注文件（强制，不可跳过）**

> ⛔ 同 Part 10.5 通用规则：必须逐一检查每个标注 JSON 文件的 `whereClause`，仅配置与数据实际 GB 值匹配的文件。不得直接配置全部 24 个文件。

```
匹配逻辑：
1. 从 Step 1 数据全量TYPE唯一值列表提取所有实际 GB 值
2. 读取 公路_线/标注/ 下每个 JSON 文件的 whereClause
3. 用 10.5 Step 2 的 Test-WhereClauseMatch（四态解析）判断是否适用
   - ⚠️ 公路的 whereClause 是「无引号数字 IN 列表」（如 `GB IN (420101, 420102, 430200)`），
     按"提取单引号内的值"去解析会得到空集合 → 24 个类全被判不匹配
   - ✅ 有匹配 → 该文件适用，后续配置为标注类
   - ❌ 无匹配 → 该文件不适用于本数据，跳过
```

匹配结果示例见上表（24 个文件中实际匹配数取决于数据中的 GB 值）。

**Step 2 — 预验证标注文本样式**

验证要点：
- ✅ 每个文件的 height（字号）和 color 各不相同（非统一模板）
- ✅ 颜色值与道路等级匹配（如国道橙色字、高速紫色字、乡镇道深灰字）
- ✅ 编号类使用 Arial 字体，名称类使用 SimHei 字体

**Step 3 — 使用 layer.set_label_class 配置标注**

**首次设置（replaceAll=true）：**

```json
工具：layer.set_label_class
参数：{
  "layerName": "lrdl",
  "replaceAll": true,
  "classes": [{
    "cim": "{\"featuresToLabel\":\"AllVisibleFeatures\",\"textSymbol\":{...},\"maplexLabelPlacementProperties\":{...},\"standardLabelPlacementProperties\":{...},\"useCodedValue\":true}",
    "expression": "[Name]",
    "engine": "Python",
    "whereClause": "GB IN (420101, 420102, 430200)",
    "minScale": 288895.85,
    "maxScale": 144447.93,
    "name": "城市快速路、国道名称L11",
    "priority": 8,
    "visible": true
  }]
}
```

**逐个追加剩余标注类（replaceAll=false，默认）：**

后续每个标注类单独调用一次，每次只传一个类，用 replaceAll=false（默认值）追加：

```json
工具：layer.set_label_class
参数：{
  "layerName": "lrdl",
  "replaceAll": false,
  "classes": [{
    "cim": "{第2个文件的cim}",
    "expression": "[Name]",
    "engine": "Python",
    "whereClause": "GB IN (420101, 420102, 430200)",
    "minScale": 144447.93,
    "maxScale": 36111.98,
    "name": "城市快速路、国道名称L12-L13",
    "priority": 7,
    "visible": true
  }]
}
```

**cim 参数构造规则（同 Part 10.5）：**
- cim 中禁止包含：expression, expressionEngine, name, whereClause, minimumScale, maximumScale, priority, visibility
- cim 必须原样保留：type, featuresToLabel, textSymbol, maplexLabelPlacementProperties（完整子字段）, standardLabelPlacementProperties（完整子字段）, useCodedValue
- 编号类标注的 expression 使用 [RN]（路线编号），名称类使用 [Name] 或 [NAME]（字段名大小写与数据一致）

**24 个标注类的配置顺序建议：**

| 序号 | 类名 | 表达式 | whereClause | 比例尺范围 |
|:---:|:-----|:------:|:-----------|:-----------|
| 1 | 城市快速路、国道名称L11 | [Name] | GB IN (420101,420102,430200) | 288895.85~144447.93 |
| 2 | 城市快速路、国道名称L12-L13 | [Name] | 同上 | 144447.93~36111.98 |
| 3 | 城市快速路、国道名称L14-L16 | [Name] | 同上 | 36111.98~4514 |
| 4 | 城市快速路、国道名称L17-L18 | [Name] | 同上 | 4514~1127 |
| 5 | 城市快速路、国道编号L11-L18 | [RN] | 同上 | 288895.85~1127 |
| 6 | 省道名称L12 | [NAME] | GB IN (420201,420202) | 144447.93~72223.96 |
| 7 | 省道名称L13 | [Name] | 同上 | 72223.96~36111.98 |
| 8 | 省道名称L14 | [Name] | 同上 | 36111.98~18055.99 |
| 9 | 省道名称L15-L18 | [Name] | 同上 | 18055.99~1127 |
| 10 | 省道编号L11-L18 | [RN] | 同上 | 288895.85~1127 |
| 11 | 高速公路名称L10 | [NAME] | GB IN (420901,420902) | 577791.71~288895.85 |
| 12 | 高速公路名称L11 | [Name] | 同上 | 288895.85~144447.93 |
| 13 | 高速公路名称L12-L13 | [Name] | 同上 | 144447.93~36111.98 |
| 14 | 高速公路名称L14-L16 | [Name] | 同上 | 36111.98~4514 |
| 15 | 高速公路名称L17-L18 | [Name] | 同上 | 4514~1127 |
| 16 | 高速公路编号L11-L18 | [RN] | 同上 | 288895.85~1127 |
| 17 | 县道名称L13-L14 | [NAME] | GB = 420301 | 72223.96~18055.99 |
| 18 | 县道名称L15-L16 | [Name] | GB = 420301 | 18055.99~4514 |
| 19 | 县道名称L17-L18 | [Name] | GB = 420301 | 4514~1127 |
| 20 | 乡镇村道名称L14-L15 | [NAME] | GB = 420400 | 36111.98~9028 |
| 21 | 乡镇村道名称L16 | [Name] | GB = 420400 | 9028~4514 |
| 22 | 乡镇村道名称L17-L18 | [Name] | GB = 420400 | 4514~1127 |
| 23 | 街道主干道名称L16 | [Name] | GB = 430501 | 9028~4514 |
| 24 | 街道主干道名称L17-L18 | [Name] | GB = 430501 | 4514~1127 |

**Step 4 — 验证结果**

```json
工具：layer.get_labels
参数：{ "layerName": "lrdl" }
```

验证清单：
- ✅ 标注类总数 = 匹配的文件数（非目录全部文件数，仅 Step 1b 中 whereClause 匹配成功的文件）
- ✅ 每个类的 name 与 JSON 文件 name 一致
- ✅ 每个类的 expression 与 JSON 文件 expression 一致
- ✅ 每个类的 whereClause 与 JSON 文件 whereClause 一致
- ✅ 每个类的 minScale/maxScale 与 JSON 文件 minimumScale/maximumScale 一致
- ✅ 每个类的 priority 与 JSON 文件 priority 一致
- ✅ 无遗漏（所有匹配的文件均已配置）

**注意事项（公路线特有）：**
1. 公路线标注类中，**名称类**（如"城市快速路、国道名称"）使用 [Name] 或 [NAME] 表达式，**编号类**（如"城市快速路、国道编号"）使用 [RN] 表达式
2. 比例尺范围：L10（最粗略）~ L18（最精细），L10 的 minScale 最大（577791.71），L18 的 maxScale 最小（1127）
3. 编号类标注使用 Arial 字体 + 带底色的 callout（气泡框），名称类使用 SimHei 字体 + 光晕（halo）
4. 编号类标注的 maplex 放置方法为 CenteredHorizontalOnLine，名称类为 CenteredCurvedOnLine
5. 名称类标注支持多级比例尺名称（如 L14-L16 表示该标注在 L14~L16 层级可见）
6. 注意 expression 字段名大小写：JSON 中可能使用 [Name] 或 [NAME]，需与数据实际字段名一致

---

