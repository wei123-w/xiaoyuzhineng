from __future__ import annotations

from datetime import datetime

from PySide6.QtWidgets import QWidget, QVBoxLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton, QFileDialog, QTextEdit, QMessageBox


class ChecksPage(QWidget):
    def __init__(self, database, registry, task_runner):
        super().__init__()
        self.database, self.registry, self.runner = database, registry, task_runner
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.addWidget(QLabel("数据检查", objectName="title"))
        layout.addWidget(QLabel("检查坐标系、空几何和无效几何；结果来自实际读取的矢量数据。", objectName="muted"))
        row = QHBoxLayout()
        self.path = QLineEdit()
        self.path.setPlaceholderText("选择待检查的矢量数据")
        choose = QPushButton("选择数据")
        choose.clicked.connect(self.choose_data)
        self.run = QPushButton("开始检查", objectName="primary")
        self.run.clicked.connect(self.run_check)
        self.save = QPushButton("导出检查报告…")
        self.save.clicked.connect(self.save_report)
        row.addWidget(self.path, 1)
        row.addWidget(choose)
        row.addWidget(self.run)
        row.addWidget(self.save)
        layout.addLayout(row)
        self.result = QTextEdit(readOnly=True)
        self.result.setPlaceholderText("检查摘要和问题明细将在这里显示。")
        layout.addWidget(self.result, 1)

    def choose_data(self):
        path, _ = QFileDialog.getOpenFileName(self, "选择待检查数据", "", "矢量数据 (*.shp *.gpkg *.geojson *.json *.fgb);;所有文件 (*.*)")
        if path:
            self.path.setText(path)

    def run_check(self):
        path = self.path.text().strip()
        if not path:
            QMessageBox.information(self, "选择数据", "请先选择一个矢量数据文件。")
            return
        self.run.setEnabled(False)
        self.result.setPlainText("正在检查数据…")
        self.task_id = self.database.start_task("矢量数据检查", path)
        self.runner.run_gis(self.registry, "check_vector", {"input_path": path}, self._complete)

    def _complete(self, result):
        self.run.setEnabled(True)
        text = result.to_text()
        self.result.setPlainText(text)
        state = "成功" if result.success else "失败"
        self.database.finish_task(self.task_id, state, text, result.output_path, result.error)

    def save_report(self):
        text = self.result.toPlainText().strip()
        if not text:
            QMessageBox.information(self, "尚无结果", "请先完成一次数据检查。")
            return
        default = f"数据检查报告_{datetime.now():%Y%m%d_%H%M%S}.txt"
        path, _ = QFileDialog.getSaveFileName(self, "保存检查报告", default, "文本报告 (*.txt)")
        if path:
            with open(path, "w", encoding="utf-8") as stream:
                stream.write(f"小鱼智能 GIS 数据检查报告\n生成时间：{datetime.now():%Y-%m-%d %H:%M:%S}\n数据：{self.path.text()}\n\n{text}\n")
            QMessageBox.information(self, "报告已保存", path)
