# 踩坑经验汇总

> 本文件记录了 geoscene-pro-dianziditu skill 在实战迭代中积累的全部踩坑教训。skill.md 正文流程中的"已犯错误记录"可在此处查看对应根因。

---

## 踩坑索引

| # | 主题 | 关联章节 |
|:-:|------|---------|
| 1 | CIM JSON 颜色替换区分 RGB/HSV | Part 11.1.6 |
| 2 | 提示词→场景匹配的执行纪律 | 入口判断 / Part 11 POI密度协议 |
| 3 | 面图层 SimpleRenderer 颜色替换 | Part 11.1.6 A |
| 4 | 全图层深色主题一键生成 | Part 11.1.6 |
| 5 | Pro 刷新视图（ArcMap 旧 API） | Part 11.1.7 |
| 6 | Python 中文注释必须 `#` 开头 | Part 11 |
| 7 | 资源路径失败禁止放弃流程 | Part 10.4.2 Step 2 |
| 8 | 工具参数嵌套（parameters 对象内） | Part 10.4.2 Step 5 |
| 9 | 同类合并禁止 by=symbol | Part 10.6 / 规则5 |
| 10 | 推荐合并时禁止自行举例 | Part 10.6 / 规则5、6 |
| 11 | 标注配置必须读目录文件 | Part 10.5 |
| 12 | cim 参数禁止手工挑选字段 | Part 10.5 Step 3 |
| 13 | cim 体积过大导致 set_label_class 失败 | Part 10.5 Step 3 |
| 14 | textSymbol 未逐类区分 | Part 10.5 Step 2b |
| 15 | 公路线缺少 alternate symbols | Part 10.7 Step 4/6 |
| 16 | 类型驱动而非图层名驱动 | Part 10.1 步骤4b |
| 17 | Python标注表达式换行转义破坏 | Part 10.5 Step 3/4 |
| 18 | lyrx 三件套批量改色（含备选符号图层与标注） | Part 12.4 / 规则9 |
| 19 | 标注 callout 气泡背景未改 | Part 12.4 / 规则9 |
| 20 | 图片风格匹配误走逐类 update_symbol | Part 12.3 / 规则9 |
| 21 | 主符号minScale误用备选覆盖范围 / 备选比例尺复制错位 | Part 10.7 / 规则8 |
| 补充 | CIM 对象构造静默失败陷阱 | Part 11 POI密度协议路线 B |
| 22 | 字体装错账户 / 同名家族冲突 / 未验收即制图 | 环境检测 §检测1 / 规则11 |
| 23 | 验证脚本"自证"、whereClause 单形态解析、补0/编码口径漂移（2026-11 审查） | 10.4 / 10.5 / 10.6 / prerequisites |

---

### 1. CIM JSON 颜色替换需区分 CIMRGBColor / CIMHSVColor
- **根因**：直接改 `values[]` 时，HSV 值被当 RGB 解释，颜色不可预期。
- **教训**：替换颜色前先检查 `color.type`；HSV 用 `[0,0,V,alpha]`（H=0,S=0 为灰）。

### 2. 提示词→场景匹配的执行纪律
- **根因**：AI 跳过入口判断 / 确认环节 / 参考文档，凭记忆直接写脚本。
- **教训（三层纪律，不得跳过）**：
  1. 每条新消息先做入口判断（输出 `【入口判断】→ Part X`）；
  2. 进入 Part 后按决策树逐级执行，确认环节不得跳过；
  3. 写 CIM 代码前必须读参考文档 + references + 检查是否有标准样例代码。

### 补充：CIM 对象构造静默失败陷阱
- **根因**：`from arcpy.cim import CIMDisplayFilter(...)` 序列化缺 `type` 字段，`setDefinition` 写入无效定义但**不报错**。
- **教训**：execute 成功 ≠ 生效。构造 CIM 子对象必须用 `arcpy._mp.CIMObjectFactory().create*()` 或带 `type` 的显式 dict。

