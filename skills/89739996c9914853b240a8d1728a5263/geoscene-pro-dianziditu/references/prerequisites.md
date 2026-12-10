# Prerequisites — 环境依赖与资源结构

> 使用本技能生成的制图文件，需要用户环境中具备以下前提条件，否则符号可能显示为乱码、缺失或与预想效果不一致。

---

## 必要环境依赖

1. **矢量地图符号库（.stylx）** — 用户工程文件中必须包含电子地图矢量符号库文件，例如 `电子地图制图符号库.stylx`。
2. **专用字体文件** — 字体必须对 **GeoScene Pro 运行账户可见**（默认系统级安装，见 environment-detection.md §检测1 门禁）：
   - `Public_V3.1.ttf` — POI兴趣点图标字体（CIMCharacterMarker使用，字符索引映射各类POI图标）
   - `Public_V2.0.ttf` — POI兴趣点图标字体（旧版历史兼容）；⚠️ **家族名同为 `Public`，默认不安装**：与 V3.1 同装会产生家族冲突，且缺 60350~60400 段等 21 个字符索引（对应图标显示空白）
   - `左斜体.ttf` — 地名/水系注记斜体字体（**同一文件声明两个本地化家族名：`weihd`(en) 与 `左斜体`(zh)**；⚠️ 水系线/水系面共 4 个标注 JSON 的 `textSymbol.fontFamilyName` 写的是 **`weihd`**，因此验收时两个名字都要认）
   - `SimHei`（黑体）/ `Arial` — **系统字体，不在本包内**：47 个标注 JSON 中 **40 个用 `SimHei`**（POI 全部 19 个标注类 + 公路 21 个名称类）、**3 个公路编号类用 `Arial`**、4 个水系标注用 `weihd`。缺失时标注**不报错、静默回退默认字体**，字形与标准不一致 → 交付前在 Pro 中目视确认一次字形即可，不进检测1 的阻断门禁。

> ⚠️ **排障提示（升级为门禁）**：如果最终制图效果与预想不一致，或出现符号乱码、问号、空白等情况，请优先排查以上两个方面。
> ⛔ **字体可见性是制图门禁**：检测1 未 PASS 不得进入 Part 10。安装后必须通过「家族可见性 / 字符覆盖 / 家族唯一性」三道验收；跨账户或新装场景还需用户重启 Pro 并目视确认。详见 environment-detection.md §检测1、lessons-learned.md #22。

---

## 字体安装位置规则（⛔ 强制）

| 场景 | 允许的安装位置 | 禁止 |
|:---|:---|:---|
| 执行账户 == Pro 运行账户 | 用户级 或 系统级 | — |
| **执行账户 ≠ Pro 运行账户**（如 AI 服务以 `nt authority\system` 运行、Pro 以登录用户运行） | **仅系统级**：`C:\Windows\Fonts` + HKLM 字体键 + `AddFontResourceW` + 广播 `WM_FONTCHANGE` | ⛔ 用户级安装（`C:\Users\<执行账户>\...` + HKCU）——Pro 完全看不到 |
| 无法确定账户 | 一律系统级 | 用户级 |

> 判定方法：`Get-CimInstance Win32_Process -Filter "Name='GeoScenePro.exe'"` → `GetOwner`，与 `[System.Environment]::UserName` 比对（见 `environment-detection.md` §1.1）。

---

## 资源定位（唯一权威规则）

**所有资源路径一律以 skill 根目录为基准，使用固定相对路径。**

| 资源 | 固定相对路径 |
|:---|:---|
| 矢量符号库 | `resources/符号库/电子地图制图符号库.stylx` |
| 字体 | `resources/fonts/Public_V3.1.ttf`（必装）、`resources/fonts/左斜体.ttf`（必装）、`resources/fonts/Public_V2.0.ttf`（**默认不装**，仅历史数据兼容时用） |
| 标准 CIM 定义 | `resources/电子地图标准CIM定义/<要素目录>/符号渲染/…`、`…/标注/…` |

**执行规则：**

1. 读取前用 `Test-Path`（PowerShell）做一次**存在性校验**：`Test-Path "<skillRoot>/resources/电子地图标准CIM定义/公路_线/符号渲染/gb_alternatesymbols.json"`。
2. 校验失败 → 直接报"资源缺失"并**停止**，提示用户检查 skill 包完整性。**禁止**用 `Get-ChildItem -Recurse | Select-Object -First 1` 之类的递归兜底搜索（命中结果取决于文件系统遍历顺序，不确定）。
3. **版本历史目录不放在 skill 根目录内**（应放在 skill 之外的上一级）。因此**不需要**任何"排除 `.versions`"的补充规则；若看到此类历史遗留说明，一律忽略。
4. 各分章表格里的"标准 JSON 路径"列均为此相对路径，直接拼接使用。
5. **读取编码（实测）**：`resources/电子地图标准CIM定义/` 下 247 个 JSON 中有 **28 个带 UTF-8 BOM**（公路 24 个标注 + 水系线 2 + 水系面 2）。
   - PowerShell：`Get-Content -Raw -Encoding UTF8` 会自动跳过 BOM ✅
   - Python：**必须 `encoding='utf-8-sig'`**；用 `encoding='utf-8'` 会抛 `JSONDecodeError: Unexpected UTF-8 BOM` ❌

