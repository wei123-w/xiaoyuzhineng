# -*- coding: utf-8 -*-
# GeoScene 电子地图制图技能 — Part 11 POI密度处理 路线B 标准样例（外置模板）
# 来源：references/part11/11-poi-density-protocol.md §路线B。
# 使用：读取本文件 → 只改「目标POI图层名」→ 在 Pro 的 Python 窗口执行。禁止从零编写主函数。

"""
============================================================
 POI图层显示过滤器（Display Filter）配置脚本
 图层：目标POI图层名（执行前替换为实际图层名）
 字段：disp_level（显示级别）
 效果：按比例尺分级显示POI要素，解决数据太密问题

【使用方法】
1. 在 GeoScene Pro 中打开当前工程
2. 菜单栏 → 视图（View）→ Python（Python 窗口）
3. 复制下方全部代码，粘贴到 Python 窗口
4. 按回车执行

【注意事项】
- 脚本内置了字段验证、修改前备份、出错回退机制
- 如果执行出错，会自动回退到原始CIM定义，图层不受影响
============================================================
"""

import arcpy
import copy

# 是否顺带保存工程。默认 False：本技能的交接协议要求「由用户自行保存工程」，
# 以免把工程里其他未保存的改动一并落盘。需要保存时手动改为 True。
AUTO_SAVE = False


def main():
    aprx = arcpy.mp.ArcGISProject("CURRENT")
    map_obj = aprx.activeMap

    if map_obj is None:
        print("请先激活一个地图")
        return

    print(f"当前地图: {map_obj.name}")

    # 查找POI图层（唯一需要修改的地方 —— 将"目标POI图层名"改为实际图层名）
    target_layer = None
    for lyr in map_obj.listLayers():
        if lyr.name == "目标POI图层名":
            target_layer = lyr
            break

    if target_layer is None:
        print("未找到POI图层")
        return

    print(f"找到图层: {target_layer.name}")

    # 字段预验证
    FIELD_NAME = "disp_level"
    field_names = [f.name.upper() for f in arcpy.ListFields(target_layer)]

    if FIELD_NAME.upper() not in field_names:
        print(f"图层中找不到字段: [{FIELD_NAME}]")
        return

    print(f"字段 [{FIELD_NAME}] 验证通过")

    original_cim = None

    try:
        # 备份：必须 deepcopy，否则可能拿到同一对象引用 —— 回滚时等于把改坏的定义写回
        try:
            original_cim = copy.deepcopy(target_layer.getDefinition("V3"))
        except Exception:
            original_cim = target_layer.getDefinition("V3")
        print("已备份原始CIM定义")

        # 构建 8 个 Display Filter（电子地图标准 L11~L18）
        scale_levels = [
            ("L18", 2257, 1127, "disp_level IN (0, 18, 17, 16, 15, 14, 13, 12, 11)"),
            ("L17", 4514, 2257, "disp_level IN (17, 16, 15, 14, 13, 12, 11)"),
            ("L16", 9028, 4514, "disp_level IN (16, 15, 14, 13, 12, 11)"),
            ("L15", 18056, 9028, "disp_level IN (15, 14, 13, 12, 11)"),
            ("L14", 36112, 18056, "disp_level IN (14, 13, 12, 11)"),
            ("L13", 72224, 36112, "disp_level IN (13, 12, 11)"),
            ("L12", 144448, 72224, "disp_level IN (12, 11)"),
            ("L11", 288896, 144448, "disp_level IN (11)"),
        ]

        display_filters = []

        for name, min_s, max_s, where in scale_levels:
            try:
                # 标准写法：CIMObjectFactory
                df = arcpy._mp.CIMObjectFactory().createCIMDisplayFilter()
                df.name = name
                df.whereClause = where
                df.minScale = float(min_s)
                df.maxScale = float(max_s)
            except Exception:
                # GeoScene Pro 兼容：手动构建字典（含 type 字段）
                df = {
                    "type": "CIMDisplayFilter",
                    "name": name,
                    "whereClause": where,
                    "minScale": float(min_s),
                    "maxScale": float(max_s),
                }
            display_filters.append(df)

        # 写入 CIM 定义
        cim = target_layer.getDefinition("V3")
        cim.enableDisplayFilters = True
        cim.displayFiltersType = "ByScale"
        cim.displayFilters = display_filters

        target_layer.setDefinition(cim)
        print("✅ Display Filter 配置成功！")
        print("   8个过滤器（L11~L18）已写入图层")

        print("")
        print("=" * 60)
        print("   比例尺级别 |   可见范围（由近到远）      |  过滤条件")
        print("   " + "-" * 56)
        for name, min_s, max_s, wc in scale_levels:
            # min_s 是拉远极限（较大），max_s 是拉近极限（较小）→ 阅读顺序按 近(max_s) → 远(min_s)
            print(f"   {name:<9} | 1:{max_s} ~ 1:{min_s:<9} |  {wc}")
        print("=" * 60)

        if AUTO_SAVE:
            aprx.save()
            print("工程已保存（AUTO_SAVE=True）")
        else:
            print("⚠️ 未自动保存工程：请在 GeoScene Pro 中自行保存（菜单 文件 → 保存）")

    except Exception as e:
        print(f"❌ 执行出错: {e}")
        if original_cim is not None:
            try:
                target_layer.setDefinition(original_cim)
                print("✅ 已自动回退到原始CIM定义")
            except Exception:
                print("回退失败，请手动关闭工程（不保存）")


if __name__ == "__main__":
    main()
