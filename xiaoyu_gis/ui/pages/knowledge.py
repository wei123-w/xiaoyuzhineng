from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox, QFileDialog, QFormLayout, QHBoxLayout, QLabel, QListWidget,
    QListWidgetItem, QLineEdit, QMessageBox, QPushButton, QSplitter, QTextEdit,
    QVBoxLayout, QWidget,
)

from xiaoyu_gis.services.knowledge import read_document


class KnowledgePage(QWidget):
    def __init__(self, database):
        super().__init__()
        self.database = database
        self.items = []
        self.item_id = None
        self._dirty = False
        self._loading = False
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(9)
        layout.addWidget(QLabel("知识库", objectName="title"))
        layout.addWidget(QLabel("本地管理 GIS 文档和笔记。聊天中只有手动开启检索时才会使用知识库内容。", objectName="muted"))
        toolbar = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText("搜索标题、正文或标签…")
        self.search.textChanged.connect(self.refresh)
        self.tag_filter = QComboBox()
        self.tag_filter.addItem("全部标签", "")
        self.tag_filter.currentIndexChanged.connect(self.refresh)
        self.sort = QComboBox()
        self.sort.addItem("相关度优先", "relevance")
        self.sort.addItem("最近更新", "recent")
        self.sort.currentIndexChanged.connect(self.refresh)
        toolbar.addWidget(self.search, 1)
        toolbar.addWidget(self.tag_filter)
        toolbar.addWidget(self.sort)
        layout.addLayout(toolbar)
        actions = QHBoxLayout()
        self.new_button = QPushButton("新建笔记")
        self.new_button.clicked.connect(self.new_item)
        self.import_button = QPushButton("批量导入文档…")
        self.import_button.clicked.connect(self.import_documents)
        self.save_button = QPushButton("保存条目", objectName="primary")
        self.save_button.clicked.connect(self.save_item)
        self.delete_button = QPushButton("删除条目")
        self.delete_button.clicked.connect(self.delete_item)
        actions.addWidget(self.new_button)
        actions.addWidget(self.import_button)
        actions.addStretch(1)
        actions.addWidget(self.save_button)
        actions.addWidget(self.delete_button)
        layout.addLayout(actions)
        splitter = QSplitter(Qt.Orientation.Horizontal)
        self.list = QListWidget()
        self.list.setMinimumWidth(260)
        self.list.currentRowChanged.connect(self.show_item)
        splitter.addWidget(self.list)
        editor = QWidget()
        editor_layout = QVBoxLayout(editor)
        editor_layout.setContentsMargins(12, 2, 2, 2)
        form = QFormLayout()
        self.title = QLineEdit()
        self.title.setPlaceholderText("知识条目标题")
        self.source = QLineEdit()
        self.source.setPlaceholderText("可选：原始文件路径或网址")
        self.tags = QLineEdit()
        self.tags.setPlaceholderText("多个标签用逗号分隔，例如：坐标系,制图,检查")
        form.addRow("标题", self.title)
        form.addRow("来源", self.source)
        form.addRow("标签", self.tags)
        editor_layout.addLayout(form)
        self.content = QTextEdit()
        self.content.setPlaceholderText("输入知识正文，或选中文档批量导入。")
        editor_layout.addWidget(self.content, 1)
        self.meta = QLabel("尚未保存", objectName="muted")
        editor_layout.addWidget(self.meta)
        splitter.addWidget(editor)
        splitter.setSizes([320, 760])
        layout.addWidget(splitter, 1)
        self.preview = QLabel("列表摘要显示标题、标签和正文片段。")
        self.preview.setObjectName("muted")
        layout.addWidget(self.preview)
        for widget in (self.title, self.source, self.tags):
            widget.textChanged.connect(self._mark_dirty)
        self.content.textChanged.connect(self._mark_dirty)
        self.refresh()

    def _mark_dirty(self, *_):
        if not self._loading:
            self._dirty = True
            self.meta.setText("有未保存更改")

    def _confirm_unsaved(self):
        if not self._dirty:
            return True
        answer = QMessageBox.question(
            self, "有未保存更改", "是否先保存当前知识条目？",
            QMessageBox.StandardButton.Save | QMessageBox.StandardButton.Discard | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Save,
        )
        if answer == QMessageBox.StandardButton.Save:
            return self.save_item()
        if answer == QMessageBox.StandardButton.Discard:
            self._dirty = False
            if self.item_id:
                row = next((i for i, item in enumerate(self.items) if item["id"] == self.item_id), -1)
                if row >= 0:
                    self._load_record(self.items[row])
            return True
        return False

    def refresh(self, *_):
        selected = self.item_id
        all_items = self.database.search_knowledge("", 10000, sort="recent")
        tags = sorted({tag.strip() for item in all_items for tag in item.get("tags", "").split(",") if tag.strip()}, key=str.casefold)
        current_tag = self.tag_filter.currentData()
        self.tag_filter.blockSignals(True)
        self.tag_filter.clear()
        self.tag_filter.addItem("全部标签", "")
        for tag in tags:
            self.tag_filter.addItem(tag, tag)
        tag_index = self.tag_filter.findData(current_tag)
        if tag_index >= 0:
            self.tag_filter.setCurrentIndex(tag_index)
        self.tag_filter.blockSignals(False)
        self.items = self.database.search_knowledge(self.search.text(), tag=self.tag_filter.currentData() or "", sort=self.sort.currentData())
        self.list.blockSignals(True)
        self.list.clear()
        for item in self.items:
            snippet = " ".join(item["content"].split())[:85]
            label = f"{item['title']}\n{item.get('tags', '') or '无标签'}　·　{snippet}"
            row = QListWidgetItem(label)
            row.setData(Qt.ItemDataRole.UserRole, item["id"])
            row.setToolTip(f"{item['source_path'] or '手动笔记'}\n更新时间：{item.get('updated_at') or item['created_at']}")
            self.list.addItem(row)
        self.list.blockSignals(False)
        selected_row = next((i for i, item in enumerate(self.items) if item["id"] == selected), -1)
        if selected_row >= 0:
            self.list.blockSignals(True)
            self.list.setCurrentRow(selected_row)
            self.list.blockSignals(False)
            if not self._dirty:
                self._load_record(self.items[selected_row])
        elif self.items:
            self.list.blockSignals(True)
            self.list.setCurrentRow(0)
            self.list.blockSignals(False)
            if not self._dirty:
                self._load_record(self.items[0])
        elif not self._dirty:
            self._clear_editor()
        self.preview.setText(f"共 {len(self.items)} 条知识；搜索覆盖标题、正文和标签。")

    def _load_record(self, item):
        self._loading = True
        self.item_id = item["id"]
        self.title.setText(item["title"])
        self.source.setText(item["source_path"])
        self.tags.setText(item.get("tags", ""))
        self.content.setPlainText(item["content"])
        self.meta.setText(f"创建：{item['created_at']}　·　更新：{item.get('updated_at') or item['created_at']}")
        self._dirty = False
        self.delete_button.setEnabled(True)
        self._loading = False

    def show_item(self, row):
        if not 0 <= row < len(self.items):
            return
        target_id = self.list.item(row).data(Qt.ItemDataRole.UserRole)
        if self._dirty and not self._confirm_unsaved():
            current = next((i for i, item in enumerate(self.items) if item["id"] == self.item_id), -1)
            self.list.blockSignals(True)
            self.list.setCurrentRow(current)
            self.list.blockSignals(False)
            return
        row = next((i for i, value in enumerate(self.items) if value["id"] == target_id), -1)
        if row < 0:
            return
        item = next((value for value in self.items if value["id"] == target_id), None)
        if item:
            self._load_record(item)

    def _clear_editor(self):
        self._loading = True
        self.item_id = None
        self.title.clear()
        self.source.clear()
        self.tags.clear()
        self.content.clear()
        self.meta.setText("新建条目")
        self.delete_button.setEnabled(False)
        self._dirty = False
        self._loading = False

    def new_item(self):
        if self._confirm_unsaved():
            self.list.clearSelection()
            self._clear_editor()

    def save_item(self):
        try:
            if self.item_id:
                self.database.update_knowledge_item(self.item_id, self.title.text(), self.source.text(), self.content.toPlainText(), self.tags.text())
            else:
                self.item_id = self.database.save_knowledge_item(self.title.text(), self.source.text(), self.content.toPlainText(), self.tags.text())
            self._dirty = False
            saved_id = self.item_id
            self.refresh()
            row = next((i for i, item in enumerate(self.items) if item["id"] == saved_id), -1)
            if row >= 0:
                self.list.setCurrentRow(row)
                self._load_record(self.items[row])
            self.meta.setText("已保存")
            return True
        except Exception as exc:
            QMessageBox.warning(self, "保存失败", str(exc))
            return False

    def import_documents(self):
        if not self._confirm_unsaved():
            return
        paths, _ = QFileDialog.getOpenFileNames(self, "批量导入知识文档", "", "文档 (*.txt *.md *.rst *.log *.csv *.pdf *.docx)")
        if not paths:
            return
        imported, skipped, failed = [], [], []
        for path in paths:
            try:
                title, content = read_document(path)
                if not content.strip():
                    raise ValueError("文件没有可导入的文本内容。")
                duplicate = self.database.find_knowledge_duplicate(path, content)
                if duplicate:
                    answer = QMessageBox.question(
                        self, "发现重复知识", f"{Path(path).name} 与已有条目“{duplicate['title']}”重复。\n\n仍要导入一份吗？",
                        QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No | QMessageBox.StandardButton.Cancel,
                        QMessageBox.StandardButton.No,
                    )
                    if answer == QMessageBox.StandardButton.Cancel:
                        skipped.extend(paths[len(imported) + len(skipped) + len(failed):])
                        break
                    if answer == QMessageBox.StandardButton.No:
                        skipped.append(Path(path).name)
                        continue
                self.database.save_knowledge_item(title, path, content)
                imported.append(Path(path).name)
            except Exception as exc:
                failed.append(f"{Path(path).name}：{exc}")
        self.refresh()
        summary = f"导入成功：{len(imported)} 条\n跳过：{len(skipped)} 条\n失败：{len(failed)} 条"
        if failed:
            summary += "\n\n" + "\n".join(failed[:12])
        QMessageBox.information(self, "批量导入结果", summary)

    def delete_item(self):
        row = self.list.currentRow()
        if not 0 <= row < len(self.items):
            return
        item = self.items[row]
        if QMessageBox.question(self, "删除知识条目", f"确定删除“{item['title']}”吗？") != QMessageBox.StandardButton.Yes:
            return
        self.database.delete_knowledge_item(item["id"])
        self.item_id = None
        self._dirty = False
        self.refresh()
