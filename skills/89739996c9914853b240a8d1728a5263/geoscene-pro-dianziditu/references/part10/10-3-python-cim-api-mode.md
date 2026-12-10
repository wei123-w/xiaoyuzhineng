# 10.3 Python CIM API脚本模式

> 📎 **附录章节**（非日常主流程）。本章是 CIM API 脚本的最小骨架示例；完整的回退模板见 11.1.6 A-J 与 `references/part11/11-cim-code-templates.md`。

### 10.3 Python CIM API脚本模式

```python
import arcpy

# 获取当前活动地图
aprx = arcpy.mp.ArcGISProject("CURRENT")
m = aprx.activeMap  # 使用当前活动地图，而非 listMaps("名称")[0]

# 获取图层CIM定义
lyr = m.listLayers("图层名")[0]
cim_lyr = lyr.getDefinition("V3")

# 修改渲染器
cim_lyr.renderer = {
    "type": "CIMSimpleRenderer",
    "symbol": { ... }
}

# 修改标注（labelClasses 元素已是 CIMLabelClass 对象，直接访问）
cim_lyr.labelClasses = [...]
# ⚠️ 电子地图标准全部标注 JSON 都是 Python 引擎：表达式必须写成 Python 函数，且同时设置 expressionEngine
cim_lyr.labelClasses[0].expression = "def FindLabel([NAME]):\n  return [NAME]"
cim_lyr.labelClasses[0].expressionEngine = "Python"
# ❌ 反面写法：只写 "$feature.NAME" 而不设 expressionEngine="Arcade" → 引擎不认，标注静默不显示

# 写回
lyr.setDefinition(cim_lyr)
```

---

