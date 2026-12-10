# 环境检测 — 完整步骤

> 本文件包含检测0（Pro 智能助理连通性）和检测1（字体安装状态 + **目标应用可见性门禁**）的完整脚本与排障提示。skill.md 中仅保留关键判断逻辑，执行时必须查阅本文件获取详细步骤。

---

## 场景区分

| 场景 | 说明 | 检测0要求 | 检测1要求 |
|:---|:---|:---|:---|
| 场景 A — 需要调用 Pro 内置工具 | Part 10 制图、Part 11 中的工具修改、环境探测 | **强制**，未通过不得继续 | **强制门禁**，未 PASS 不得进入 Part 10（符号/标注渲染类） |
| 场景 B — 仅生成 Python CIM API 代码 | Part 11.1 纯代码生成，用户在 Pro Python 窗口执行 | **降级**：询问用户 Pro 是否就绪，未就绪时允许继续生成代码 | 确认但允许继续（交付时必须提示字体前提） |

> 💡 批量改色（Part 12，仅改颜色不改字体图标）不涉及字体图标渲染，可跳过检测1，仅做检测0；但若同时涉及标注字体（如 `左斜体`），仍需按检测1 执行。

---

## 检测0：GeoScene Pro 智能助理环境检测（最高优先级）

### 0.1 检测方法

使用 Pro 智能助理内置工具 `layer.get_layers` 对当前地图进行一次探测调用，验证 Pro 智能助理是否正常响应。

```
探测调用示例：
工具：layer.get_layers
目的：获取当前地图图层列表（结果不重要，用于验证连通性）
```

### 0.2 结果判断

| 调用结果 | 状态 | 处理方式 |
|---------|------|---------|
| 正常返回图层列表（包括空列表） | ✅ Pro 智能助理已就绪 | 继续进入检测1（字体门禁） |
| 工具未找到（Tool not found） | ❌ 智能助理未加载 | **停止，提示用户**（场景 B 可降级） |
| 连接超时 / 无响应 | ❌ GeoScene Pro 未运行 | **停止，提示用户**（场景 B 可降级） |
| 返回错误（non-zero status） | ❌ 智能助理异常 | **停止，提示用户**（场景 B 可降级） |

### 0.3 Pro 智能助理未就绪时的强制提示（不得跳过）

当环境检测失败时，必须向用户输出以下提示，**并立即停止，不执行任何后续操作**（场景 A）：

> ❌ **GeoScene Pro 智能助理未就绪，无法继续制图操作。**
>
> 请先排查以下问题：
> 1. **GeoScene Pro 是否已打开** — 确认 GeoScene Pro 程序正在运行，并已打开目标工程文件
> 2. **智能助理是否已启用** — 在 GeoScene Pro 中确认智能助理面板已打开且正常连接
> 3. **工程是否已加载** — 确认当前工程中有至少一个地图，且地图中包含待制图的图层
>
> 解决问题后，请重新发送你的制图指令，我将重新检测后继续。

> ⚠️ **关键规则**：场景 A 下，Pro 智能助理未就绪时，不得以任何"离线"或"替代方式"（如生成 Python 脚本等）绕过此前提条件继续操作。**场景 B（仅生成代码）除外。**

---

## 检测1：字体安装状态 + 目标应用可见性（⛔ 门禁）

> ⛔ **门禁性质**：本节不是"提示性检查"，而是**阻断式前置条件**。检测1 未判定为 `PASS` 时，**不得进入 Part 10 的符号化/标注配置步骤**（也不得进入 Part 11 中涉及字体图标的修改）。
> 理由：符号化写入的是 CIM 配置（`fontFamilyName` + `characterIndex`），与字体二进制解耦 —— 字体不可用时符号照样能写完，但**用户看到的是空白/方框**，会形成"配置全对、观感全错"的无效交付。详见 `references/lessons-learned.md` #22。

### 1.0 三条核心原则（先读，避免重犯）

