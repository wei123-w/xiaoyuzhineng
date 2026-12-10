from __future__ import annotations

import json
import os
from pathlib import Path

from PySide6.QtWidgets import QWidget, QVBoxLayout, QHBoxLayout, QLabel, QLineEdit, QComboBox, QListWidget, QTextEdit, QSplitter, QPushButton, QMessageBox
from PySide6.QtCore import Qt, QTimer


class HistoryPage(QWidget):
    def __init__(self, database, bridge=None):
        super().__init__()
        self.database = database
        self.bridge = bridge
        self.tasks = []
        self._locate_command_id = ""
        self._resume_command_id = ""
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.addWidget(QLabel("任务历史", objectName="title"))
        layout.addWidget(QLabel("记录 GIS 工具、数据检查、工作流和脚本的真实运行状态。", objectName="muted"))
        filters = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText("搜索任务、输入或输出路径…")
        self.search.textChanged.connect(self.refresh)
        self.state = QComboBox()
        self.state.addItems(("全部", "运行中", "成功", "失败", "已取消"))
        self.state.currentTextChanged.connect(self.refresh)
        filters.addWidget(self.search, 1)
        filters.addWidget(self.state)
        layout.addLayout(filters)
        splitter = QSplitter(Qt.Orientation.Horizontal)
        self.list = QListWidget()
        self.list.currentRowChanged.connect(self.show_task)
        self.detail = QTextEdit(readOnly=True)
        splitter.addWidget(self.list)
        splitter.addWidget(self.detail)
        splitter.setSizes([420, 660])
        layout.addWidget(splitter, 1)
        actions = QHBoxLayout()
        self.locate_button = QPushButton("◎  缩放到结果图层")
        self.open_output_button = QPushButton("↗  打开输出位置")
        self.resume_button = QPushButton("▶  从失败步骤继续")
        self.action_status = QLabel()
        self.locate_button.clicked.connect(self.locate_result_layer)
        self.open_output_button.clicked.connect(self.open_output_location)
        self.resume_button.clicked.connect(self.resume_workflow)
        actions.addWidget(self.locate_button)
        actions.addWidget(self.open_output_button)
        actions.addWidget(self.resume_button)
        actions.addWidget(self.action_status, 1)
        actions.addStretch(1)
        layout.addLayout(actions)
        self._refreshing = False
        self.refresh_timer = QTimer(self)
        self.refresh_timer.setInterval(3000)
        self.refresh_timer.timeout.connect(self.refresh)
        self.refresh_timer.start()

    def refresh(self, *_):
        if self._refreshing:
            return
        self._refreshing = True
        if self._locate_command_id and self.bridge:
            result = self.bridge.command_result(self._locate_command_id)
            if result:
                self.action_status.setText(result.get("message", "定位命令已完成。"))
                self._locate_command_id = ""
        if self._resume_command_id and self.bridge:
            result = self.bridge.command_result(self._resume_command_id)
            if result:
                self.action_status.setText(result.get("message", "已发送工作流继续命令。"))
                self._resume_command_id = ""
        selected_id = ""
        current = self.list.currentRow()
        if 0 <= current < len(self.tasks):
            selected_id = str(self.tasks[current].get("id", ""))
        self.tasks = self.database.list_tasks(self.search.text(), self.state.currentText())
        self.list.clear()
        for item in self.tasks:
            when = item.get("started_at") or item.get("created_at") or ""
            progress = f"  ·  {item.get('progress', 0)}%" if item["state"] == "运行中" else ""
            self.list.addItem(f"{item['state']}{progress}  {item['name']}  {when}")
        if self.tasks:
            selected_row = next((i for i, item in enumerate(self.tasks) if str(item.get("id", "")) == selected_id), 0)
            self.list.setCurrentRow(selected_row)
        else:
            self.detail.setPlainText("暂无匹配的任务记录。")
        self._refreshing = False

    def show_task(self, row):
        if row < 0 or row >= len(self.tasks):
            return
        task = self.tasks[row]
        try:
            layers = json.loads(task.get("result_layers_json") or "[]")
        except (TypeError, json.JSONDecodeError):
            layers = []
        elapsed = task.get("elapsed_seconds")
        elapsed_text = f"{float(elapsed):.1f} 秒" if elapsed is not None else "—"
        lines = [f"任务：{task['name']}", f"状态：{task['state']}",
            f"开始时间：{task.get('started_at') or task.get('created_at') or '—'}",
            f"结束时间：{task.get('finished_at') or '—'}", f"执行耗时：{elapsed_text}",
            f"进度：{task.get('progress', 0)}% · {task.get('progress_message') or '—'}",
            f"输入：{task.get('input_summary') or '—'}", f"输出路径：{task.get('output_path') or '—'}",
            f"结果图层：{', '.join(layers) if layers else '—'}", f"错误：{task.get('error') or '—'}", "", "运行结果：", task.get("result") or "—",
            "", "分阶段步骤：", self._workflow_summary(task)]
        self.detail.setPlainText("\n".join(lines))
        self.locate_button.setEnabled(bool(layers) and bool(self.bridge))
        self.open_output_button.setEnabled(bool(task.get("output_path")))
        self.resume_button.setEnabled(bool(self.bridge and task.get("state") == "失败" and task.get("workflow_plan_json")))

    @staticmethod
    def _workflow_summary(task):
        try:
            plan = json.loads(task.get("workflow_plan_json") or "{}")
            results = json.loads(task.get("workflow_step_results_json") or "[]")
        except (TypeError, json.JSONDecodeError):
            return "—"
        steps = plan.get("steps", []) if isinstance(plan, dict) else []
        if not steps:
            return "—"
        current = int(task.get("workflow_step_index") or 0)
        lines = []
        for index, step in enumerate(steps):
            state = next((row.get("state") for row in results if row.get("index") == index), "待执行")
            if index == current and task.get("state") == "失败":
                state = "失败 · 可继续"
            lines.append(f"{index + 1}. {step.get('summary', step.get('tool_id', 'GIS 步骤'))} [{state}]\n   影响：{step.get('impact', '—')}\n   产物：{step.get('expected_output', '—')}")
        return "\n".join(lines)

    def resume_workflow(self):
        task = self._selected_task()
        if not task or not self.bridge:
            return
        if not self.bridge.status().get("connected"):
            QMessageBox.information(self, "继续工作流", "请先启动 ArcGIS Pro 并连接小鱼智能插件。")
            return
        self._resume_command_id = self.bridge.enqueue_command("resume_gis_workflow", {"task_id": str(task.get("id", ""))})
        self.action_status.setText("已请求 ArcGIS Pro 从失败步骤继续…")

    def _selected_task(self):
        row = self.list.currentRow()
        return self.tasks[row] if 0 <= row < len(self.tasks) else None

    def locate_result_layer(self):
        task = self._selected_task()
        if not task or not self.bridge:
            return
        try:
            layers = json.loads(task.get("result_layers_json") or "[]")
        except (TypeError, json.JSONDecodeError):
            layers = []
        if not layers:
            QMessageBox.information(self, "定位结果", "该任务没有记录到当前地图中的结果图层。")
            return
        if not self.bridge.status().get("connected"):
            QMessageBox.information(self, "定位结果", "请先启动 ArcGIS Pro 并连接小鱼智能插件。")
            return
        self._locate_command_id = self.bridge.enqueue_command("zoom_to_layer", {"layer_name": layers[0]})
        self.action_status.setText(f"已请求 ArcGIS Pro 缩放到“{layers[0]}”…")

    def open_output_location(self):
        task = self._selected_task()
        output = str(task.get("output_path", "")) if task else ""
        if not output:
            return
        target = Path(output)
        try:
            if target.exists() and target.is_file():
                os.startfile(target.parent)
            elif target.exists():
                os.startfile(target)
            elif target.parent.exists():
                os.startfile(target.parent)
            else:
                QMessageBox.information(self, "输出位置", f"记录的输出路径当前无法访问：\n{output}")
        except OSError as exc:
            QMessageBox.warning(self, "输出位置", f"无法打开输出位置：{exc}")
