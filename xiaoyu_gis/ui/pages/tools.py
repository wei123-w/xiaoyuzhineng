from __future__ import annotations

import json
import os
from pathlib import Path

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDoubleSpinBox, QFileDialog, QFormLayout, QFrame,
    QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QMessageBox,
    QPushButton, QScrollArea, QSplitter, QTextEdit, QVBoxLayout, QWidget,
)


class ToolsPage(QWidget):
    def __init__(self, registry, task_runner):
        super().__init__()
        self.registry = registry
        self.task_runner = task_runner
        self.database = None
        self._definitions = []
        self._fields = {}
        self._current_name = None
        root = QVBoxLayout(self)
        root.setContentsMargins(18, 16, 18, 16)
        root.setSpacing(9)
        root.addWidget(QLabel("GIS 工具箱", objectName="title"))
        root.addWidget(QLabel("本地矢量分析工具。参数按工具定义生成，执行前会检查输入和输出。", objectName="muted"))
        splitter = QSplitter(Qt.Orientation.Horizontal)
        library = QFrame(objectName="toolLibrary")
        left = QVBoxLayout(library)
        left.setContentsMargins(10, 10, 10, 10)
        left.addWidget(QLabel("工具目录", objectName="section"))
        self.search = QLineEdit()
        self.search.setPlaceholderText("搜索工具名称或说明…")
        self.search.textChanged.connect(self.refresh_tools)
        left.addWidget(self.search)
        self.category = QComboBox()
        self.category.addItem("全部分类", "全部分类")
        self.category.currentIndexChanged.connect(self.refresh_tools)
        left.addWidget(self.category)
        self.tools = QListWidget()
        self.tools.currentRowChanged.connect(self.select_tool)
        left.addWidget(self.tools, 1)
        self.favorite = QPushButton("☆ 收藏工具")
        self.favorite.clicked.connect(self.toggle_favorite)
        left.addWidget(self.favorite)
        splitter.addWidget(library)

        details = QFrame(objectName="toolDetails")
        right = QVBoxLayout(details)
        right.setContentsMargins(16, 12, 16, 12)
        self.tool_title = QLabel("选择一个工具", objectName="section")
        right.addWidget(self.tool_title)
        self.tool_description = QLabel("工具说明将显示在这里。", objectName="muted")
        self.tool_description.setWordWrap(True)
        right.addWidget(self.tool_description)
        self.status = QLabel("", objectName="muted")
        right.addWidget(self.status)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        form_host = QWidget()
        self.form = QFormLayout(form_host)
        self.form.setVerticalSpacing(10)
        self.form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)
        scroll.setWidget(form_host)
        right.addWidget(scroll, 1)
        self.execute = QPushButton("查看参数并执行…", objectName="primary")
        self.execute.clicked.connect(self.request_run)
        right.addWidget(self.execute)
        self.result = QTextEdit(readOnly=True)
        self.result.setMaximumHeight(190)
        self.result.setPlaceholderText("执行摘要、警告和输出位置会显示在这里。")
        right.addWidget(self.result)
        splitter.addWidget(details)
        splitter.setSizes([330, 760])
        root.addWidget(splitter, 1)
        self._definitions = registry.available_tools()
        for item in self._definitions:
            if self.category.findData(item["category"]) < 0:
                self.category.addItem(item["category"], item["category"])
        reasons = registry.unavailable_reasons()
        if reasons:
            self.status.setText("；".join(reasons))
        self.refresh_tools()
        if self.tools.count():
            self.tools.setCurrentRow(0)

    def _favorites(self):
        if not self.database:
            return []
        try:
            value = json.loads(self.database.get_setting("favorite_tools", "[]"))
            return value if isinstance(value, list) else []
        except (TypeError, json.JSONDecodeError):
            return []

    def refresh_tools(self, *_):
        query = self.search.text().strip().casefold()
        category = self.category.currentData()
        favorites = set(self._favorites())
        recent = []
        if self.database:
            try:
                recent = json.loads(self.database.get_setting("recent_tools", "[]"))
            except (TypeError, json.JSONDecodeError):
                recent = []
        self.tools.blockSignals(True)
        self.tools.clear()
        definitions = sorted(self._definitions, key=lambda item: (item["name"] not in favorites, recent.index(item["name"]) if item["name"] in recent else 999, item["title"]))
        for item in definitions:
            if category != "全部分类" and item["category"] != category:
                continue
            if query and query not in (item["title"] + " " + item["description"]).casefold():
                continue
            row = QListWidgetItem(f"{item['title']}　·　{item['category']}\n{item['description']}")
            row.setData(Qt.ItemDataRole.UserRole, item["name"])
            row.setToolTip(item["description"])
            self.tools.addItem(row)
        self.tools.blockSignals(False)
        if self.tools.count():
            self.tools.setCurrentRow(0)
        else:
            self.select_tool(-1)

    def _clear_form(self):
        self._fields.clear()
        while self.form.count():
            item = self.form.takeAt(0)
            widget = item.widget()
            if widget:
                widget.deleteLater()

    def select_tool(self, row):
        if row < 0 or row >= self.tools.count():
            self._current_name = None
            self.tool_title.setText("没有匹配的工具" if not self.tools.count() else "选择一个工具")
            self.tool_description.clear()
            self._clear_form()
            return
        name = self.tools.item(row).data(Qt.ItemDataRole.UserRole)
        definition = self.registry.get(name)
        if not definition:
            return
        self._current_name = name
        self.tool_title.setText(definition["title"])
        self.tool_description.setText(definition["description"])
        self._clear_form()
        for field in definition["fields"]:
            widget = self._make_field(field)
            self._fields[field["name"]] = widget
            label = field["title"] + (" *" if field["required"] else "")
            if field.get("description"):
                widget.setToolTip(field["description"])
            self.form.addRow(label, widget)
        self.favorite.setText("★ 已收藏" if name in self._favorites() else "☆ 收藏工具")
        self.status.setText(f"共 {len(definition['fields'])} 个参数；标有 * 的为必填项。")

    def _make_field(self, field):
        kind = field["type"]
        if kind == "choice":
            widget = QComboBox()
            widget.addItems(field.get("options", []))
            if field.get("default") is not None:
                widget.setCurrentText(str(field["default"]))
            return widget
        if kind == "number":
            widget = QDoubleSpinBox()
            widget.setRange(float(field.get("minimum", -1e12)), float(field.get("maximum", 1e12)))
            widget.setDecimals(4)
            widget.setValue(float(field.get("default", 0)))
            return widget
        if kind == "boolean":
            widget = QCheckBox()
            widget.setChecked(bool(field.get("default", False)))
            return widget
        row = QHBoxLayout()
        editor = QLineEdit()
        editor.setPlaceholderText(field.get("description") or field["title"])
        editor.setText(str(field.get("default", "")))
        if kind == "files":
            editor.textChanged.connect(lambda _text, target=editor: target.setProperty("paths", []))
        row.addWidget(editor, 1)
        if kind in ("file", "files"):
            button = QPushButton("选择…")
            button.clicked.connect(lambda _=False, item=field, target=editor: self._choose_path(item, target))
            row.addWidget(button)
        container = QWidget()
        container.setLayout(row)
        container.editor = editor
        container.kind = kind
        return container

    def _choose_path(self, field, editor):
        filters = "矢量数据 (*.shp *.gpkg *.geojson *.json *.fgb);;所有文件 (*.*)"
        if field["type"] == "files":
            paths, _ = QFileDialog.getOpenFileNames(self, "选择多个矢量文件", "", filters)
            if paths:
                editor.setText("；".join(paths))
                editor.setProperty("paths", paths)
        elif field.get("file_role") == "output":
            directory = self.database.get_setting("default_output_directory", "") if self.database else ""
            suffix = self.database.get_setting("default_vector_format", ".gpkg") if self.database else ".gpkg"
            suffix = suffix if suffix in (".gpkg", ".shp", ".geojson") else ".gpkg"
            filters = {".gpkg": "GeoPackage (*.gpkg)", ".shp": "Shapefile (*.shp)", ".geojson": "GeoJSON (*.geojson)"}
            path, selected_filter = QFileDialog.getSaveFileName(self, "选择输出文件", str(Path(directory or Path.home()) / ("gis_output" + suffix)),
                                                                 ";;".join(filters.values()), filters[suffix])
            if path:
                selected_suffix = next((extension for extension, description in filters.items() if description == selected_filter), suffix)
                if Path(path).suffix.lower() != selected_suffix:
                    path = str(Path(path).with_suffix(selected_suffix))
                editor.setText(path)
        else:
            path, _ = QFileDialog.getOpenFileName(self, "选择矢量数据", "", filters)
            if path:
                editor.setText(path)

    def _collect_params(self):
        params = {}
        definition = self.registry.get(self._current_name)
        for field in definition["fields"]:
            name = field["name"]
            widget = self._fields[name]
            if field["type"] == "choice":
                value = widget.currentText()
            elif field["type"] == "number":
                value = widget.value()
            elif field["type"] == "boolean":
                value = widget.isChecked()
            else:
                editor = widget.editor
                value = editor.property("paths") or [part.strip() for part in editor.text().replace("；", ";").split(";") if part.strip()] if field["type"] == "files" else editor.text().strip()
            if field["required"] and (not value or isinstance(value, list) and not value):
                raise ValueError(f"请填写必填参数：{field['title']}")
            if value not in (None, "", []):
                params[name] = value
        return params

    def toggle_favorite(self):
        if not self.database or not self._current_name:
            QMessageBox.information(self, "尚未连接数据库", "当前无法保存收藏设置。")
            return
        favorites = self._favorites()
        if self._current_name in favorites:
            favorites.remove(self._current_name)
        else:
            favorites.append(self._current_name)
        self.database.set_setting("favorite_tools", json.dumps(favorites, ensure_ascii=False))
        self.favorite.setText("★ 已收藏" if self._current_name in favorites else "☆ 收藏工具")
        self.refresh_tools()

    def _record_recent(self, name):
        if not self.database:
            return
        try:
            recent = json.loads(self.database.get_setting("recent_tools", "[]"))
        except (TypeError, json.JSONDecodeError):
            recent = []
        recent = [name] + [item for item in recent if item != name]
        self.database.set_setting("recent_tools", json.dumps(recent[:8], ensure_ascii=False))

    def request_run(self):
        if not self._current_name:
            return
        from xiaoyu_gis.ui.dialogs.confirm_tool import confirm_tool
        definition = self.registry.get(self._current_name)
        try:
            params = self._collect_params()
            self.registry.validate(self._current_name, params)
            for field in definition["fields"]:
                if field.get("file_role") == "input":
                    value = params.get(field["name"], [])
                    for path in value if isinstance(value, list) else [value]:
                        if not Path(path).is_file():
                            raise ValueError(f"找不到输入文件：{path}")
            output = params.get("output_path", "")
            if output and os.path.exists(output):
                raise ValueError("输出文件已存在。请选择新的输出路径，工具箱不会自动覆盖已有文件。")
        except (ValueError, OSError) as exc:
            QMessageBox.warning(self, "参数检查未通过", str(exc))
            return
        if confirm_tool(self, definition["title"], params, output if "output" in locals() else ""):
            self.execute.setEnabled(False)
            self.result.setPlainText("正在执行…")
            self._record_recent(self._current_name)
            self.task_id = self.database.start_task(definition["title"], str(params)) if self.database else None
            self.task_runner.run_gis(self.registry, self._current_name, params, self._complete)

    def _complete(self, result):
        self.execute.setEnabled(True)
        self.result.setPlainText(result.to_text())
        if self.database and getattr(self, "task_id", None):
            self.database.finish_task(self.task_id, "成功" if result.success else "失败", result.to_text(), result.output_path, result.error)
        if result.success and result.output_path and Path(result.output_path).exists():
            answer = QMessageBox.question(self, "处理完成", f"输出已保存：\n{result.output_path}\n\n是否打开输出文件所在文件夹？")
            if answer == QMessageBox.StandardButton.Yes:
                QDesktopServices.openUrl(QUrl.fromLocalFile(str(Path(result.output_path).parent)))
