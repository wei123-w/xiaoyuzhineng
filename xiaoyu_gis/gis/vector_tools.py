from __future__ import annotations

import time
from pathlib import Path

import geopandas as gpd

from xiaoyu_gis.gis.result import GISResult


def _run(function, *args, **kwargs):
    started = time.perf_counter()
    try:
        output, summary, messages = function(*args, **kwargs)
        return GISResult(True, summary, str(output or ""), messages, time.perf_counter() - started)
    except Exception as exc:
        return GISResult(False, "GIS 处理未完成。", elapsed_seconds=time.perf_counter() - started,
                         error=f"{type(exc).__name__}: {exc}")


def _read(path):
    source = Path(path)
    if not source.is_file():
        raise FileNotFoundError(f"找不到输入数据：{source}")
    return gpd.read_file(source)


def inspect(input_path):
    def work():
        data = _read(input_path)
        info = [f"要素数量：{len(data)}", f"几何类型：{', '.join(map(str, data.geometry.geom_type.dropna().unique())) or '未知'}",
                f"坐标系：{data.crs or '未定义'}", f"字段：{', '.join(map(str, data.columns))}"]
        return "", "矢量数据读取成功。", info
    return _run(work)


def clip(input_path, mask_path, output_path):
    def work():
        source, mask = _read(input_path), _read(mask_path)
        if source.crs is None or mask.crs is None:
            raise ValueError("输入数据和裁剪边界都必须定义坐标系。")
        if source.crs != mask.crs:
            mask = mask.to_crs(source.crs)
        result = gpd.clip(source, mask)
        result.to_file(output_path)
        return output_path, f"裁剪完成，输出 {len(result)} 个要素。", [f"输入要素：{len(source)}", f"裁剪边界：{len(mask)}"]
    return _run(work)


def buffer(input_path, output_path, distance):
    def work():
        data = _read(input_path)
        if data.crs is None:
            raise ValueError("输入数据未定义坐标系，无法可靠计算缓冲距离。")
        distance_value = float(distance)
        if distance_value <= 0:
            raise ValueError("缓冲距离必须大于 0。")
        if data.crs.is_geographic:
            raise ValueError("当前数据使用地理坐标系。请先投影到以米或其他线性单位计量的坐标系。")
        result = data.copy()
        result.geometry = data.geometry.buffer(distance_value)
        result.to_file(output_path)
        return output_path, f"缓冲完成，输出 {len(result)} 个要素。", [f"距离：{distance_value}（数据坐标系单位）"]
    return _run(work)


def project(input_path, output_path, target_crs):
    def work():
        data = _read(input_path)
        if data.crs is None:
            raise ValueError("输入数据未定义坐标系，无法执行坐标转换。")
        result = data.to_crs(target_crs)
        result.to_file(output_path)
        return output_path, f"坐标转换完成，输出 {len(result)} 个要素。", [f"源坐标系：{data.crs}", f"目标坐标系：{result.crs}"]
    return _run(work)


def geometry_stats(input_path, output_path, unit="平方米"):
    def work():
        data = _read(input_path)
        if data.crs is None or data.crs.is_geographic:
            raise ValueError("面积和长度统计需要使用适当的投影坐标系，请先执行坐标转换。")
        result = data.copy()
        divisor = 10000.0 if unit == "公顷" else (666.6666666667 if unit == "亩" else 1.0)
        result["几何面积_" + unit] = result.geometry.area / divisor
        result["几何长度_坐标单位"] = result.geometry.length
        result.to_file(output_path)
        return output_path, f"已为 {len(result)} 个要素计算面积和长度。", [f"面积单位：{unit}", f"坐标系：{data.crs}"]
    return _run(work)


def export(input_path, output_path, output_format=""):
    def work():
        data = _read(input_path)
        suffix = Path(output_path).suffix.lower()
        drivers = {".gpkg": "GPKG", ".shp": "ESRI Shapefile", ".geojson": "GeoJSON", ".json": "GeoJSON"}
        driver = output_format or drivers.get(suffix)
        if not driver:
            raise ValueError("输出扩展名暂不支持，请选择 GPKG、SHP 或 GeoJSON。")
        data.to_file(output_path, driver=driver)
        return output_path, f"格式导出完成，输出 {len(data)} 个要素。", [f"格式：{driver}"]
    return _run(work)


def check(input_path):
    def work():
        data = _read(input_path)
        issues = []
        if data.crs is None:
            issues.append("缺少坐标系")
        empty = int(data.geometry.is_empty.sum())
        invalid = int((~data.geometry.is_valid).sum())
        nulls = int(data.geometry.isna().sum())
        if empty: issues.append(f"空几何：{empty}")
        if invalid: issues.append(f"无效几何：{invalid}")
        if nulls: issues.append(f"空几何值：{nulls}")
        return "", "基础检查完成。" + ("发现问题。" if issues else "未发现列出的基础问题。"), [f"要素数量：{len(data)}", *(issues or ["坐标系、空几何和几何有效性检查通过"])]
    return _run(work)


def merge(input_paths, output_path):
    def work():
        import pandas as pd
        paths = [str(Path(path)) for path in input_paths]
        if len(paths) < 2:
            raise ValueError("合并至少需要两个输入文件。")
        layers = [_read(path) for path in paths]
        base_crs = layers[0].crs
        if any(layer.crs != base_crs for layer in layers):
            if base_crs is None or any(layer.crs is None for layer in layers):
                raise ValueError("输入数据坐标系不一致或缺失，无法安全合并。")
            layers = [layer.to_crs(base_crs) for layer in layers]
        geometry = layers[0].geometry.name
        layers = [layer if layer.geometry.name == geometry else layer.rename_geometry(geometry) for layer in layers]
        result = gpd.GeoDataFrame(pd.concat(layers, ignore_index=True, sort=False), geometry=geometry, crs=base_crs)
        result.to_file(output_path)
        return output_path, f"合并完成，共输出 {len(result)} 个要素。", [f"输入文件：{len(paths)}", f"输出字段：{len(result.columns)}"]
    return _run(work)


def dissolve(input_path, output_path, by=None):
    def work():
        data = _read(input_path)
        if by and by not in data.columns:
            raise ValueError(f"找不到融合字段：{by}")
        result = data.dissolve(by=by, as_index=False) if by else data.dissolve(as_index=False)
        result.to_file(output_path)
        return output_path, f"融合完成，输出 {len(result)} 个要素。", [f"融合字段：{by or '全部要素'}"]
    return _run(work)


def spatial_join(left_path, right_path, output_path, predicate="intersects"):
    def work():
        left, right = _read(left_path), _read(right_path)
        if left.crs is None or right.crs is None:
            raise ValueError("空间连接的两个图层都必须定义坐标系。")
        if left.crs != right.crs:
            right = right.to_crs(left.crs)
        if predicate not in {"intersects", "within", "contains", "touches", "overlaps", "crosses"}:
            raise ValueError(f"不支持的空间关系：{predicate}")
        result = gpd.sjoin(left, right, how="left", predicate=predicate)
        result.to_file(output_path)
        return output_path, f"空间连接完成，输出 {len(result)} 个要素。", [f"空间关系：{predicate}", f"目标图层要素：{len(left)}", f"连接图层要素：{len(right)}"]
    return _run(work)