1. **执行账户 ≠ 消费账户**：执行脚本的进程（AI 服务常为 `nt authority\system`）与 GeoScene Pro 的运行账户（如登录用户）**可能不是同一个**。用户级字体只对"安装它的那个用户"可见 → 跨账户安装 = 白装。
2. **「文件 + 注册表存在」≠「安装成功」**：必须通过下文 **步骤5 三道验收**（家族可见性 / 字符覆盖 / 家族唯一性）才算安装成功。
3. **AI 无法自证 Pro UI 已加载字体**：Pro UI 是 WPF，字体集合在进程启动时建立；工具侧对 Pro 进程内字体枚举不可靠（`EnumFontFamiliesExW` 在 Pro 进程内实测返回乱码家族、`pythonnet` 不可用）。因此**跨账户或刚安装的场景，最终以"用户目视确认"作为 PASS 依据**。

必需字体清单（家族名必须与 CIM 中 `fontFamilyName` 一致）：

| 字体文件 | 家族名 | 用途 | 安装策略 |
|:---|:---|:---|:---|
| `Public_V3.1.ttf` | `Public` | POI 图标（CIMCharacterMarker），**覆盖全部 61 个 characterIndex** | ✅ **必装** |
| `左斜体.ttf` | **`weihd`（en）+ `左斜体`（zh）** —— 同一文件声明了两个本地化家族名 | 地名/水系注记斜体；⚠️ **标注 JSON 里 `fontFamilyName` 写的是 `weihd`**（水系线/水系面共 4 个标注 JSON 实测） | ✅ 必装 |
| `Public_V2.0.ttf` | `Public` | 旧版历史数据兼容，**缺 60350~60400 段等 21 个索引** | ⚠️ **默认不装**（与 V3.1 同名冲突，见步骤4） |
| `SimHei` / `Arial` | 系统字体（不在本包内） | 标注正文：**40 个标注类用 SimHei**（POI 19 个 + 公路 21 个名称类）、**3 个公路编号类用 Arial** | ⚠️ **只提示不阻断**：枚举不到时告知用户"标注将回退默认字体"，不停止制图 |

> 📌 覆盖面说明：本门禁只**阻断**字体图标（`Public`）与地名注记（`weihd`）两类"缺了就变空白/乱码"的情况。`SimHei`/`Arial` 缺失只会让标注字形不合格，**不会空白**，因此按提示处理即可，不要为此把流程卡住。

---

### 1.1 步骤1 — 双账户探测（强制前置，禁止跳过）

```powershell
# ① 执行账户（脚本自己是谁）
Write-Host "执行账户: $(whoami)"

# ② Pro 运行账户（字体真正的消费者）
# ⚠️ 进程名不能写死：不同版本/不同产品可能是 GeoScenePro.exe 或 ArcGISPro.exe → 按模糊名匹配
$ps = Get-CimInstance Win32_Process -ErrorAction SilentlyContinue |
      Where-Object { $_.Name -like "*ScenePro*" -or $_.Name -like "*ArcGISPro*" }
foreach ($p in $ps) {
    $o = Invoke-CimMethod -InputObject $p -MethodName GetOwner
    Write-Host ("Pro PID {0} -> {1}\{2} (Session {3})" -f $p.ProcessId, $o.Domain, $o.User, $p.SessionId)
}
```

判定：

| 探测结果 | 结论 |
|:---|:---|
| 未取到 Pro 进程，**但检测0 已 PASS** | 视为「账户无法确定」→ 按 `prerequisites.md` §字体安装位置规则 **一律走系统级安装**（不要用户级），并在交接话术里保留"需用户目视确认"；**不要因此停止流程**（检测0 能通说明 Pro 一定在跑，取不到进程多半只是进程名不匹配） |
| 未取到 Pro 进程，且检测0 也未 PASS | 视为场景 A 失败 → 按检测0 §0.3 停止 |
| 执行账户 == Pro 账户（且非 SYSTEM） | 允许用户级安装 |
| 执行账户 ≠ Pro 账户，或执行账户为 `nt authority\system` | ⛔ **禁止用户级安装，必须走步骤3 系统级安装** |