> 📌 该规则是 2026-10 审查后确立的，替代了此前散落在 6 个文件里的 15 处"递归搜索 + 排除 .versions"补丁。相关踩坑记录见 `references/lessons-learned.md` #7。

---

## 技能内置字体资源

Skill 资源目录 `resources/fonts/` 包含三个必需的字体文件：

| 字体文件 | 大小 | 用途 |
|---------|------|------|
| `Public_V3.1.ttf` | 142 KB | POI兴趣点图标字体 |
| `Public_V2.0.ttf` | 128208 B | POI兴趣点图标字体（旧版兼容）；⚠️ 与 V3.1 **家族名相同（Public）**，默认不装 |
| `左斜体.ttf` | 10.1 MB | 地名注记斜体字体 |

---

## 电子地图标准 CIM 定义（按 GB 编码）

Skill 资源目录 `resources/电子地图标准CIM定义/` 包含各电子地图要素图层按 GB（国标）编码预定义的 CIM 符号与标注 JSON 文件。

**目录结构：**
```
resources/电子地图标准CIM定义/
├── 地名地址与兴趣点/       ← POI 兴趣点
│   ├── 符号渲染/            ← CIM 符号 JSON（191 个 TYPE 类）
│   │   ├── TYPE_010100_中餐厅.json
│   │   ├── TYPE_020201_加油站.json
│   │   └── ...（共 191 个）
│   ├── 显示级别/            ← 比例尺分级标准
│   │   └── symbol_scales.json（191 条）
│   └── 标注/                ← 标注标准（19 个标注类 JSON）
├── 公路_线/
│   ├── 符号渲染/gb_alternatesymbols.json
│   └── 标注/（24 个标注类 JSON）
├── 铁路_线/符号渲染/symbols.json
├── 水系_线/符号渲染/symbols.json + 标注/（2 个）
├── 水系_面/符号渲染/symbols.json + 标注/（2 个）
├── 境界线/符号渲染/jj_alternatesymbols.json
├── 居民地_面/符号渲染/jmd_alternatesymbols.json
├── 绿地_面/符号渲染/symbols.json
└── 行政区划_面/符号渲染/symbols.json
```

## JSON 文件格式（以 POI 符号为例）

```json
{
    "TYPE": "010100",
    "label": "中餐厅",
    "symbol": {
        "type": "CIMPointSymbol",
        "symbolLayers": [{
            "type": "CIMCharacterMarker",
            "characterIndex": 60351,
            "fontFamilyName": "Public",
            "size": 9,
            "colorLocked": true,
            "symbol": {
                "type": "CIMPolygonSymbol",
                "symbolLayers": [{
                    "type": "CIMSolidFill",
                    "color": { "values": [102, 102, 102, 100] }
                }]
            }
        }]
    },
    "minScale": 18055.99,
    "maxScale": 1127
}
```

**字段说明：**

| 字段 | 类型 | 说明 |
|------|------|------|
| `TYPE` | string | 国标编码 |
| `label` | string | 中文名称 |
| `symbol` | object | CIM 符号定义 |
| `minScale` | number | 可见范围的**拉远极限**：分母大于此值（缩得更远）时隐藏 |
| `maxScale` | number | 可见范围的**拉近极限**：分母小于此值（放得更大）时隐藏 |

---

## TYPE 编码补0匹配规则

图层中 TYPE 字段值可能存在不足6位的情况，需要前缀补0到6位后再与 JSON 符号文件名进行匹配。

```
图层TYPE值 "61502"  → 补0到6位 → "061502"  → 匹配 TYPE_061502_公墓.json
图层TYPE值 "70102"  → 补0到6位 → "070102"  → 匹配 TYPE_070102_三级甲等医院.json
图层TYPE值 "110101" → 已是6位 → "110101"  → 匹配 TYPE_110101_博物馆.json
```

---

## 资源来源与许可（发布/分发前必读）

| 资源 | 说明 | 待确认事项 |
|:---|:---|:---|
| `resources/fonts/Public_V3.1.ttf`、`Public_V2.0.ttf` | POI 图标字体 | 再分发授权 |
| `resources/fonts/左斜体.ttf`（10.1 MB） | 地名注记斜体 | 再分发授权；体积占整个 skill 约 **85%**（10.6MB / 12.5MB，实测） |
| `resources/符号库/电子地图制图符号库.stylx`（1 MB） | 电子地图矢量符号库 | 再分发授权 |
| `resources/电子地图标准CIM定义/**` | 按 GB 编码预定义的符号/标注 JSON | 标准来源与引用方式 |

> ⚠️ 上述资源的**再分发授权尚未在包内声明**。对外分发本 skill 前，请补充 `LICENSE` 或来源说明；若授权不允许随包分发，应改为"按需下载 + 校验哈希"的方式获取字体与符号库。

