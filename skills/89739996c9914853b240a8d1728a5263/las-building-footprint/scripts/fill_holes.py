# -*- coding: utf-8 -*-
"""
fill_holes.py - 填充栅格建筑面中的空洞

使用方法（GeoScene Pro Python 窗口或独立脚本）:
    arcpy.RuntimeErrorHandler(arcpy)
    exec(open(r"E:\\path\\to\\fill_holes.py", encoding="utf-8").read())

或在独立脚本中:
    python fill_holes.py <input_raster> <output_raster>
"""

import arcpy
import sys
import os

def fill_raster_holes(in_raster, out_raster, max_iterations=5):
    """
    填充栅格中的空洞区域（NoData 或 0 值区域）

    参数:
        in_raster: 输入栅格路径
        out_raster: 输出栅格路径
        max_iterations: 最大迭代次数，用于填充较大的空洞

    返回:
        输出栅格路径
    """
    arcpy.AddMessage(f"开始填充栅格空洞: {in_raster}")

    # 检查输入栅格是否存在
    if not arcpy.Exists(in_raster):
        raise RuntimeError(f"输入栅格不存在: {in_raster}")

    # 获取栅格信息
    desc = arcpy.Describe(in_raster)
    arcpy.AddMessage(f"栅格范围: {desc.extent}")
    arcpy.AddMessage(f"像元大小: {desc.meanCellWidth}")

    # 创建临时工作空间
    temp_ws = arcpy.env.scratchGDB
    temp_raster = os.path.join(temp_ws, "temp_fill")

    # 第一次填充：处理 NoData 区域
    # 将 NoData 转为 0
    arcpy.AddMessage("步骤 1: 将 NoData 区域转为 0...")
    null_raster = arcpy.sa.IsNull(in_raster)
    filled_1 = arcpy.sa.Con(null_raster, 0, in_raster)

    # 第二次填充：使用焦点统计平滑边界并填充小空洞
    arcpy.AddMessage("步骤 2: 使用焦点统计填充空洞...")
    for i in range(max_iterations):
        arcpy.AddMessage(f"  迭代 {i + 1}/{max_iterations}...")
        # 使用矩形邻域进行平均计算
        neighborhood = arcpy.sa.NbrRectangle(3, 3, "CELL")
        focal_stats = arcpy.sa.FocalStatistics(
            filled_1,
            neighborhood,
            "MEAN",
            "NODATA"
        )
        # 用焦点统计结果填充空洞区域
        filled_1 = arcpy.sa.Con(arcpy.sa.IsNull(filled_1), focal_stats, filled_1)

    # 最终清理：确保所有空洞被填充
    arcpy.AddMessage("步骤 3: 最终清理...")
    final_raster = arcpy.sa.Con(arcpy.sa.IsNull(filled_1), focal_stats, filled_1)

    # 保存结果
    arcpy.AddMessage(f"保存结果到: {out_raster}")
    final_raster.save(out_raster)

    arcpy.AddMessage("填充完成!")
    return out_raster


def fill_with_min_value(in_raster, out_raster):
    """
    使用邻域最小值填充空洞（适用于建筑高程栅格）

    参数:
        in_raster: 输入栅格路径
        out_raster: 输出栅格路径
    """
    arcpy.AddMessage(f"使用最小值方法填充: {in_raster}")

    # 将 NoData 转为 0（假设高程 >= 0）
    null_raster = arcpy.sa.IsNull(in_raster)
    temp_raster = arcpy.sa.Con(null_raster, 0, in_raster)

    # 使用焦点统计（最小值）
    neighborhood = arcpy.sa.NbrRectangle(3, 3, "CELL")
    focal_min = arcpy.sa.FocalStatistics(temp_raster, neighborhood, "MINIMUM", "NODATA")

    # 迭代填充
    current = temp_raster
    for i in range(3):
        filled = arcpy.sa.Con(arcpy.sa.IsNull(current), focal_min, current)
        focal_min = arcpy.sa.FocalStatistics(filled, neighborhood, "MINIMUM", "NODATA")
        current = filled

    current.save(out_raster)
    arcpy.AddMessage("填充完成!")
    return out_raster


if __name__ == "__main__":
    # 命令行调用示例
    if len(sys.argv) >= 3:
        in_raster = sys.argv[1]
        out_raster = sys.argv[2]

        # 选择填充方法：0 = 标准填充, 1 = 最小值填充
        method = int(sys.argv[3]) if len(sys.argv) > 3 else 0

        if method == 1:
            fill_with_min_value(in_raster, out_raster)
        else:
            fill_raster_holes(in_raster, out_raster)
    else:
        print("用法: python fill_holes.py <输入栅格> <输出栅格> [方法: 0=标准, 1=最小值]")