---

### 1.2 步骤2 — 可见性检测（按 Pro 账户判定，不是按执行账户）

```powershell
$sysFontDir = "C:/Windows/Fonts"
# ⚠️ 必须是步骤1 取到的 Pro 账户名（如 VirtualWin10），不是执行账户
$proUser    = "<Pro 账户名>"
$usrFontDir = "C:/Users/$proUser/AppData/Local/Microsoft/Windows/Fonts"

Write-Host "=== 系统级（全用户可见）==="
Get-ChildItem $sysFontDir -Name -ErrorAction SilentlyContinue | Where-Object { $_ -like "*Public*" -or $_ -like "*斜体*" }
Write-Host "=== Pro 账户用户级 ==="
Get-ChildItem $usrFontDir -Name -ErrorAction SilentlyContinue | Where-Object { $_ -like "*Public*" -or $_ -like "*斜体*" }

Write-Host "=== 注册表 HKLM ==="
$hk = "HKLM:\SOFTWARE\Microsoft\Windows NT\CurrentVersion\Fonts"
(Get-ItemProperty $hk).PSObject.Properties | Where-Object { $_.Name -like "*Public*" -or $_.Name -like "*斜体*" } |
    ForEach-Object { Write-Host ("HKLM: {0} = {1}" -f $_.Name, $_.Value) }
```

> ⚠️ **禁止**用 `C:/Users/$([System.Environment]::UserName)/...` 当作"用户字体目录"做判定 —— 该路径指向执行账户，与 Pro 是否可见无关（本次踩坑的直接原因）。

---

### 1.3 步骤3 — 安装（系统级优先，默认只装 V3.1）

> 前置：步骤1 判定为「账户不一致 / SYSTEM」时**一律系统级安装**；写入前先做可写性预检。

```powershell
# === 可写性预检 ===
try { $t = "C:\Windows\Fonts\__wtest.tmp"; [IO.File]::WriteAllText($t,"x"); Remove-Item $t -Force; Write-Host "系统字体目录: 可写" }
catch { Write-Host ("系统字体目录: 不可写 - " + $_.Exception.Message) }

Add-Type -TypeDefinition @"
using System;
using System.Runtime.InteropServices;
public class FontApi {
    [DllImport("gdi32.dll", CharSet=CharSet.Unicode)] public static extern int AddFontResourceW(string f);
    [DllImport("gdi32.dll", CharSet=CharSet.Unicode)] public static extern bool RemoveFontResourceW(string f);
    [DllImport("user32.dll", CharSet=CharSet.Auto)] public static extern IntPtr SendMessageTimeout(IntPtr h, uint m, IntPtr w, IntPtr l, uint f, uint t, out IntPtr r);
}
"@

$srcDir = "<skillRoot>/resources/fonts"      # 以 skill 根目录为基准，见 prerequisites.md §资源定位
$dstDir = "C:\Windows\Fonts"
$regKey = "HKLM:\SOFTWARE\Microsoft\Windows NT\CurrentVersion\Fonts"

# ⚠️ 默认只装 V3.1 + 左斜体；V2.0 与 V3.1 家族同名，默认不安装（见步骤4）
$map = @(
  @{ File = "Public_V3.1.ttf"; Reg = "Public (TrueType)" },
  @{ File = "左斜体.ttf";      Reg = "左斜体 (TrueType)" }
)

foreach ($m in $map) {
  $src = Join-Path $srcDir $m.File
  $dst = Join-Path $dstDir $m.File
  if (-not (Test-Path $src)) { Write-Host "❌ 源文件缺失: $src"; continue }
  Copy-Item $src $dst -Force
  New-ItemProperty -Path $regKey -Name $m.Reg -Value $m.File -PropertyType String -Force | Out-Null
  $added = [FontApi]::AddFontResourceW($dst)
  Write-Host ("✅ {0} 已复制+注册+AddFontResource({1})" -f $m.File, $added)
}

# 广播字体变更（同会话内部分应用可即时感知，但 Pro（WPF）通常仍需重启）
$HWND_BROADCAST = [IntPtr]0xffff; $res = [IntPtr]::Zero
[void][FontApi]::SendMessageTimeout($HWND_BROADCAST, 0x001D, [IntPtr]::Zero, [IntPtr]::Zero, 2, 1000, [ref]$res)
```