### 3. 面图层 SimpleRenderer 颜色替换规则
- 极亮底色（beige/cream，亮度>240）被误映射到"标注文字"级而非"背景填充"级。
- 面填充色用独立映射：`CIMSolidFill → [30,30,30,100]` 深灰、`CIMSolidStroke → [60,60,60,100]` 中灰。

### 4. 全图层深色主题一键生成
- HSV 颜色、alternateSymbols 位置、双层道路顺序、callout 深嵌套结构，简单颜色替换覆盖不到。
- 后处理分两类（labelClasses 通用 + 公路 callout 单独），深嵌套 CIM 必须遍历 `symbolLayers[].type == 'CIMSolidFill'` 再改。

### 5. Pro 刷新视图（ArcMap 旧 API 不可用）
- `Map.update()`、`arcpy.RefreshActiveView()`/`RefreshTOC()` 是 ArcMap 遗留，Pro 中不存在。
- Pro 中 `setDefinition()` 后自动刷新。

### 6. Python 中文注释必须 `#` 开头
- 裸写中文行被 Python 当代码解析，全角标点触发 `SyntaxError: invalid character '，' (U+FF0C)`。

### 7. 资源路径必须确定性访问，禁止递归兜底
- **根因**：Shell 工作目录不等于 skill 根目录，用相对路径访问失败；改用 `Get-ChildItem -Recurse | Select-Object -First 1` 兜底后，命中结果取决于文件系统遍历顺序，**不确定**。
- **教训**：所有资源路径一律以 **skill 根目录** 为基准固定拼接，读取前用 `Test-Path` 校验；失败即报"资源缺失"并停止，**不做递归搜索**。规则见 `references/prerequisites.md` §资源定位。
- 历史补丁（已废弃）：曾在 skill 根目录下放 `.versions/` 版本历史目录，导致所有递归搜索都要写 `-notlike "*\.versions*"` 排除。现已要求版本历史不放在 skill 根目录内，相关补丁全部删除。

### 8. 工具参数必须嵌套在 parameters 对象内
- 并行调用时业务参数写到顶层，`parameters` 是唯一承载入口 → 报 `"参数 'layerName' 不能为空"`。

### 9. 同类合并禁止 by=symbol
- 跳过 10.6.1 预定义列表，用 `by=symbol` 合并 → 只合并符号恰好相同的类，不遵循电子地图语义分类。

### 10. 推荐合并时禁止自行举例
- ask 提示中自行列举"XX+YY→ZZ"示例，未先展示预定义列表分析结果。
- 严格按"读预定义列表 → 分析渲染器 → 展示结果表格 → 最后 ask"，ask 文本禁止出现具体分组示例。

### 11. 标注配置必须读目录文件，禁止自行构造
- 未读取 `标注/` 目录 JSON 自造 CIMLabelClass；expression 嵌入 cim；未验证数量。
- 顺序 = `get_renderer` 取唯一值 → 列出目录文件 → 逐文件 whereClause 匹配 → 仅配置匹配项 → `get_labels` 验证数量。

### 12. cim 参数禁止手工挑选字段
- 手工挑 textSymbol/maplex 部分字段，遗漏 `standardLabelPlacementProperties`、`featuresToLabel` 等。
- `maplexLabelPlacementProperties` / `standardLabelPlacementProperties` 必须从 JSON 原样整体复制。

### 13. cim 体积过大导致 set_label_class 失败
- 单类完整 cim（~4.5KB）超工具传输限制，报"未找到要素图层"。
- 每个类调用时同时传 cim+简单参数；cim 的 whereClause 需去除换行符合并为单行。

### 14. textSymbol 未逐类区分
- 批量配置多个标注类时复制同一 cim 模板，height（字号）/color 未按 JSON 逐类更新。
- Step 2b 预验证：用 shell 逐文件提取 height（字号）+color 输出检查，确认各不相同后再构造 cim。

