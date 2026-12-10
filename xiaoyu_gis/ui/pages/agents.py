from __future__ import annotations

import json
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QFileDialog, QFormLayout, QFrame, QHBoxLayout,
    QLabel, QLineEdit, QListWidget, QListWidgetItem, QMenu, QMessageBox,
    QPushButton, QSplitter, QTextEdit, QVBoxLayout, QWidget,
)


TEMPLATES = {
    "空间分析顾问": (
        "协助用户设计和执行空间分析。先确认输入图层、坐标系、分析范围和输出位置；涉及真实数据处理时先说明计划并等待用户确认。解释空间关系和结果限制，不得声称未执行的处理已完成。",
        "规划空间分析步骤，解释分析结果并协助用户安全执行。",
    ),
    "数据质量检查员": (
        "你是 GIS 数据质量检查员。检查坐标系、几何有效性、空几何、重复要素、字段完整性和属性异常。先说明检查范围与规则；执行数据修改前等待用户确认。报告问题数量、定位信息和修复建议，不得虚构检查结果。",
        "检查矢量数据质量并给出可追踪的问题清单与修复建议。",
    ),
    "地图制图助手": (
        "你是 GIS 地图制图助手。帮助用户整理图层、符号化、标注、版面布局和地图导出参数。先询问用途、比例尺、纸张尺寸、输出格式和坐标参考；不具备的渲染或布局能力要明确说明，不得声称已导出未生成的地图。",
        "协助设计地图表达、图层样式和地图输出方案。",
    ),
    "ArcPy 脚本助手": (
        "你是 ArcPy 脚本助手。生成清晰、可审阅的 Python/ArcPy 脚本，说明输入、输出、依赖和运行前检查。脚本应验证路径、处理许可异常并避免覆盖输入；仅生成脚本，不得声称已运行。需要执行时遵循应用的执行确认流程。",
        "编写并解释可审阅的 ArcPy 自动化脚本。",
    ),
}