> ⛔ **此时不得输出"字体已安装，可以继续制图"**。安装完成 ≠ 可用，必须继续步骤4、步骤5，并按步骤6 做门禁判定。

---

### 1.4 步骤4 — 同名家族冲突清理（`Public` 家族唯一性）

**问题**：`Public_V3.1.ttf` 与 `Public_V2.0.ttf` 的 `family_name` **都是 `Public`**（实测：两个文件的 nameID 1 与 nameID 4 **都是 "Public"**）。两者同时存在时系统/应用可能命中旧版 V2.0，而 V2.0 **缺 21 个字符索引**（60350~60400 段）→ 对应 POI 图标（公共厕所、博物馆、寺庙道观、地级市地名等）显示空白。

> ⚠️ **关键**：因为 full name 也相同，二者在注册表里会**落到同一个值名 `Public (TrueType)`** —— 后装的会**覆盖**前一个。所以"删掉 `Public V2.0 (TrueType)` 键"这一步**通常根本不存在**，不能作为清理依据。

**处理**：扫描 `Public*.ttf`，**只保留 V3.1**，其余移入备份目录，**按"值数据指向 V2.0 文件"来删键**，最后**重写 `Public (TrueType)` 并重新注册 V3.1**。

```powershell
$backup = "<workspace>/font_backup"; New-Item -ItemType Directory -Force -Path $backup | Out-Null
$hk = "HKLM:\SOFTWARE\Microsoft\Windows NT\CurrentVersion\Fonts"

# ① 移除系统级 V2.0 文件
$v20 = "C:\Windows\Fonts\Public_V2.0.ttf"
if (Test-Path $v20) {
    [void][FontApi]::RemoveFontResourceW($v20)
    Move-Item $v20 (Join-Path $backup "Public_V2.0.ttf") -Force
    Write-Host "✅ 已移除系统级 Public_V2.0 文件"
}

# ② 删掉所有"数据指向 V2.0 文件"的注册值（不按值名猜，按值内容判断）
$props = (Get-ItemProperty $hk).PSObject.Properties | Where-Object { $_.Name -notlike 'PS*' }
foreach ($p in $props) {
    if ([string]$p.Value -like "*Public_V2*") {
        Remove-ItemProperty -Path $hk -Name $p.Name -Force
        Write-Host ("已删除注册值: {0} = {1}" -f $p.Name, $p.Value)
    }
}

# ③ 重新登记并注册 V3.1（关键：覆盖可能已被 V2.0 占用的 Public (TrueType)）
$v31 = "C:\Windows\Fonts\Public_V3.1.ttf"
if (Test-Path $v31) {
    New-ItemProperty -Path $hk -Name "Public (TrueType)" -Value "Public_V3.1.ttf" -PropertyType String -Force | Out-Null
    [void][FontApi]::RemoveFontResourceW($v31)      # 先撤再挂，确保指向新文件
    $n = [FontApi]::AddFontResourceW($v31)
    Write-Host ("✅ 已重写 Public (TrueType) = Public_V3.1.ttf，AddFontResource={0}" -f $n)
}

# ④ 各用户级副本（含执行账户，如 SYSTEM）：只动副本文件，不动其他用户的其他字体
Get-ChildItem "C:\Users\*\AppData\Local\Microsoft\Windows\Fonts\Public_V2.0.ttf" -ErrorAction SilentlyContinue |
    ForEach-Object {
        [void][FontApi]::RemoveFontResourceW($_.FullName)
        Move-Item $_.FullName (Join-Path $backup ("usr_" + $_.FullName.Replace(':\','_').Replace('\','_'))) -Force
    }
```