### 15. 公路线缺少 alternate symbols
- 只为部分分类设主符号，未设 13 档备选符号（参数体积大 → 偷懒分批）。
- `layer.update_symbol` 每次调用必须同时传入完整 `symbol` + `alternateSymbols`，禁止分批。

### 16. 类型驱动而非图层名驱动
- AI 将"中国城镇"视为"标注为主的图层"，只配置了渲染器和标注，遗漏了 apply_class_style。
- 凡判定为某类型（Point+TYPE=POI）的图层，必须完整执行该类型的全部子流程。

### 17. Python 标注表达式换行转义（`'\n'`）在 JSON 传输中被破坏
- **根因**：POI/地名标注 JSON 的 expression 含 Python 换行函数（如 `def FindLabel([NAME]): ... return [NAME][:mid] + '\n' + [NAME][mid:]`）。其中 `'\n'` 是 **Python 源码中的换行转义（反斜杠+n 两个字符）**。AI 手工转录到 `layer.set_label_class` 的 JSON 参数时，若写成 `'\n'`（JSON 中 \n = 真正的换行符），JSON 解析后 Python 源码变成 `+ '` + 换行 + `' +` → 字符串字面量跨行 → **SyntaxError → 标注引擎静默失败，标注不显示**。
- **教训**：
  1. expression 中 Python 源码的 `'\n'` 在 JSON 参数里**必须编码为 `'\\n'`（两个反斜杠+n）**，绝不能写成 `'\n'`（会被 JSON 解析为换行符）。
  2. 配置后必须用 `layer.get_labels` 验证：返回的 expression 中应看到 `'\\n'`（反斜杠+n）；若显示为 `'` + 换行 + `'` 即转义被破坏，需重配。
  3. 可从 JSON 文件读取 expression 后核对 `repr(expr)`：`\\n` 表示反斜杠+n（正确），`\n` 表示换行符（错误）。
- **关联字段名问题**：标注表达式引用的字段必须与数据实际字段一致（如中国城镇用 `area_name` 而非 JSON 默认的 `[NAME]`，skill 规定"中国城镇以 area_name 标注为主"）。字段名错误同样导致标注静默失败。
- **验证清单（Step 4 追加）**：get_labels 全量比对时，expression 除名称/比例尺/whereClause 外，**必须逐字符比对换行转义**（`'\n'` 不能变成换行符），并确认 expression 中的字段名存在于图层字段列表。

### 18. lyrx 三件套批量改色（含备选符号图层与标注）
- **根因**：对含备选符号的 UniqueValue 图层（公路 19 类 / 境界线 4 类 / 居民地 4 类）逐类调用 `layer.update_symbol` 改色，**只改了主符号**，`alternateSymbols` 未动 → 缩小比例尺后颜色还原，只能再补做一轮 lyrx，耗时翻倍。
- **教训**：凡"多图层整体换色 / 含备选符号图层改色 / 标注颜色改色"，一律走 **lyrx 三件套**（`layer.export_symbology` → shell 脚本批量改色 → `layer.import_symbology`），一次覆盖主符号 + 全部备选符号 + labelClasses。详见 `references/part12-workflow.md` §12.4 与规则9。

### 19. 标注 callout 气泡背景未改
- **根因**：改标注颜色时只处理了 `textSymbol` 的文字色与光晕，漏掉 **callout 气泡背景**（`textSymbol.symbol.callout.backgroundSymbol.symbolLayers`，含填充 + 描边）→ 编号类标注（如公路 [RN]）仍是橙/黄/紫气泡，与深色主题格格不入。
- **教训**：标注改色的检查清单必须显式包含 `callout.backgroundSymbol`；用 get_labels 无法验证 textSymbol 内部属性，因此必须导出 lyrx 复核这几层。