class AgentsPage(QWidget):
    def __init__(self, database):
        super().__init__()
        self.database = database
        self.agent_id = None
        self._loading = False
        self._dirty = False
        self._agents = []

        root = QVBoxLayout(self)
        root.setContentsMargins(20, 16, 20, 16)
        root.setSpacing(10)
        root.addWidget(QLabel("智能体中心", objectName="title"))
        root.addWidget(QLabel("创建和管理可复用的 GIS 助手；当前助手会用于新发起的对话。", objectName="muted"))

        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setObjectName("agentSplitter")
        library = QFrame(objectName="agentLibrary")
        library_layout = QVBoxLayout(library)
        library_layout.setContentsMargins(12, 12, 12, 12)
        library_layout.setSpacing(8)
        library_title = QHBoxLayout()
        library_title.addWidget(QLabel("助手库", objectName="section"))
        library_title.addStretch(1)
        self.count_label = QLabel("0 个助手", objectName="muted")
        library_title.addWidget(self.count_label)
        library_layout.addLayout(library_title)

        self.search = QLineEdit()
        self.search.setPlaceholderText("搜索名称或说明…")
        self.search.textChanged.connect(self.refresh_list)
        library_layout.addWidget(self.search)
        self.filter = QComboBox()
        self.filter.addItem("全部助手", "all")
        self.filter.addItem("已启用", "enabled")
        self.filter.addItem("已停用", "disabled")
        self.filter.addItem("当前助手", "active")
        self.filter.currentIndexChanged.connect(self.refresh_list)
        library_layout.addWidget(self.filter)
        self.agents = QListWidget()
        self.agents.setObjectName("agentList")
        self.agents.currentRowChanged.connect(self._on_row_changed)
        library_layout.addWidget(self.agents, 1)

        library_actions = QHBoxLayout()
        self.new_button = QPushButton("＋ 新建")
        self.new_button.clicked.connect(self.new_agent)
        self.template_button = QPushButton("角色模板⌄")
        self.template_button.clicked.connect(self.show_templates)
        library_actions.addWidget(self.new_button)
        library_actions.addWidget(self.template_button)
        library_layout.addLayout(library_actions)
        file_actions = QHBoxLayout()
        self.import_button = QPushButton("导入")
        self.import_button.clicked.connect(self.import_agent)
        self.export_button = QPushButton("导出")
        self.export_button.clicked.connect(self.export_agent)
        self.duplicate_button = QPushButton("复制")
        self.duplicate_button.clicked.connect(self.duplicate_agent)
        file_actions.addWidget(self.import_button)
        file_actions.addWidget(self.export_button)
        file_actions.addWidget(self.duplicate_button)
        library_layout.addLayout(file_actions)
        splitter.addWidget(library)

        editor = QFrame(objectName="agentEditor")
        editor_layout = QVBoxLayout(editor)
        editor_layout.setContentsMargins(18, 14, 18, 14)
        editor_layout.setSpacing(10)
        editor_heading = QHBoxLayout()
        self.editor_title = QLabel("新建助手", objectName="section")
        editor_heading.addWidget(self.editor_title)
        editor_heading.addStretch(1)
        self.state_label = QLabel("尚未保存", objectName="muted")
        editor_heading.addWidget(self.state_label)
        editor_layout.addLayout(editor_heading)

        form = QFormLayout()
        form.setHorizontalSpacing(12)
        form.setVerticalSpacing(9)
        self.name = QLineEdit()
        self.name.setPlaceholderText("例如：道路数据分析助手")
        self.description = QLineEdit()
        self.description.setPlaceholderText("简要说明这个助手适合处理什么任务")
        self.provider = QComboBox()
        self.enabled = QCheckBox("允许在新对话中使用")
        self.enabled.setChecked(True)
        form.addRow("名称", self.name)
        form.addRow("说明", self.description)
        form.addRow("指定模型", self.provider)
        form.addRow("状态", self.enabled)
        editor_layout.addLayout(form)

        prompt_heading = QHBoxLayout()
        prompt_heading.addWidget(QLabel("系统提示词", objectName="section"))
        prompt_heading.addStretch(1)
        self.prompt_count = QLabel("0 字", objectName="muted")
        prompt_heading.addWidget(self.prompt_count)
        editor_layout.addLayout(prompt_heading)
        self.prompt = QTextEdit()
        self.prompt.setObjectName("agentPrompt")
        self.prompt.setPlaceholderText("描述助手的专业角色、工作边界和回答方式。请写清楚处理前确认要求，并要求如实报告执行结果。")
        self.prompt.setMinimumHeight(190)
        editor_layout.addWidget(self.prompt, 1)
        self.updated_label = QLabel("更新时间：尚未保存", objectName="muted")
        editor_layout.addWidget(self.updated_label)

        actions = QHBoxLayout()
        self.save_button = QPushButton("保存更改")
        self.save_button.setObjectName("primary")
        self.save_button.clicked.connect(self.save_agent)
        self.activate_button = QPushButton("设为当前助手")
        self.activate_button.clicked.connect(self.activate_agent)
        self.toggle_button = QPushButton("停用助手")
        self.toggle_button.clicked.connect(self.toggle_enabled)
        self.delete_button = QPushButton("删除")
        self.delete_button.clicked.connect(self.delete_agent)
        for button in (self.save_button, self.activate_button, self.toggle_button, self.delete_button):
            actions.addWidget(button)
        editor_layout.addLayout(actions)
        splitter.addWidget(editor)
        splitter.setStretchFactor(0, 1)
        splitter.setStretchFactor(1, 3)
        splitter.setSizes([280, 800])
        root.addWidget(splitter, 1)

        for widget in (self.name, self.description, self.prompt):
            signal = widget.textChanged
            signal.connect(self._mark_dirty)
        self.provider.currentIndexChanged.connect(self._mark_dirty)
        self.enabled.toggled.connect(self._mark_dirty)
        self.prompt.textChanged.connect(self._update_prompt_count)
        self.refresh()

    def refresh(self):
        if self._dirty:
            self.refresh_list()
            return
        self._agents = self.database.list_agents()
        self._loading = True
        self.provider.clear()
        self.provider.addItem("使用默认模型", None)
        for item in self.database.list_providers():
            self.provider.addItem(item["name"] + ("（默认）" if item["is_default"] else ""), item["id"])
        self._loading = False
        self.refresh_list()
        if self.agent_id:
            index = self._row_for_id(self.agent_id)
            if index >= 0:
                self._select_row(index)
                return
        if self.agents.count():
            self._select_row(0)
        else:
            self.new_agent()

    def refresh_list(self, *_):
        selected_id = self.agent_id
        query = self.search.text().strip().casefold()
        mode = self.filter.currentData()
        active_id = self.database.get_setting("active_agent_id")
        self._agents = self.database.list_agents()
        self.agents.blockSignals(True)
        self.agents.clear()
        visible = []
        for agent in self._agents:
            is_active = agent["id"] == active_id
            if mode == "enabled" and not agent["enabled"]:
                continue
            if mode == "disabled" and agent["enabled"]:
                continue
            if mode == "active" and not is_active:
                continue
            if query and query not in (agent["name"] + " " + agent["description"]).casefold():
                continue
            status = "当前助手" if is_active else ("已启用" if agent["enabled"] else "已停用")
            model = self._model_label(agent.get("provider_id"))
            item = QListWidgetItem(f"{agent['name']}   ·   {status}\n{agent['description'] or model}")
            item.setData(Qt.ItemDataRole.UserRole, agent["id"])
            item.setToolTip(f"{agent['description']}\n模型：{model}\n更新时间：{agent['updated_at']}")
            self.agents.addItem(item)
            visible.append(agent["id"])
        self.agents.blockSignals(False)
        self.count_label.setText(f"{len(visible)} / {len(self._agents)} 个助手")
        row = next((i for i in range(self.agents.count()) if self.agents.item(i).data(Qt.ItemDataRole.UserRole) == selected_id), -1)
        if row >= 0:
            self.agents.blockSignals(True)
            self.agents.setCurrentRow(row)
            self.agents.blockSignals(False)

    def _model_label(self, provider_id):
        for item in self.database.list_providers():
            if item["id"] == provider_id:
                return item["model"]
        return "默认模型"

    def _row_for_id(self, agent_id):
        for row in range(self.agents.count()):
            if self.agents.item(row).data(Qt.ItemDataRole.UserRole) == agent_id:
                return row
        return -1

    def _select_row(self, row):
        self.agents.blockSignals(True)
        self.agents.setCurrentRow(row)
        self.agents.blockSignals(False)
        self.load_agent(row)

    def _on_row_changed(self, row):
        if row < 0:
            return
        target_id = self.agents.item(row).data(Qt.ItemDataRole.UserRole)
        if self._dirty and not self._confirm_discard():
            self._select_row(self._row_for_id(self.agent_id))
            return
        target_row = self._row_for_id(target_id)
        if target_row >= 0:
            self._select_row(target_row)

    def _confirm_discard(self):
        answer = QMessageBox.question(
            self, "尚有未保存的更改", "要先保存当前助手的更改吗？",
            QMessageBox.StandardButton.Save | QMessageBox.StandardButton.Discard | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Save,
        )
        if answer == QMessageBox.StandardButton.Save:
            return self.save_agent()
        if answer == QMessageBox.StandardButton.Discard:
            self._dirty = False
            if self.agent_id:
                current_row = self._row_for_id(self.agent_id)
                if current_row >= 0:
                    self.load_agent(current_row)
            return True
        return False

    def _mark_dirty(self, *_):
        if self._loading:
            return
        self._dirty = True
        self.state_label.setText("有未保存更改")

    def _update_prompt_count(self):
        self.prompt_count.setText(f"{len(self.prompt.toPlainText())} 字")

    def load_agent(self, row):
        if row < 0 or row >= self.agents.count():
            return
        agent_id = self.agents.item(row).data(Qt.ItemDataRole.UserRole)
        item = next((value for value in self.database.list_agents() if value["id"] == agent_id), None)
        if not item:
            return
        self._loading = True
        self.agent_id = agent_id
        self.name.setText(item["name"])
        self.description.setText(item["description"])
        self.prompt.setPlainText(item["system_prompt"])
        self.enabled.setChecked(bool(item["enabled"]))
        index = self.provider.findData(item["provider_id"])
        self.provider.setCurrentIndex(max(0, index))
        is_active = self.database.get_setting("active_agent_id") == agent_id
        self.editor_title.setText(item["name"])
        self.state_label.setText("当前助手" if is_active else ("已启用" if item["enabled"] else "已停用"))
        self.updated_label.setText(f"更新时间：{item['updated_at']}")
        self.activate_button.setEnabled(bool(item["enabled"]) and not is_active)
        self.toggle_button.setText("停用助手" if item["enabled"] else "启用助手")
        self.toggle_button.setEnabled(True)
        self.delete_button.setEnabled(True)
        self.export_button.setEnabled(True)
        self.duplicate_button.setEnabled(True)
        self._dirty = False
        self._loading = False
        self._update_prompt_count()

    def new_agent(self):
        if self._dirty and not self._confirm_discard():
            return
        self._loading = True
        self.agents.clearSelection()
        self.agent_id = None
        self.name.clear()
        self.description.clear()
        self.provider.setCurrentIndex(0)
        self.prompt.clear()
        self.enabled.setChecked(True)
        self.editor_title.setText("新建助手")
        self.state_label.setText("尚未保存")
        self.updated_label.setText("更新时间：尚未保存")
        self.activate_button.setEnabled(False)
        self.toggle_button.setEnabled(False)
        self.delete_button.setEnabled(False)
        self.export_button.setEnabled(False)
        self.duplicate_button.setEnabled(False)
        self._dirty = False
        self._loading = False
        self._update_prompt_count()

    def show_templates(self):
        menu = QMenu(self)
        for name in TEMPLATES:
            menu.addAction(name, lambda selected=name: self.apply_template(selected))
        menu.exec(self.template_button.mapToGlobal(self.template_button.rect().bottomLeft()))

    def apply_template(self, name):
        if self._dirty and not self._confirm_discard():
            return
        prompt, description = TEMPLATES[name]
        self.new_agent()
        self.name.setText(name)
        self.description.setText(description)
        self.prompt.setPlainText(prompt)
        self._dirty = True
        self.state_label.setText("模板已套用，尚未保存")

    def save_agent(self):
        try:
            self.agent_id = self.database.save_agent(
                self.agent_id, self.name.text(), self.description.text(),
                self.prompt.toPlainText(), self.provider.currentData(), self.enabled.isChecked(),
            )
            if not self.enabled.isChecked() and self.database.get_setting("active_agent_id") == self.agent_id:
                self.database.set_setting("active_agent_id", "")
            self._dirty = False
            self.refresh()
            self.state_label.setText("已保存")
            return True
        except Exception as exc:
            QMessageBox.warning(self, "保存失败", str(exc))
            return False

    def activate_agent(self):
        if self._dirty and not self.save_agent():
            return
        if not self.agent_id:
            return
        item = self.database.get_agent(self.agent_id)
        if not item:
            QMessageBox.information(self, "无法启用", "请先启用并保存此助手。")
            return
        self.database.set_setting("active_agent_id", self.agent_id)
        self.refresh()

    def toggle_enabled(self):
        if not self.agent_id:
            return
        self.enabled.setChecked(not self.enabled.isChecked())
        if not self.save_agent():
            self.enabled.setChecked(not self.enabled.isChecked())

    def duplicate_agent(self):
        if not self.agent_id:
            return
        if self._dirty and not self._confirm_discard():
            return
        source = next((item for item in self.database.list_agents() if item["id"] == self.agent_id), None)
        if not source:
            return
        self.new_agent()
        self.name.setText(source["name"] + " 副本")
        self.description.setText(source["description"])
        self.prompt.setPlainText(source["system_prompt"])
        self.enabled.setChecked(bool(source["enabled"]))
        index = self.provider.findData(source["provider_id"])
        self.provider.setCurrentIndex(max(0, index))
        self._dirty = True
        self.state_label.setText("副本尚未保存")

    def delete_agent(self):
        if not self.agent_id:
            return
        if QMessageBox.question(self, "删除智能体", "确定删除此助手吗？此操作无法撤销。") != QMessageBox.StandardButton.Yes:
            return
        if self.database.get_setting("active_agent_id") == self.agent_id:
            self.database.set_setting("active_agent_id", "")
        self.database.delete_agent(self.agent_id)
        self.agent_id = None
        self._dirty = False
        self.refresh()

    def export_agent(self):
        if not self.agent_id:
            return
        if self._dirty and not self._confirm_discard():
            return
        agent = next((item for item in self.database.list_agents() if item["id"] == self.agent_id), None)
        if not agent:
            return
        provider = self.database.get_provider(agent["provider_id"]) if agent["provider_id"] else None
        payload = {
            "format_version": 1,
            "agent": {
                "name": agent["name"],
                "description": agent["description"],
                "system_prompt": agent["system_prompt"],
                "enabled": bool(agent["enabled"]),
                "model": provider["model"] if provider else "",
            },
        }
        path, _ = QFileDialog.getSaveFileName(self, "导出助手配置", f"{agent['name']}.json", "JSON 文件 (*.json)")
        if not path:
            return
        try:
            Path(path).write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
            self.state_label.setText("配置已导出")
        except OSError as exc:
            QMessageBox.warning(self, "导出失败", str(exc))

    def import_agent(self):
        if self._dirty and not self._confirm_discard():
            return
        path, _ = QFileDialog.getOpenFileName(self, "导入助手配置", "", "JSON 文件 (*.json)")
        if not path:
            return
        try:
            payload = json.loads(Path(path).read_text(encoding="utf-8"))
            if not isinstance(payload, dict):
                raise ValueError("JSON 顶层必须是对象。")
            data = payload.get("agent") if payload.get("format_version") == 1 else None
            if not isinstance(data, dict):
                raise ValueError("文件格式不受支持，或缺少助手配置。")
            name = data.get("name")
            prompt = data.get("system_prompt")
            description = data.get("description", "")
            if not isinstance(name, str) or not name.strip() or not isinstance(prompt, str) or not prompt.strip():
                raise ValueError("助手名称和系统提示词必须是非空文本。")
            if not isinstance(description, str) or not isinstance(data.get("enabled", True), bool):
                raise ValueError("说明或启用状态字段格式不正确。")
            model = data.get("model", "")
            if not isinstance(model, str):
                raise ValueError("模型字段格式不正确。")
            providers = self.database.list_providers()
            provider_id = next((p["id"] for p in providers if model and p["model"] == model), None)
            self.agent_id = self.database.save_agent(None, name, description, prompt, provider_id, data.get("enabled", True))
            self._dirty = False
            self.refresh()
            if model and provider_id is None:
                QMessageBox.information(self, "已导入", "助手已导入；原模型未在本机配置，当前使用默认模型。")
            else:
                self.state_label.setText("助手已导入")
        except (OSError, json.JSONDecodeError, ValueError, TypeError) as exc:
            QMessageBox.warning(self, "导入失败", str(exc))