> 若数据确为历史版本（符号 `characterIndex` 仅落在 V2.0 有而 V3.1 无的区间），则反向操作：**只装 V2.0**。判据只有一个 —— **步骤5 验收B（字符覆盖）结果**，禁止凭感觉选。

---
### 1.5 步骤5 — 三道验收（缺一不可）

**验收A — 家族可见性**（执行账户会话可枚举；跨账户时仅为必要条件，不是充分条件）

```powershell
Add-Type -AssemblyName PresentationCore
# ⚠️ 必须同时匹配 weihd：左斜体.ttf 的英文家族名就是 weihd，CIM 里用的也是 weihd
[Windows.Media.Fonts]::SystemFontFamilies | Where-Object { $_.Source -match "Public|斜体|weihd" } |
  ForEach-Object { Write-Host ("Family='{0}' typefaces={1}" -f $_.Source, $_.FamilyTypefaces.Count) }
```

> ✅ 判定：能枚举到 `Public`，且能枚举到 **`weihd` 或 `左斜体`（二者任一即可，同一文件的两个本地化名）**。若只有 `Public` 而没有 weihd/左斜体 → 视为未装。

**验收B — 字符覆盖（关键，本次真正踩坑处）**

从标准符号定义提取全部 `characterIndex`（191 个 POI 符号共 61 个），逐个校验字体 cmap 是否覆盖。将以下脚本保存为临时 `.py` 文件后执行。

> ⛔ **不要依赖 matplotlib**（2026-11-05 实测：环境里未必装了 `matplotlib`，原脚本会直接 `ModuleNotFoundError`，导致门禁无法判定→流程卡死）。本版脚本**三级降级**：`fontTools` → `matplotlib.ft2font` → **纯标准库 struct 解析 cmap**，三者任一可用即可，无需预装任何第三方库。

