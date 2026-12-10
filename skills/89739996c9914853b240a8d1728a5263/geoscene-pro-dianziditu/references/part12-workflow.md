# Part 12 图片风格匹配制图工作流（深色主题/参考图片配色）

> 主文件仅保留概览与指针；本文件为 Part 12 的完整详细流程、脚本模板与经验记录。

## 12.1 适用场景与触发词

- 用户上传/描述一张参考图，要求把当前地图做成同样风格（深色系、浅色系、特定配色）
- 用户要求"提取图片颜色"、"生成配色匹配方案"、"整体换主题"
- 用户要求**批量/整体改色**（多图层或多类，含备选符号图层）
- 属于 Part 11 修改流程的**批量改色场景**，但**不得按 Part 11 逐类 update_symbol 执行**，必须走下方 12.3 优化流程

## 12.2 耗时复盘（实测，必须吸取）

| 错误做法 | 后果 | 优化做法 |
|:---|:---|:---|
| 公路 lrdl 15 类逐类 `update_symbol`（color 参数） | 15次×0.5~1s 且**只改主符号、备选符号(alternateSymbols)没改**，缩小比例尺颜色还原，必须补做 lyrx 一轮 → 耗时翻倍 | UniqueValue+备选图层改色**一律走 lyrx 三件套**，一次覆盖主符号+全部备选符号 |
| 境界线 ABOULN 4 类逐类 `update_symbol` | 备选符号没改，补做 lyrx 一轮 | 同上 |
| POI 标注用 `set_label_class` 传完整大 cim | cim JSON 过大导致 **SyntaxError 传输失败**，浪费一轮 | 标注颜色（含 callout）**一律走 lyrx 三件套** |
| 初始一次性获取 8 个图层 `get_renderer` | 返回体积大、耗时 | 只 `layer.get_layers` 一次，Simple 图层无需 get_renderer 直接改；仅对 UniqueValue 图层按需 get_renderer/get_symbol |

## 12.3 标准工作流（按此顺序执行，不得跳过）

```
Step 1 — 提取图片颜色：分析参考图各要素（背景/水系/道路/建筑/绿地/注记）Hex/RGB，生成颜色映射表
  ↓
Step 1.5 — 方案确认：将颜色映射表（含各图层→目标色）展示给用户，ask 确认后再执行（规则：修改需确认）
  ↓
Step 2 — 图层梳理：layer.get_layers 获取全部图层，按 几何+字段 判定要素类型（非图层名驱动）
  ↓
Step 3 — 分组处理（按图层特征选最快路径）：
  ├─ Simple / 无备选符号图层（水系线/水系面/绿地/行政区划）→ layer.update_symbol 直接改色（可并行）
  ├─ UniqueValue+备选图层（公路/境界线/居民地）→ lyrx 三件套批量改色（见 12.4）
  └─ 标注颜色（含 callout 气泡背景）→ lyrx 三件套改 textSymbol/callout（见 12.4）
  ↓
Step 4 — 验证：get_symbol / get_labels / 导出 lyrx 复核关键图层颜色；Checklist 逐项勾选
```

## 12.4 lyrx 三件套标准流程（核心提速手段，禁止绕过）

```
① layer.export_symbology → 导出 .lyrx（参数：layerName + lyrxPath）
② shell Python 脚本 → 读取 lyrx JSON，批量替换目标颜色（可同时处理 symbolLayers + alternateSymbols + labelClasses.textSymbol + callout），写回
③ layer.import_symbology → 导回（参数：layerName + source + updateSymbology=REPLACE + copyLabels=true）
```

### 脚本模板要点（shell 执行，UTF-8-sig 编码）

