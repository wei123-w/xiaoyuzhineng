from __future__ import annotations

from xiaoyu_gis.gis import vector_tools


def field(name, title, kind="string", required=False, description="", **options):
    return {"name": name, "title": title, "type": kind, "required": required,
            "description": description, **options}


class ToolRegistry:
    def __init__(self):
        self._tools = {
            "inspect_vector": self._tool("读取矢量信息", "读取要素数量、坐标系、几何类型和字段。", "数据查看", [
                field("input_path", "输入数据", "file", True, "选择要读取的矢量文件。", file_role="input")], ["input_path"],
                lambda p: vector_tools.inspect(p["input_path"])),
            "clip": self._tool("矢量裁剪", "使用面边界裁剪矢量数据。", "矢量处理", [
                field("input_path", "输入数据", "file", True, file_role="input"),
                field("mask_path", "裁剪边界", "file", True, "面要素图层。", file_role="input"),
                field("output_path", "输出文件", "file", True, file_role="output")], ["input_path", "mask_path", "output_path"],
                lambda p: vector_tools.clip(p["input_path"], p["mask_path"], p["output_path"])),
            "buffer": self._tool("缓冲区", "按数据坐标系线性单位创建缓冲区。", "矢量处理", [
                field("input_path", "输入数据", "file", True, file_role="input"),
                field("distance", "缓冲距离", "number", True, "距离单位与输入数据坐标系一致。", minimum=0.000001, default=100),
                field("output_path", "输出文件", "file", True, file_role="output")], ["input_path", "output_path", "distance"],
                lambda p: vector_tools.buffer(p["input_path"], p["output_path"], p["distance"])),
            "project": self._tool("坐标转换", "将矢量数据转换到目标坐标系。", "坐标系", [
                field("input_path", "输入数据", "file", True, file_role="input"),
                field("target_crs", "目标坐标系", "string", True, "可填写 EPSG 代码或 CRS 定义。", default="EPSG:4326"),
                field("output_path", "输出文件", "file", True, file_role="output")], ["input_path", "output_path", "target_crs"],
                lambda p: vector_tools.project(p["input_path"], p["output_path"], p["target_crs"])),
            "geometry_stats": self._tool("面积长度计算", "为投影坐标数据增加面积和长度字段。", "属性计算", [
                field("input_path", "输入数据", "file", True, file_role="input"),
                field("unit", "面积单位", "choice", False, options=["平方米", "公顷", "亩"], default="平方米"),
                field("output_path", "输出文件", "file", True, file_role="output")], ["input_path", "output_path"],
                lambda p: vector_tools.geometry_stats(p["input_path"], p["output_path"], p.get("unit", "平方米"))),
            "export_vector": self._tool("矢量格式导出", "导出为 GeoPackage、Shapefile 或 GeoJSON。", "数据转换", [
                field("input_path", "输入数据", "file", True, file_role="input"),
                field("output_path", "输出文件", "file", True, file_role="output")], ["input_path", "output_path"],
                lambda p: vector_tools.export(p["input_path"], p["output_path"])),
            "check_vector": self._tool("基础数据检查", "检查坐标系、空几何和无效几何。", "数据检查", [
                field("input_path", "输入数据", "file", True, file_role="input")], ["input_path"],
                lambda p: vector_tools.check(p["input_path"])),
            "merge_vectors": self._tool("合并矢量", "合并多个结构兼容的矢量文件；坐标系统一到第一个文件。", "数据转换", [
                field("input_paths", "输入数据（可多选）", "files", True, file_role="input"),
                field("output_path", "输出文件", "file", True, file_role="output")], ["input_paths", "output_path"],
                lambda p: vector_tools.merge(p["input_paths"], p["output_path"])),
            "dissolve": self._tool("按字段融合", "按属性字段融合相邻或相同类别的要素。", "矢量处理", [
                field("input_path", "输入数据", "file", True, file_role="input"),
                field("by", "融合字段", "string", False, "留空时将所有要素融合为一个结果。"),
                field("output_path", "输出文件", "file", True, file_role="output")], ["input_path", "output_path"],
                lambda p: vector_tools.dissolve(p["input_path"], p["output_path"], p.get("by") or None)),
            "spatial_join": self._tool("空间连接", "按空间关系将右侧图层属性连接到左侧图层。", "空间分析", [
                field("left_path", "目标图层", "file", True, file_role="input"),
                field("right_path", "连接图层", "file", True, file_role="input"),
                field("predicate", "空间关系", "choice", True, options=["intersects", "within", "contains", "touches", "overlaps", "crosses"], default="intersects"),
                field("output_path", "输出文件", "file", True, file_role="output")], ["left_path", "right_path", "output_path"],
                lambda p: vector_tools.spatial_join(p["left_path"], p["right_path"], p["output_path"], p.get("predicate", "intersects"))),
        }

    @staticmethod
    def _tool(title, description, category, fields, required, run):
        properties = {item["name"]: ("number" if item["type"] == "number" else "array" if item["type"] == "files" else "string") for item in fields}
        return {"title": title, "description": description, "category": category, "fields": fields,
                "required": required, "properties": properties, "run": run}

    def available_tools(self):
        return [{"name": name, "title": item["title"], "description": item["description"],
                 "category": item["category"], "fields": item["fields"]} for name, item in self._tools.items()]

    def unavailable_reasons(self):
        reasons = []
        try:
            import geopandas
            import shapely
            _ = geopandas, shapely
        except Exception as exc:
            reasons.append(f"GIS 矢量工具不可用：{exc}")
        return reasons

    def get(self, name):
        return self._tools.get(name)

    def schemas(self):
        return [{"type": "function", "function": {"name": name, "description": item["description"], "parameters": {
            "type": "object", "properties": {key: {"type": typ, **({"items": {"type": "string"}} if typ == "array" else {})} for key, typ in item["properties"].items()},
            "required": item["required"], "additionalProperties": False}}} for name, item in self._tools.items()]

    def validate(self, name, params):
        item = self.get(name)
        if not item:
            raise ValueError(f"未注册的工具：{name}")
        if not isinstance(params, dict):
            raise ValueError("工具参数必须是对象。")
        unknown = set(params) - set(item["properties"])
        missing = set(item["required"]) - set(params)
        if unknown or missing:
            raise ValueError(f"参数不符合工具要求；缺少：{sorted(missing)}，未知：{sorted(unknown)}")
        by_name = {entry["name"]: entry for entry in item["fields"]}
        for key, value in params.items():
            if key in ("input_path", "mask_path", "left_path", "right_path", "output_path") and not str(value).strip():
                raise ValueError(f"参数 {key} 不能为空。")
            if key == "input_paths" and (not isinstance(value, list) or len(value) < 2 or any(not str(path).strip() for path in value)):
                raise ValueError("合并矢量至少需要选择两个输入文件。")
            definition = by_name[key]
            if definition["type"] == "choice" and value not in definition.get("options", []):
                raise ValueError(f"参数 {definition['title']} 的选项无效。")
            if definition["type"] == "number":
                try:
                    numeric = float(value)
                except (TypeError, ValueError) as exc:
                    raise ValueError(f"参数 {definition['title']} 必须是数字。") from exc
                if numeric < float(definition.get("minimum", -1e12)) or numeric > float(definition.get("maximum", 1e12)):
                    raise ValueError(f"参数 {definition['title']} 超出允许范围。")
        return item

    def execute(self, name, params):
        item = self.validate(name, params)
        return item["run"](params)