```python
# font_cov.py —— 三级降级：fontTools → matplotlib → 纯标准库
import sys, os, glob, json, struct


def load_cmap(path):
    """返回 (family_name, set(codepoints))"""
    try:                                              # ① fontTools
        from fontTools.ttLib import TTFont
        f = TTFont(path, fontNumber=0)
        fam = None
        for rec in f['name'].names:
            if rec.nameID == 1:
                try:
                    fam = rec.toUnicode(); break
                except Exception:
                    pass
        return fam, set(f.getBestCmap().keys())
    except Exception:
        pass

    try:                                              # ② matplotlib
        from matplotlib import ft2font
        ft = ft2font.FT2Font(path)
        return ft.family_name, set(ft.get_charmap().keys())
    except Exception:
        pass

    d = open(path, 'rb').read()                       # ③ 纯标准库
    num = struct.unpack('>H', d[4:6])[0]
    tables = {}
    for i in range(num):
        off = 12 + 16 * i
        tag = d[off:off + 4].decode('latin1')
        toff, tlen = struct.unpack('>II', d[off + 8:off + 16])
        tables[tag] = (toff, tlen)

    fam = None
    if 'name' in tables:
        noff = tables['name'][0]
        cnt, strOff = struct.unpack('>HH', d[noff + 2:noff + 6])
        for i in range(cnt):
            rec = noff + 6 + 12 * i
            pid, eid, lid, nid, ln, o = struct.unpack('>HHHHHH', d[rec:rec + 12])
            if nid == 1 and pid == 3 and eid == 1:
                fam = d[noff + strOff + o: noff + strOff + o + ln].decode('utf-16-be', 'ignore')
                break

    coff = tables['cmap'][0]
    n = struct.unpack('>H', d[coff + 2:coff + 4])[0]
    cps = set()
    for i in range(n):
        pid, eid, so = struct.unpack('>HHI', d[coff + 4 + 8 * i: coff + 4 + 8 * i + 8])
        so += coff
        fmt = struct.unpack('>H', d[so:so + 2])[0]
        if fmt == 4:
            segX2 = struct.unpack('>H', d[so + 6:so + 8])[0]; seg = segX2 // 2
            end = [struct.unpack('>H', d[so + 14 + 2 * j: so + 16 + 2 * j])[0] for j in range(seg)]
            sOff = so + 16 + segX2
            start = [struct.unpack('>H', d[sOff + 2 * j: sOff + 2 * j + 2])[0] for j in range(seg)]
            dOff = sOff + segX2
            delta = [struct.unpack('>h', d[dOff + 2 * j: dOff + 2 * j + 2])[0] for j in range(seg)]
            rOff = dOff + segX2
            ro = [struct.unpack('>H', d[rOff + 2 * j: rOff + 2 * j + 2])[0] for j in range(seg)]
            for j in range(seg):
                for c in range(start[j], end[j] + 1):
                    if c == 0xFFFF:
                        continue
                    if ro[j] == 0:
                        g = (c + delta[j]) & 0xFFFF
                    else:
                        gi = rOff + 2 * j + ro[j] + 2 * (c - start[j])
                        if gi + 2 > len(d):
                            continue
                        g = struct.unpack('>H', d[gi:gi + 2])[0]
                        if g:
                            g = (g + delta[j]) & 0xFFFF
                    if g:
                        cps.add(c)
        elif fmt == 12:
            ngroups = struct.unpack('>I', d[so + 12:so + 16])[0]
            for j in range(ngroups):
                s, e, gid = struct.unpack('>III', d[so + 16 + 12 * j: so + 28 + 12 * j])
                for c in range(s, min(e + 1, s + 200000)):
                    cps.add(c)
    return fam, cps


dirp = sys.argv[1] if len(sys.argv) > 1 else r"<skillRoot>\resources\电子地图标准CIM定义\地名地址与兴趣点\符号渲染"
path = sys.argv[2] if len(sys.argv) > 2 else r"C:\Windows\Fonts\Public_V3.1.ttf"

idx = set()

def walk(n):
    if isinstance(n, dict):
        if n.get("type") == "CIMCharacterMarker" and "characterIndex" in n:
            idx.add(int(n["characterIndex"]))
        for v in n.values():
            walk(v)
    elif isinstance(n, list):
        for v in n:
            walk(v)

files = glob.glob(os.path.join(dirp, "*.json"))
for p in files:
    with open(p, "r", encoding="utf-8-sig") as f:   # ⚠️ Python 读必须 utf-8-sig（部分 JSON 带 BOM）
        walk(json.load(f))

fam, cm = load_cmap(path)
miss = sorted(i for i in idx if i not in cm)
print("字体文件:", path)
print("字体家族:", fam)
print("符号文件数:", len(files), "| characterIndex 总数:", len(idx), "| 缺失:", len(miss), miss[:20])
print("RESULT:", "PASS" if (idx and not miss) else "FAIL")
```

执行：

```powershell
$tmp = Join-Path $env:TEMP "font_cov.py"
python $tmp "<skillRoot>/resources/电子地图标准CIM定义/地名地址与兴趣点/符号渲染" "C:\Windows\Fonts\Public_V3.1.ttf"
```

> 📌 预期输出：`characterIndex 总数: 61 | 缺失: 0 → PASS`。若换成 `Public_V2.0.ttf` 跑，应看到 `缺失: 21`（可用于反证"装错版本"）。
> 📌 同一脚本也可用来验 `左斜体.ttf`：它的家族名会显示 `weihd`，缺 61475/61499（属正常，这两个索引不属于地名注记的用法）。

