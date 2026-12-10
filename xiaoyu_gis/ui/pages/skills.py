from __future__ import annotations

import shutil
from pathlib import Path

from PySide6.QtWidgets import QWidget, QVBoxLayout, QHBoxLayout, QLabel, QListWidget, QTextEdit, QPushButton, QFileDialog, QMessageBox, QSplitter
from PySide6.QtCore import Qt


class SkillsPage(QWidget):
    """管理桌面端与 Pro 插件共享的 Markdown 技能说明。"""

    def __init__(self):
        super().__init__()
        self.root = Path.home() / "AppData" / "Roaming" / "XiaoYuGIS" / "skills"
        self.root.mkdir(parents=True, exist_ok=True)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.addWidget(QLabel("Skills 管理", objectName="title"))
        layout.addWidget(QLabel("导入 GIS 制图、绘制和数据处理技能；启用后可在桌面端与 ArcGIS Pro 对话中调用。", objectName="muted"))
        actions = QHBoxLayout()
        add = QPushButton("导入技能文件夹…")
        add.clicked.connect(self.import_skill)
        remove = QPushButton("删除技能")
        remove.clicked.connect(self.remove_skill)
        self.toggle = QPushButton("启用 / 停用")
        self.toggle.clicked.connect(self.toggle_skill)
        actions.addWidget(add); actions.addWidget(self.toggle); actions.addWidget(remove); actions.addStretch(1)
        layout.addLayout(actions)
        splitter = QSplitter(Qt.Orientation.Horizontal)
        self.items = QListWidget()
        self.items.currentRowChanged.connect(self.show_skill)
        self.detail = QTextEdit(readOnly=True)
        splitter.addWidget(self.items); splitter.addWidget(self.detail); splitter.setSizes([320, 760])
        layout.addWidget(splitter, 1)
        self.refresh()

    def refresh(self):
        self.items.clear()
        self._skills = self._skill_entries()
        for name, skill_file, marker in self._skills:
            self.items.addItem(("● " if marker.exists() else "○ ") + name)
        if self.items.count(): self.items.setCurrentRow(0)
        else: self.detail.setPlainText("暂无技能。请导入包含 SKILL.md 的技能文件夹；文件夹中的参考资料和脚本会一并保留。")

    def _skill_entries(self):
        entries = []
        for folder in sorted(path for path in self.root.iterdir() if path.is_dir()):
            skill_file = folder / "SKILL.md"
            if skill_file.is_file(): entries.append((folder.name, skill_file, folder / ".enabled"))
        folder_names = {name.casefold() for name, _, _ in entries}
        for skill_file in sorted(self.root.glob("*.md")):
            if skill_file.stem.casefold() not in folder_names:
                entries.append((skill_file.stem, skill_file, skill_file.with_suffix(".enabled")))
        return entries

    def show_skill(self, row):
        if row < 0: return
        skills = self._skill_entries()
        if row >= len(skills): return
        _, path, marker = skills[row]
        self.detail.setPlainText(path.read_text(encoding="utf-8", errors="replace"))
        self.detail.setReadOnly(True)
        self.detail.setPlaceholderText("已启用" if marker.exists() else "未启用")

    def import_skill(self):
        path = QFileDialog.getExistingDirectory(self, "选择包含 SKILL.md 的技能文件夹", str(Path.home()))
        if not path: return
        source = Path(path)
        skill_file = source / "SKILL.md"
        if not skill_file.is_file():
            QMessageBox.warning(self, "技能文件夹无效", "所选文件夹根目录中没有 SKILL.md。请选中技能本身的文件夹。")
            return
        target = self.root / source.name
        if target.exists():
            QMessageBox.warning(self, "技能已存在", f"已存在名为“{source.name}”的技能文件夹，请先删除旧技能或重命名来源文件夹。")
            return
        shutil.copytree(source, target, ignore=shutil.ignore_patterns(".enabled", "__pycache__", ".git"))
        (target / ".enabled").touch()
        self.refresh()

    def remove_skill(self):
        row = self.items.currentRow()
        skills = self._skill_entries()
        if row < 0 or row >= len(skills): return
        name, path, marker = skills[row]
        target = path.parent if path.name == "SKILL.md" else path
        answer = QMessageBox.question(self, "删除技能", f"确定删除技能“{name}”吗？")
        if answer != QMessageBox.StandardButton.Yes: return
        if target.is_dir(): shutil.rmtree(target)
        else:
            path.unlink(missing_ok=True); marker.unlink(missing_ok=True)
        self.refresh()

    def toggle_skill(self):
        row = self.items.currentRow()
        skills = self._skill_entries()
        if row < 0 or row >= len(skills): return
        marker = skills[row][2]
        marker.unlink(missing_ok=True) if marker.exists() else marker.touch()
        self.refresh()