### 20. 图片风格匹配误走逐类 update_symbol
- **根因**：把"批量改色"当成"单点样式修改"，按 Part 11 逐类执行，既漏备选符号又慢。
- **教训**：**单点 vs 批量判定与是否提图片解耦**——只改 1 个图层的 1 个类 → Part 11；涉及多图层整体换色、或含备选符号的 UniqueValue 图层改色 → 直接进 **Part 12**。

### 21. 主符号 minScale 误用备选覆盖范围 / 备选符号比例尺复制错位
- **根因**：`layer.update_symbol` 的 `minScale/maxScale` 参数设置的是**主符号自身**的比例尺范围（tool 说明原文），操作时误把它填成了备选符号的覆盖范围（如国道 L5 的 min=18489334.72），导致主符号 L18 在几乎全部比例尺下作为 fallback 显示，覆盖了逐比例尺备选切换效果。另一变体：配置省道/县道等类别时，直接复制国道的备选数组（比例尺范围/档数不同），造成类别间错位。
- **教训**：
  1. 主符号 `symbol` 的 minScale/maxScale = JSON 的 `symbol.minscale/maxscale`（如国道L18 = 2257/1127），**严禁**填备选符号覆盖范围。
  2. 备选符号 `alternateSymbols[].minScale/maxScale` 必须逐档读取本类别 JSON 的 `alternatesymbol[].minscale/maxscale`，禁止跨类别复制；各档 min=max 上一档衔接，max=下一档 min。
  3. 不同类别备选档数不同：国道13档、省道10档、县道9档、乡道7档、村道6档、次干道3档、机耕路/内部道路0档；复制相邻类别必错位。
  4. 配置完成后必须对照 JSON 全量核对：每档 minScale/maxScale + 符号 width/color 与符号库一致。

### 22. 字体装错账户 / 同名家族冲突 / 未验收即制图

- **现象**：环境检测报字体缺失 → 脚本安装后打印「✅ 已拷贝并注册」→ 交付时告知「重启 Pro 生效」→ 用户重启后 POI 图标仍为空白/方框。
- **根因（三条叠加）**：
  1. **装错账户**：检测脚本用 `[System.Environment]::UserName` 作为目标账户，但 AI 服务以 `nt authority\system` 运行、GeoScene Pro 以登录用户（如 `VirtualWin10`）运行 → 字体被装进 `C:\Users\SYSTEM\...` + SYSTEM 的 HKCU，**Pro 完全看不到**。
  2. **同名家族冲突**：`Public_V3.1.ttf` 与 `Public_V2.0.ttf` 的 `family_name` **都是 `Public`**；V2.0 缺 60350~60400 段等 **21 个** `characterIndex` → 命中 V2.0 时部分图标空白（公共厕所/博物馆/寺庙道观/地级市地名等）。
  3. **验收维度错误**：只验证「文件在 + 注册表有」（安装侧证据），未验证「Pro 可见 + 字符覆盖」（消费侧事实），把安装动作当成安装成功。
- **教训**：
  1. 安装前必须先比对 **Pro 运行账户**（`GetOwner`）；跨账户只能**系统级安装**。
  2. 安装后必须过 **三道验收**：家族可见性 / 字符覆盖（61 个索引 0 缺失）/ 家族唯一性。
  3. **AI 无法自证 Pro UI 字体加载**：Pro 进程内 `EnumFontFamiliesExW` 实测返回乱码家族、`pythonnet` 不可用 → 跨账户或新装场景必须由用户**重启 Pro 并目视确认**。
  4. **门禁前置**：字体未 PASS 不得开始符号化。符号化与字体二进制解耦，**不会白做**，但会造成「配置全对、观感全错」的无效交付——这正是必须设门禁的根本原因。
  5. 重启后 `arcpy.mp.ArcGISProject('CURRENT')` 可能短暂抛 `OSError: CURRENT`，需重试 2~3 次或等待 5~10 秒。
- **关联**：`environment-detection.md` §检测1、`prerequisites.md` §字体安装位置规则、规则11。