**验收C — 家族唯一性**：`Public` 家族对应的字体文件应只有 **1 个**（`Public_V3.1.ttf`）；若 typefaces 数量异常多或存在多个同名文件 → 回到步骤4。

---

### 1.6 步骤6 — 门禁判定（三态）与分支

| 状态 | 判定条件 | 处理 |
|:---|:---|:---|
| ✅ `PASS` | 系统级 `Public_V3.1.ttf` 与 `左斜体.ttf` 在位 + HKLM 项存在 + 验收A 可枚举 + 验收B 0 缺失 + 验收C 唯一 + **Pro 已重启且用户确认图标正常（跨账户/新装时必需）** | 继续进入 Part 10 |
| ⚠️ `NEED_INSTALL` | 缺文件 / 缺注册表项 / 家族枚举不到 | 执行步骤3~5 → 转为 `INSTALLED_UNVERIFIED` |
| ❓ `INSTALLED_UNVERIFIED` | 已落盘并通过 A/B/C，但**无法确认 Pro UI 已加载**（跨账户，或 Pro 进程启动早于字体落地） | ⛔ **停止制图流程**，进入 §1.7 重启交接；用户明确拒绝重启 → 按 §1.8 降级 |

> **判定"Pro 进程启动早于字体落地"的方法**：比较 Pro 进程 `StartTime` 与字体文件 `CreationTime`；Pro 启动更早 → 该进程字体集合里没有新字体，必然不可见。

---

### 1.7 重启交接协议（⛔ 中断式，必须完整执行）

当状态为 `INSTALLED_UNVERIFIED` 时，**必须暂停**并向用户输出交接说明：

> 字体已安装到系统级（`C:\Windows\Fonts` + 注册表），但 **GeoScene Pro 需要重启才能加载新字体**（WPF 字体集合在进程启动时建立）。
> 当前制图流程**已暂停**，请按以下步骤操作后回复「已重启」：
> 1. **在 GeoScene Pro 中自行保存工程**（我不会替你保存，以免连带落盘其他未保存改动）
> 2. 关闭并重新启动 GeoScene Pro
> 3. 重新打开工程
> 4. 打开含目标图层的地图，确认 POI 图标已正常显示
>
> 完成后回复「已重启」，我会复检字体并继续制图。

用户回复后，**必须复检**（缺一不可）：

1. 检测0：`layer.get_layers` 连通性
2. `project.get_info`：确认工程已重新打开、目标地图为活动地图
3. `executePython` 绑定 CURRENT：**可能短暂失败（`OSError: CURRENT`），需重试 2~3 次或等待 5~10 秒**（实测现象）
4. 检测1 步骤2 + 验收A：确认字体仍在位、家族可枚举
5. 请用户确认图标显示正常 → 判定 `PASS` → **从被中断的步骤继续，不从头重做**

---

### 1.8 失败与降级

| 情况 | 处理 |
|:---|:---|
| `C:\Windows\Fonts` 或 HKLM 不可写 | ① 以管理员身份重试；② 仍失败 → 提示用户**手动安装**（右键 `.ttf` → "为所有用户安装"）；③ 装完仍需重启 Pro 并复检 |
| 验收B 出现缺失索引 | 停止，不得继续制图；核对是否 V2.0/V3.1 选错，或字体文件版本不符（`Public_V3.1.ttf` 应为 145336 字节） |
| **用户明确拒绝重启** | 允许继续制图，但必须：① 明确告知"图标将显示为空白/方框，属预期"；② 交付时标注"字体未验证，需重启 Pro 后复核"；③ **不得声称交付完成** |
| 场景 B（仅生成代码） | 允许继续生成，交付时提示字体安装要求与重启条件 |

> 💡 **不会白做**：符号化写入的是 CIM 配置，后装/后重启字体不会让配置失效，同一份配置会立即正确渲染；风险仅在"交付时用户看到错误效果"。因此**门禁放在制图前**，比事后补救成本低得多。