- 读取：`json.load(open(path, encoding='utf-8-sig'))`
- 符号遍历：`ld = data['layerDefinitions'][0]` → **遍历 `ld['renderer']['groups']` 的全部 group**，再遍历每组的 `classes`（⛔ 不能只取 `groups[0]`：做过 10.6 同类合并后渲染器会有多个 group，只改第一组会出现"只改了一半"）；每类含 `symbol`（主符号）+ `alternateSymbols`（备选符号，按比例尺），遍历其 `symbolLayers` 中 `CIMSolidStroke`/`CIMSolidFill` 的 `color.values`
- 标注遍历：`data['layerDefinitions'][0]['labelClasses']`，文字色在 `textSymbol.symbol.symbol.symbolLayers[0].color.values`，光晕在 `textSymbol.symbol.haloSymbol`，**气泡背景在 `textSymbol.symbol.callout.backgroundSymbol.symbolLayers`（含填充+描边）**
- 颜色映射按"图层 GB 值 → 目标色"表驱动（规则8：shell 程序化生成，禁手抄）；双层道路内层可用主色的 0.72 倍暗灰
- 写回：`json.dump(data, fp, ensure_ascii=False)`，保持 utf-8-sig

### 禁止与允许

> ⛔ 禁止：对**含备选符号的 UniqueValue 图层**（公路/境界线/居民地）逐类 update_symbol 只改主符号（会造成比例尺切换后颜色还原）；禁止 set_label_class 传大 cim（会 SyntaxError）。
> ✅ Simple 图层（水系线/水系面/绿地/行政区划）用 layer.update_symbol 直接改色是**高效正确**的，无需走 lyrx。
>   📌 Simple 图层**没有分类类**，调用 `update_symbol` 时**不要传 `target`**；若工具要求 target 或报错，改用 `layer.set_renderer { renderer:"Simple", options:{ symbol: 新符号 } }`（与 10.7.1 Step 4 的 Simple 分支等价），不要为此改走 lyrx。
> ⚠️ 铁路 lrrl 是 **UniqueValue(GB) 8 类**（见 10.7.2），**不属于** Simple 图层：它无备选符号，可逐类 `update_symbol` 改色，或与其他图层一起走 lyrx 三件套；不要当作 Simple 图层只改默认符号。

## 12.5 深色暗夜主题标准配色表（可复用模板）

| 要素 | Hex | RGB | 说明 |
|:---|:---|:---|:---|
| 背景/行政区划 | #2B2B2B | (43,43,43) | 全图基调 |
| 水系面/线 | #141414 | (20,20,20) | 比背景更深，镂空切口 |
| 绿地 | #222422 | (34,36,34) | 深灰绿融入背景 |
| 建筑物 | 填充 #1E1E1E / 轮廓 #111111 | (30,30,30)/(17,17,17) | 比背景略深形成暗纹 |
| 高速/快速路/国道 | #4A4A4A | (74,74,74) | 最亮线，可加 #333333 细描边 |
| 省道/县道 | #404040 | (64,64,64) | 中灰 |
| 街道主干道/次干道 | #383838 | (56,56,56) | 深灰细线 |
| 乡道/村道/小路 | #333333 | (51,51,51) | 最暗，隐约可见 |
| 铁路/境界线 | #555555 | (85,85,85) | 灰白虚线 |
| 主要注记文字 | #999999 | (153,153,153) | 清晰可读 |
| 次要注记文字 | #666666 | (102,102,102) | 低调 |
| 注记光晕/编号气泡背景 | #2B2B2B | (43,43,43) | 消除白色晕圈/彩色气泡，融入背景 |

## 12.6 已犯错误记录

| 错误 | 后果 | 教训 |
|:---|:---|:---|
| lrdl 公路 15 类逐类 update_symbol | 15次×~1s + 备选符号没改补做，耗时翻倍 | UniqueValue+备选图层改色一律走 lyrx |
| ABOULN 境界线逐类 update_symbol | 4次 + 备选没改补做 | 同上 |
| POI 标注用 set_label_class 传大 cim | JSON 转义 SyntaxError，浪费一轮 | 标注颜色一律走 lyrx |
| 只改注记文字色漏掉 callout 气泡背景 | 编号标注仍是亮色（橙/黄/紫气泡） | 标注颜色检查必须含 callout.backgroundSymbol |
| 只改水系符号漏掉水系标注 | 水系标注仍是蓝色+白晕 | 修改范围需含 符号+标注 双维度 |