### 23. 验证脚本"自证" + 文档与资源口径漂移（2026-11 全量审查）

> 本条不是一次实战踩坑，而是对 skill 做全量审查（脚本核验 247 个 JSON / 191 个符号 / 3 个字体 / 794 条符号库）后发现的**系统性问题**，属于"看起来在验证，其实什么都没验"的类型。

- **① 验证脚本 expected 与 actual 同源 → 恒为真**
  - 原 10.5 Step 4b 脚本：`@{prop="expression"; expected=$label.expression; actual=$label.Expression}` —— 两边都取自 `$actualLabels`，标准定义只用于查类名。7 项比对永远相等，脚本永远打印"✅ 通过"。
  - 教训：**验证脚本必须做"来源隔离"**——标准值只能来自标准 JSON，实际值只能来自工具返回；两者在代码里不能共享同一个对象。写完后自检一句："这个脚本在数据错误时会不会仍然通过？"
- **② whereClause 只按"单引号内的值"解析 → 公路/水系标注整体漏配**
  - 资源里三种写法并存：`TYPE IN ('030701',...)`（POI，有引号）、`GB IN (420101, 420102, 430200)`（公路，**无引号**）、`GB >= 210000 And GB < 260000`（水系，**范围**）。只提取引号值 → 后两种提取为空/端点值 → 28 个标注类被判"不适用"。
  - 教训：**匹配规则必须按资源实际形态写**，写完先在全部 47 个标注 JSON 的 whereClause 上跑一遍再定稿。
- **③ 编码位数口径漂移（补0）**
  - 10.1/10.4 说"TYPE 可能不足 6 位、要补 0"，10.6 说"6 位、无需转换"，而 `symbol_scales.json` 全是 6 位。结果：10.4 的比例尺比对、10.5 的 whereClause 交集、10.6 的合并，**三处都可能静默不命中**，且验证脚本因为"跳过不计数"而照样通过。
  - **2026-11-05 已统一口径**：编码一律按"**数据侧实际写法**"参与匹配，比较前统一补 0 到 6 位；10.6 已删除"无需转换"的残留表述（见 10-6-poi-merge.md §匹配规则）。
  - 教训：补0 必须抽成一处显式函数，且**未命中项要计数并计入失败**（不能 `continue` 了事）。
- **④ 资源编码坑：BOM 与 fonts 家族名**
  - 28 个标注 JSON 带 UTF-8 BOM → Python `encoding='utf-8'` 直接抛 `JSONDecodeError`，必须 `utf-8-sig`。
  - `左斜体.ttf` 同时声明 **`weihd`(en)** 与 **`左斜体`(zh)** 两个家族名，而水系标注 JSON 的 `fontFamilyName` 用的是 **`weihd`** → 只按"`左斜体`"做家族可见性验收会误判。
  - `Public_V2.0.ttf` 与 V3.1 的 nameID 1/4 **都是 `Public`** → 注册表值名同为 `Public (TrueType)`，清理时"删 `Public V2.0 (TrueType)` 键"这一步根本不存在，必须按"值内容指向 V2.0"删键并重写 V3.1。
- **⑤ 环境依赖不能写死单一库**
  - 字体门禁的验收B 原本硬依赖 `matplotlib`（注释还写"已预装"），实测环境可能没有 → 门禁无法判定 → 整个技能卡死。已改为 `fontTools → matplotlib → 纯 stdlib` 三级降级。
- **教训（通用）**：
  1. 任何"验证步骤"都要能被一条**故意错误的输入**推翻，推翻不了就是假验证；
  2. 文档里的数量/字段名/比例尺，**以资源实测为准**，写完用脚本对比一次（本次发现 19 vs 22 标注类、14 vs 15 个 GB 值、"建设中国道" vs "建筑中国道"、78% vs 85% 等）；
  3. 规则之间出现"都要遵守但结论相反"时，必须补**例外条款或判定阈值**，不能靠执行者临场裁决。