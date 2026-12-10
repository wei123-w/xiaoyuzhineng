from __future__ import annotations

import json
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QWidget, QVBoxLayout, QHBoxLayout, QFormLayout, QLabel, QListWidget, QListWidgetItem, QLineEdit, QComboBox, QTextEdit, QPushButton, QMessageBox, QSplitter, QFileDialog


class WorkflowsPage(QWidget):
    def __init__(self, database, registry, task_runner):
        super().__init__()
        self.database, self.registry, self.runner = database, registry, task_runner
        self.workflow_id = None
        self._steps = []
        self._run_queue = []
        self._run_results = []
        self._run_outputs = []
        self._run_cancelled = False
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.addWidget(QLabel("GIS 工作流", objectName="title"))
        layout.addWidget(QLabel("工作流按顺序运行注册的 GIS 工具；每一步均需确认参数，支持的工具和参数以工具注册表为准。", objectName="muted"))
        splitter = QSplitter()
        library = QWidget()
        library_layout = QVBoxLayout(library)
        self.search = QLineEdit()
        self.search.setPlaceholderText("搜索工作流…")
        self.search.textChanged.connect(self.refresh)
        library_layout.addWidget(self.search)
        self.list = QListWidget()
        self.list.currentRowChanged.connect(self.load_workflow)
        library_layout.addWidget(self.list, 1)
        library_actions = QHBoxLayout()
        self.import_button = QPushButton("导入")
        self.import_button.clicked.connect(self.import_workflow)
        self.export_button = QPushButton("导出")
        self.export_button.clicked.connect(self.export_workflow)
        self.copy_button = QPushButton("复制")
        self.copy_button.clicked.connect(self.copy_workflow)
        library_actions.addWidget(self.import_button)
        library_actions.addWidget(self.export_button)
        library_actions.addWidget(self.copy_button)
        library_layout.addLayout(library_actions)
        editor = QWidget()
        right = QVBoxLayout(editor)
        form = QFormLayout()
        self.name = QLineEdit()
        self.description = QLineEdit()
        form.addRow("名称", self.name)
        form.addRow("说明", self.description)
        right.addLayout(form)
        row = QHBoxLayout()
        self.tool = QComboBox()
        for item in registry.available_tools():
            self.tool.addItem(item["title"], item["name"])
        add_step = QPushButton("添加步骤")
        add_step.clicked.connect(self.add_step)
        remove_step = QPushButton("删除选中步骤")
        remove_step.clicked.connect(self.remove_step)
        up_step = QPushButton("上移")
        up_step.clicked.connect(lambda: self.move_step(-1))
        down_step = QPushButton("下移")
        down_step.clicked.connect(lambda: self.move_step(1))
        copy_step = QPushButton("复制步骤")
        copy_step.clicked.connect(self.copy_step)
        row.addWidget(self.tool, 1)
        row.addWidget(add_step)
        row.addWidget(remove_step)
        row.addWidget(up_step)
        row.addWidget(down_step)
        row.addWidget(copy_step)
        right.addLayout(row)
        self.steps = QListWidget()
        self.steps.currentRowChanged.connect(self.show_step)
        right.addWidget(self.steps, 1)
        right.addWidget(QLabel("当前步骤参数（JSON；路径字段可填写 ${上一步输出}）"))
        self.params = QTextEdit()
        self.params.setPlaceholderText('{"input_path":"...","output_path":"..."}')
        self.params.setMaximumHeight(130)
        right.addWidget(self.params)
        actions = QHBoxLayout()
        for label, callback in (("新建", self.new_workflow), ("保存", self.save_workflow), ("运行", self.run_workflow), ("删除", self.delete_workflow)):
            button = QPushButton(label, objectName="primary" if label == "运行" else "")
            button.clicked.connect(callback)
            actions.addWidget(button)
        right.addLayout(actions)
        self.output = QTextEdit(readOnly=True)
        self.output.setMaximumHeight(130)
        self.output.setPlaceholderText("逐步执行结果会显示在这里。")
        right.addWidget(self.output)
        splitter.addWidget(library)
        splitter.addWidget(editor)
        splitter.setSizes([250, 850])
        layout.addWidget(splitter, 1)
        self.refresh()

    def refresh(self):
        selected = self.workflow_id
        query = self.search.text().strip().casefold() if hasattr(self, "search") else ""
        records = self.database.list_workflows()
        self.list.clear()
        for item in records:
            if query and query not in (item["name"] + " " + item["description"]).casefold():
                continue
            row = QListWidgetItem(item["name"] + "\n" + (item["description"] or "暂无说明"))
            row.setData(Qt.ItemDataRole.UserRole, item["id"])
            self.list.addItem(row)
        if selected:
            for i in range(self.list.count()):
                if self.list.item(i).data(Qt.ItemDataRole.UserRole) == selected:
                    self.list.setCurrentRow(i)
                    break

    def load_workflow(self, row):
        if row < 0 or row >= self.list.count():
            return
        self.workflow_id = self.list.item(row).data(Qt.ItemDataRole.UserRole)
        record = next((item for item in self.database.list_workflows() if item["id"] == self.workflow_id), None)
        if not record:
            return
        self.name.setText(record["name"])
        self.description.setText(record["description"])
        self._steps = json.loads(record["definition"])
        self.refresh_steps()

    def refresh_steps(self):
        self.steps.clear()
        titles = {item["name"]: item["title"] for item in self.registry.available_tools()}
        for index, step in enumerate(self._steps, 1):
            summary = ", ".join(f"{key}={value}" for key, value in step["params"].items())
            self.steps.addItem(f"{index}. {titles.get(step['tool'], step['tool'])}\n{summary or '待配置参数'}")
        if self._steps:
            self.steps.setCurrentRow(0)

    def show_step(self, row):
        if 0 <= row < len(self._steps):
            self.params.setPlainText(json.dumps(self._steps[row]["params"], ensure_ascii=False, indent=2))

    def _store_current_params(self):
        row = self.steps.currentRow()
        if row < 0:
            return True
        try:
            params = json.loads(self.params.toPlainText() or "{}")
            if not isinstance(params, dict):
                raise ValueError("参数必须是 JSON 对象。")
            self._steps[row]["params"] = params
            return True
        except Exception as exc:
            QMessageBox.warning(self, "参数格式错误", str(exc))
            return False

    def add_step(self):
        if not self._store_current_params():
            return
        name = self.tool.currentData()
        self._steps.append({"tool": name, "params": {}})
        self.refresh_steps()
        self.steps.setCurrentRow(len(self._steps) - 1)

    def remove_step(self):
        row = self.steps.currentRow()
        if 0 <= row < len(self._steps):
            self._steps.pop(row)
            self.refresh_steps()

    def move_step(self, offset):
        row = self.steps.currentRow()
        target = row + offset
        if row < 0 or not 0 <= target < len(self._steps) or not self._store_current_params():
            return
        self._steps[row], self._steps[target] = self._steps[target], self._steps[row]
        self.refresh_steps()
        self.steps.setCurrentRow(target)

    def copy_step(self):
        row = self.steps.currentRow()
        if row < 0 or not self._store_current_params():
            return
        self._steps.insert(row + 1, json.loads(json.dumps(self._steps[row], ensure_ascii=False)))
        self.refresh_steps()
        self.steps.setCurrentRow(row + 1)

    def copy_workflow(self):
        if not self.workflow_id:
            return
        if not self._store_current_params():
            return
        copied = self.database.save_workflow(None, self.name.text().strip() + " 副本", self.description.text(), json.dumps(self._steps, ensure_ascii=False))
        self.workflow_id = copied
        self.refresh()

    def export_workflow(self):
        if not self.workflow_id:
            QMessageBox.information(self, "尚未选择工作流", "请选择要导出的工作流。")
            return
        if not self._store_current_params():
            return
        path, _ = QFileDialog.getSaveFileName(self, "导出工作流", f"{self.name.text()}.json", "JSON 文件 (*.json)")
        if not path:
            return
        payload = {"format_version": 1, "workflow": {"name": self.name.text().strip(), "description": self.description.text().strip(), "steps": self._steps}}
        try:
            Path(path).write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
            QMessageBox.information(self, "导出完成", "工作流配置已导出。")
        except OSError as exc:
            QMessageBox.warning(self, "导出失败", str(exc))

    def import_workflow(self):
        path, _ = QFileDialog.getOpenFileName(self, "导入工作流", "", "JSON 文件 (*.json)")
        if not path:
            return
        try:
            payload = json.loads(Path(path).read_text(encoding="utf-8"))
            if not isinstance(payload, dict) or payload.get("format_version") != 1 or not isinstance(payload.get("workflow"), dict):
                raise ValueError("工作流文件格式不受支持。")
            data = payload["workflow"]
            name, description, steps = data.get("name"), data.get("description", ""), data.get("steps")
            if not isinstance(name, str) or not name.strip() or not isinstance(description, str) or not isinstance(steps, list) or not steps:
                raise ValueError("工作流名称、说明或步骤列表格式不正确。")
            for index, step in enumerate(steps, 1):
                if not isinstance(step, dict) or not isinstance(step.get("tool"), str) or not isinstance(step.get("params"), dict):
                    raise ValueError(f"第 {index} 步结构不正确。")
                try:
                    self.registry.validate(step["tool"], step["params"])
                except ValueError as exc:
                    raise ValueError(f"第 {index} 步校验失败：{exc}") from exc
            self.workflow_id = self.database.save_workflow(None, name, description, json.dumps(steps, ensure_ascii=False))
            self.refresh()
            QMessageBox.information(self, "导入完成", "工作流已作为新记录导入。")
        except (OSError, UnicodeError, json.JSONDecodeError, ValueError, TypeError) as exc:
            QMessageBox.warning(self, "导入失败", str(exc))

    def new_workflow(self):
        self.workflow_id = None
        self.name.clear()
        self.description.clear()
        self._steps = []
        self.refresh_steps()
        self.list.clearSelection()

    def save_workflow(self):
        if not self._store_current_params():
            return
        try:
            if not self._steps:
                raise ValueError("请至少添加一个 GIS 工具步骤。")
            for step in self._steps:
                if not self.registry.get(step["tool"]):
                    raise ValueError(f"工作流包含未注册工具：{step['tool']}")
            self.workflow_id = self.database.save_workflow(self.workflow_id, self.name.text(), self.description.text(), json.dumps(self._steps, ensure_ascii=False))
            self.refresh()
        except Exception as exc:
            QMessageBox.warning(self, "保存失败", str(exc))

    def run_workflow(self):
        if not self._store_current_params():
            return
        if not self._steps:
            QMessageBox.information(self, "工作流为空", "请先添加并保存步骤。")
            return
        if not self.workflow_id:
            self.save_workflow()
        if not self.workflow_id:
            return
        issues = self._preflight()
        if issues:
            QMessageBox.warning(self, "运行前检查未通过", "\n".join(issues))
            return
        self._run_queue = list(self._steps)
        self._run_results = []
        self._run_outputs = []
        self._run_cancelled = False
        self.task_id = self.database.start_task("工作流：" + self.name.text(), str(len(self._run_queue)) + " 个步骤")
        self.output.setPlainText("工作流已启动。")
        self._run_next()

    def _run_next(self):
        if not self._run_queue:
            summary = "\n\n".join(self._run_results)
            self.output.setPlainText(summary or "工作流没有步骤。")
            failed = any(line.startswith("失败") for line in self._run_results)
            state = "已取消" if self._run_cancelled else ("失败" if failed else "成功")
            self.database.finish_task(self.task_id, state, summary)
            return
        step_number = len(self._run_results) + 1
        step = self._run_queue.pop(0)
        definition = self.registry.get(step["tool"])
        if not definition:
            self._run_results.append(f"失败：步骤 {step_number} 的工具未注册。")
            self._run_next()
            return
        from xiaoyu_gis.ui.dialogs.confirm_tool import confirm_tool
        params = dict(step["params"])
        for field in definition["fields"]:
            value = params.get(field["name"])
            if field.get("file_role") == "input" and value == "${上一步输出}":
                if not self._run_outputs:
                    self._run_results.append(f"失败：步骤 {step_number} 引用了不存在的上一步输出。")
                    self._run_queue.clear()
                    self._run_next()
                    return
                params[field["name"]] = self._run_outputs[-1]
        if not confirm_tool(self, definition["title"], params, params.get("output_path", "")):
            self._run_cancelled = True
            self._run_results.append(f"取消：步骤 {step_number}，后续步骤未执行。")
            self._run_queue.clear()
            self._run_next()
            return
        self.output.append(f"正在执行步骤 {step_number}：{definition['title']}")
        self.runner.run_gis(self.registry, step["tool"], params, lambda result, n=step_number: self._step_complete(n, result))

    def _step_complete(self, number, result):
        state = "完成" if result.success else "失败"
        self._run_results.append(f"{state}：步骤 {number}\n{result.to_text()}")
        if result.success and result.output_path:
            self._run_outputs.append(result.output_path)
        if not result.success:
            self._run_queue.clear()
        self._run_next()

    def _preflight(self):
        issues = []
        outputs = set()
        for number, step in enumerate(self._steps, 1):
            definition = self.registry.get(step.get("tool"))
            if not definition:
                issues.append(f"第 {number} 步：工具未注册。")
                continue
            try:
                self.registry.validate(step["tool"], step.get("params", {}))
            except ValueError as exc:
                issues.append(f"第 {number} 步：{exc}")
                continue
            for field in definition["fields"]:
                value = step["params"].get(field["name"])
                if not value:
                    continue
                paths = value if isinstance(value, list) else [value]
                for raw_path in paths:
                    if raw_path == "${上一步输出}" and field.get("file_role") == "input":
                        if number == 1:
                            issues.append(f"第 {number} 步：第一步不能引用上一步输出。")
                        continue
                    path = Path(str(raw_path))
                    if field.get("file_role") == "input" and not path.is_file():
                        issues.append(f"第 {number} 步：找不到输入文件 {path}")
                    if field.get("file_role") == "output":
                        normalized = str(path.resolve()).casefold()
                        if path.exists():
                            issues.append(f"第 {number} 步：输出文件已存在 {path}")
                        if normalized in outputs:
                            issues.append(f"第 {number} 步：输出路径与之前步骤重复。")
                        outputs.add(normalized)
        return issues

    def delete_workflow(self):
        if not self.workflow_id:
            return
        if QMessageBox.question(self, "删除工作流", "确定删除此工作流吗？") != QMessageBox.StandardButton.Yes:
            return
        self.database.delete_workflow(self.workflow_id)
        self.new_workflow()
        self.refresh()
