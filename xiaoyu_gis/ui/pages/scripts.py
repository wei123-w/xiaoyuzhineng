from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QSignalBlocker, QTimer, Qt
from PySide6.QtGui import QTextCursor
from PySide6.QtWidgets import (
    QFileDialog, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem,
    QMessageBox, QPlainTextEdit, QPushButton, QSplitter, QVBoxLayout, QWidget,
)


_STATE_LABELS = {"draft": "草稿", "running": "运行中", "succeeded": "成功", "failed": "失败", "canceled": "已取消"}


class ScriptsPage(QWidget):
    """桌面端与 ArcGIS Pro 插件共用的 Python 脚本库。"""

    def __init__(self, database, runtime, task_runner, bridge=None):
        super().__init__()
        self.database, self.runtime, self.task_runner, self.bridge = database, runtime, task_runner, bridge
        self.script_id = None
        self._baseline_code = ""
        self._baseline_name = ""
        self._syncing_list = False
        self._cancel_requested = False
        self._runtime_info = None
        self._runtime_available = False

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.addWidget(QLabel("Python 脚本", objectName="title"))
        self.status = QLabel("脚本保存在桌面端与 ArcGIS Pro 共用的本地脚本库。", objectName="muted")
        layout.addWidget(self.status)
        prompt_row = QHBoxLayout()
        self.prompt = QLineEdit()
        self.prompt.setPlaceholderText("描述要生成的 ArcPy 脚本…")
        self.generate = QPushButton("AI 生成")
        self.generate.clicked.connect(self.generate_script)
        prompt_row.addWidget(self.prompt, 1)
        prompt_row.addWidget(self.generate)
        layout.addLayout(prompt_row)

        content = QSplitter(Qt.Orientation.Horizontal)
        self.script_list = QListWidget()
        self.script_list.setMinimumWidth(210)
        self.script_list.itemSelectionChanged.connect(self._selection_changed)
        content.addWidget(self.script_list)
        editor_panel = QWidget()
        editor_layout = QVBoxLayout(editor_panel)
        editor_layout.setContentsMargins(8, 0, 0, 0)
        name_row = QHBoxLayout()
        name_row.addWidget(QLabel("脚本名称"))
        self.name = QLineEdit()
        self.name.setPlaceholderText("输入脚本名称")
        self.name.textChanged.connect(self._update_dirty_status)
        name_row.addWidget(self.name, 1)
        editor_layout.addLayout(name_row)
        actions = QHBoxLayout()
        self.new_button = QPushButton("新建脚本")
        self.new_button.clicked.connect(self.new_script)
        self.save_button = QPushButton("保存到脚本库", objectName="primary")
        self.save_button.clicked.connect(self.save_script)
        self.delete_button = QPushButton("删除")
        self.delete_button.clicked.connect(self.delete_script)
        self.import_button = QPushButton("导入 .py")
        self.import_button.clicked.connect(self.open_script)
        self.export_button = QPushButton("导出 .py")
        self.export_button.clicked.connect(self.export_script)
        self.run_button = QPushButton("确认后运行", objectName="primary")
        self.run_button.clicked.connect(self.run_script)
        self.stop_button = QPushButton("停止")
        self.stop_button.setEnabled(False)
        self.stop_button.clicked.connect(self.stop_script)
        for button in (self.new_button, self.save_button, self.delete_button, self.import_button,
                       self.export_button, self.run_button, self.stop_button):
            actions.addWidget(button)
        editor_layout.addLayout(actions)
        self.code = QPlainTextEdit()
        self.code.setPlaceholderText("插件对话生成的脚本会自动出现在左侧列表。运行前请检查代码。")
        self.code.textChanged.connect(self._update_dirty_status)
        editor_layout.addWidget(self.code, 3)
        editor_layout.addWidget(QLabel("最近运行输出"))
        self.log = QPlainTextEdit(readOnly=True)
        self.log.setPlaceholderText("桌面端或 ArcGIS Pro 插件运行状态与日志会同步显示在这里。")
        editor_layout.addWidget(self.log, 1)
        content.addWidget(editor_panel)
        content.setStretchFactor(0, 0)
        content.setStretchFactor(1, 1)
        content.setSizes([250, 900])
        layout.addWidget(content, 1)

        self.refresh_runtime()
        self.refresh_scripts()
        self._sync_timer = QTimer(self)
        self._sync_timer.setInterval(1000)
        self._sync_timer.timeout.connect(self.refresh_scripts)
        self._sync_timer.start()

    def refresh_runtime(self, info=None):
        info = info or self.runtime.detect()
        self._runtime_info = info
        self._runtime_available = bool(info.available)
        bridge_connected = bool(self.bridge and self.bridge.status().get("connected"))
        self.status.setText(f"{info.message}　·　{'Pro 已连接' if bridge_connected else '等待 ArcGIS Pro 连接'}　·　桌面端与插件共享脚本库")
        self.run_button.setEnabled(bool(info.available and self.code.toPlainText().strip()))

    def refresh_scripts(self):
        records = self.database.list_python_scripts()
        current_id = self.script_id
        blocker = QSignalBlocker(self.script_list)
        self._syncing_list = True
        self.script_list.clear()
        current_item = None
        for record in records:
            source = "插件" if record["source"] == "plugin" else "桌面端"
            state = _STATE_LABELS.get(record["state"], record["state"])
            item = QListWidgetItem(f"{record['name']}\n{source} · {state}")
            item.setData(Qt.ItemDataRole.UserRole, record["id"])
            item.setToolTip(f"最近更新：{record['updated_at']}\n来源：{source}\n状态：{state}")
            self.script_list.addItem(item)
            if record["id"] == current_id:
                current_item = item
        if current_item:
            self.script_list.setCurrentItem(current_item)
        elif records and not self.script_id and not self._has_unsaved_content():
            self.script_list.setCurrentRow(0)
        self._syncing_list = False
        del blocker
        if self.script_id:
            record = self.database.get_python_script(self.script_id)
            if record:
                if not self._has_unsaved_content() and record["code"] != self.code.toPlainText():
                    self.code.setPlainText(record["code"])
                    self._baseline_code = record["code"]
                self.log.setPlainText(record["output"])
                self.run_button.setEnabled(bool(self._runtime_available and record["code"].strip() and record["state"] != "running"))
                self.stop_button.setEnabled(record["state"] == "running" and bool(getattr(self, "_script_worker", None)))

    def _has_unsaved_content(self):
        return self.code.toPlainText() != self._baseline_code or self.name.text() != self._baseline_name

    def _update_dirty_status(self):
        if self._has_unsaved_content():
            self.status.setText("脚本有未保存的改动。保存后会同步到共享脚本库。")
        if hasattr(self, "run_button"):
            self.run_button.setEnabled(bool(self._runtime_available and self.code.toPlainText().strip()))

    def _selection_changed(self):
        if self._syncing_list or not self.script_list.currentItem():
            return
        selected_id = self.script_list.currentItem().data(Qt.ItemDataRole.UserRole)
        if selected_id == self.script_id:
            return
        if self._has_unsaved_content():
            answer = QMessageBox.question(self, "未保存改动", "当前脚本有未保存改动，切换并丢弃这些改动吗？")
            if answer != QMessageBox.StandardButton.Yes:
                self._syncing_list = True
                self.refresh_scripts()
                self._syncing_list = False
                return
        self.load_script(selected_id)

    def load_script(self, script_id):
        record = self.database.get_python_script(script_id)
        if not record:
            self.status.setText("该脚本已被删除或不存在。")
            return
        self.script_id = record["id"]
        self.name.setText(record["name"])
        self.code.setPlainText(record["code"])
        self.log.setPlainText(record["output"])
        self._baseline_name, self._baseline_code = record["name"], record["code"]
        self.status.setText(f"已载入脚本 · {_STATE_LABELS.get(record['state'], record['state'])} · 来源：{'插件' if record['source'] == 'plugin' else '桌面端'}")
        if self._runtime_info:
            self.refresh_runtime(self._runtime_info)

    def new_script(self):
        if self._has_unsaved_content() and QMessageBox.question(self, "未保存改动", "放弃当前未保存改动并新建脚本吗？") != QMessageBox.StandardButton.Yes:
            return
        self.script_id = None
        self._baseline_name = self._baseline_code = ""
        self.name.setText("新建脚本")
        self.code.clear()
        self.log.clear()
        self.script_list.clearSelection()
        self.status.setText("新脚本尚未保存。保存后桌面端和 ArcGIS Pro 插件都可以使用。")
        self.refresh_runtime()

    def save_script(self):
        try:
            record = self.database.save_python_script(self.script_id, self.name.text(), self.code.toPlainText(), "desktop")
        except ValueError as exc:
            QMessageBox.warning(self, "无法保存脚本", str(exc))
            return
        self.script_id = record["id"]
        self.name.setText(record["name"])
        self._baseline_name, self._baseline_code = record["name"], record["code"]
        self.status.setText("脚本已保存到共享脚本库。")
        self.refresh_scripts()

    def delete_script(self):
        if not self.script_id:
            return
        if QMessageBox.question(self, "删除脚本", "从共享脚本库删除此脚本吗？") != QMessageBox.StandardButton.Yes:
            return
        if not self.database.delete_python_script(self.script_id):
            QMessageBox.warning(self, "无法删除", "脚本正在运行，结束后才能删除。")
            return
        self.script_id = None
        self._baseline_name = self._baseline_code = ""
        self.name.clear()
        self.code.clear()
        self.log.clear()
        self.refresh_scripts()
        self.status.setText("脚本已从共享脚本库删除。")

    def generate_script(self):
        prompt = self.prompt.text().strip()
        if not prompt:
            return
        provider = self.database.get_default_provider()
        if not provider:
            self.status.setText("请先在模型设置中保存默认模型。")
            return
        self.generate.setEnabled(False)
        from xiaoyu_gis.services.conversation import ScriptWorker
        self._worker = ScriptWorker(self.database, provider["id"], prompt)
        self._worker.finished_code.connect(self._script_ready)
        self._worker.failed.connect(self._generation_failed)
        self._worker.start()

    def _script_ready(self, code):
        self.code.setPlainText(code)
        self.generate.setEnabled(True)
        self.status.setText("脚本已生成，请审核并保存到共享脚本库后再运行。")

    def _generation_failed(self, message):
        self.generate.setEnabled(True)
        self.status.setText(f"生成失败：{message}")

    def open_script(self):
        path, _ = QFileDialog.getOpenFileName(self, "导入 Python 脚本", "", "Python 脚本 (*.py)")
        if not path:
            return
        if self._has_unsaved_content() and QMessageBox.question(self, "未保存改动", "放弃当前未保存改动并导入脚本吗？") != QMessageBox.StandardButton.Yes:
            return
        try:
            code = Path(path).read_text(encoding="utf-8")
        except (OSError, UnicodeError) as exc:
            QMessageBox.warning(self, "导入失败", str(exc))
            return
        self.script_id = None
        self._baseline_name = self._baseline_code = ""
        self.name.setText(Path(path).stem[:120])
        self.code.setPlainText(code)
        self.status.setText("脚本已导入编辑区。保存到脚本库即可同步给 ArcGIS Pro 插件。")

    def export_script(self):
        if not self.code.toPlainText().strip():
            return
        initial_name = (self.name.text().strip() or "ArcPy脚本") + ".py"
        path, _ = QFileDialog.getSaveFileName(self, "导出 Python 脚本", initial_name, "Python 脚本 (*.py)")
        if not path:
            return
        try:
            Path(path).write_text(self.code.toPlainText(), encoding="utf-8")
            self.status.setText(f"脚本已导出：{path}")
        except OSError as exc:
            QMessageBox.warning(self, "导出失败", str(exc))

    def run_script(self):
        from xiaoyu_gis.ui.dialogs.confirm_script import confirm_script
        info = self.runtime.detect()
        code = self.code.toPlainText()
        if not info.available or not code.strip():
            return
        if not self.script_id:
            self.save_script()
            if not self.script_id:
                return
        if not confirm_script(self, info.executable, code):
            return
        self.log.clear()
        self.run_button.setEnabled(False)
        self.task_id = self.database.start_task("ArcPy 脚本 · " + self.name.text().strip(), f"解释器：{info.executable}")
        self._cancel_requested = False
        self.database.update_python_script_state(self.script_id, "running", "", self.task_id)
        self._script_worker = self.task_runner.run_script(info.executable, code, self._script_complete)
        self._script_worker.output.connect(self._script_output)
        self.stop_button.setEnabled(True)

    def _script_output(self, text):
        cursor = self.log.textCursor()
        cursor.movePosition(QTextCursor.MoveOperation.End)
        self.log.setTextCursor(cursor)
        self.log.insertPlainText(text)
        if self.script_id:
            self.database.update_python_script_state(self.script_id, "running", text, append_output=True)

    def stop_script(self):
        if getattr(self, "_script_worker", None):
            self._cancel_requested = True
            self._script_worker.cancel()

    def _script_complete(self, result):
        self.run_button.setEnabled(True)
        self.stop_button.setEnabled(False)
        self.log.setPlainText(result)
        state = "canceled" if self._cancel_requested else ("succeeded" if "进程退出代码：0" in result else "failed")
        task_state = {"canceled": "已取消", "succeeded": "成功", "failed": "失败"}[state]
        self.database.finish_task(self.task_id, task_state, result, error="脚本未以成功状态退出。" if state == "failed" else "")
        if self.script_id:
            self.database.update_python_script_state(self.script_id, state, result, self.task_id)
        self.refresh_runtime()
        self.refresh_scripts()
