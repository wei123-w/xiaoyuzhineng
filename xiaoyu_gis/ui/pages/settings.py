from __future__ import annotations

import importlib.metadata
import json
import sys
import tomllib
import re
import shutil
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QThread, Signal, Qt
from PySide6.QtCore import QTimer
from PySide6.QtGui import QDesktopServices
from PySide6.QtGui import QGuiApplication
from PySide6.QtCore import QUrl
from PySide6.QtWidgets import QWidget, QVBoxLayout, QLabel, QFormLayout, QLineEdit, QSpinBox, QPushButton, QHBoxLayout, QListWidget, QMessageBox, QComboBox, QCheckBox, QFileDialog, QStackedWidget, QSplitter, QScrollArea, QFrame, QGridLayout, QSizePolicy

from xiaoyu_gis.models.provider_catalog import PROVIDER_PRESETS, fetch_models
from xiaoyu_gis.config import APP_DIR


class ModelListWorker(QThread):
    completed = Signal(object, str)

    def __init__(self, base_url, api_key, protocol, timeout):
        super().__init__()
        self.base_url, self.api_key, self.protocol, self.timeout = base_url, api_key, protocol, timeout

    def run(self):
        try:
            self.completed.emit(fetch_models(self.base_url, self.api_key, self.protocol, self.timeout), "")
        except Exception as exc:
            self.completed.emit([], f"获取模型列表失败：{type(exc).__name__}: {exc}")


class ModelSettingsPanel(QWidget):
    def __init__(self, database):
        super().__init__()
        self.database = database
        self._provider_id = None
        self._protocol = "openai"
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.addWidget(QLabel("模型设置", objectName="title"))
        layout.addWidget(QLabel("选择供应商后自动填写接口地址和常用模型；填写密钥后自动获取账户可用模型。密钥使用系统凭据存储。", objectName="muted"))
        self.providers = QListWidget()
        self.providers.currentRowChanged.connect(self.load_provider)
        layout.addWidget(self.providers, 1)
        form = QFormLayout()
        self.vendor = QComboBox()
        for preset in PROVIDER_PRESETS:
            self.vendor.addItem(preset.name, preset.name)
        self.vendor.currentIndexChanged.connect(self.apply_vendor)
        self.name = QLineEdit()
        self.base_url = QLineEdit()
        self.base_url.setPlaceholderText("https://api.example.com/v1")
        self.model = QComboBox()
        self.model.setEditable(True)
        self.model.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self.fetch_models_button = QPushButton("获取模型")
        self.fetch_models_button.clicked.connect(self.fetch_model_list)
        self.model_row = QHBoxLayout()
        self.model_row.addWidget(self.model, 1)
        self.model_row.addWidget(self.fetch_models_button)
        self.secret = QLineEdit()
        self.secret.setEchoMode(QLineEdit.EchoMode.Password)
        self.secret.setPlaceholderText("留空表示保留已保存密钥")
        self.timeout = QSpinBox()
        self.timeout.setRange(5, 600)
        self.timeout.setValue(90)
        form.addRow("供应商", self.vendor)
        form.addRow("配置名称", self.name)
        form.addRow("接口地址", self.base_url)
        form.addRow("模型", self.model_row)
        form.addRow("API 密钥", self.secret)
        form.addRow("超时（秒）", self.timeout)
        layout.addLayout(form)
        row = QHBoxLayout()
        for label, callback in (("新建", self.new_provider), ("保存", self.save_provider), ("测试连接", self.test_connection), ("设为默认", self.set_default), ("删除配置", self.delete_provider)):
            button = QPushButton(label, objectName="primary" if label == "保存" else "")
            button.clicked.connect(callback)
            row.addWidget(button)
        layout.addLayout(row)
        self.status = QLabel("尚未配置模型。", objectName="muted")
        layout.addWidget(self.status)
        self.secret.editingFinished.connect(self.fetch_model_list)
        self.refresh()

    def refresh(self):
        selected_id = self._provider_id
        self.providers.clear()
        items = self.database.list_providers()
        for item in items:
            title = item["name"] or item["model"]
            if item["is_default"]:
                title += "（默认）"
            self.providers.addItem(title)
        self._provider_id = None
        if self.providers.count():
            selected_row = next((i for i, item in enumerate(items) if item["id"] == selected_id), 0)
            self.providers.setCurrentRow(selected_row)
        else:
            self.new_provider()

    def load_provider(self, row):
        items = self.database.list_providers()
        if row < 0 or row >= len(items):
            return
        item = items[row]
        self._provider_id = item["id"]
        self.vendor.blockSignals(True)
        vendor_index = self.vendor.findData(item["name"])
        if vendor_index < 0:
            vendor_index = self.vendor.findData("自定义 OpenAI 兼容接口")
        self.vendor.setCurrentIndex(max(0, vendor_index))
        self.vendor.blockSignals(False)
        preset = next((value for value in PROVIDER_PRESETS if value.name == self.vendor.currentData()), None)
        self._protocol = item.get("protocol", preset.protocol if preset else "openai")
        self.name.setText(item["name"])
        self.base_url.setText(item["base_url"])
        self._set_model_options(list(preset.models) if preset else [], item["model"])
        self.timeout.setValue(item["timeout"])
        self.secret.clear()
        self.status.setText("密钥已保存并遮蔽。" if item["has_secret"] else "此配置尚未保存密钥。")

    def apply_vendor(self, _index):
        preset = next((item for item in PROVIDER_PRESETS if item.name == self.vendor.currentData()), None)
        if not preset:
            return
        self._protocol = preset.protocol
        self.name.setText(preset.name)
        if preset.base_url:
            self.base_url.setText(preset.base_url)
        self._set_model_options(list(preset.models), preset.models[0] if preset.models else "")
        self.secret.setPlaceholderText("本地模型通常不需要密钥" if not preset.key_required else "请输入 API Key")
        if preset.name == "火山方舟（豆包）":
            self.model.setEditText("")
            self.model.lineEdit().setPlaceholderText("可选择账户可用模型 ID，也可输入自建推理接入点 ID")
            self.status.setText("填写 API Key 后读取账户可用模型；也支持手动填写自建推理接入点 ID。")
        elif preset.models:
            self.status.setText("已填入官方接口地址和常用模型；填写 API Key 后会自动尝试刷新可用模型列表。")
        if not preset.key_required:
            QTimer.singleShot(0, self.fetch_model_list)

    def _set_model_options(self, models, selected):
        self.model.blockSignals(True)
        self.model.clear()
        self.model.addItems(models)
        if selected:
            index = self.model.findText(selected)
            if index >= 0:
                self.model.setCurrentIndex(index)
            else:
                self.model.setEditText(selected)
        self.model.blockSignals(False)

    def fetch_model_list(self):
        if getattr(self, "_model_worker", None) and self._model_worker.isRunning():
            return
        key = self.secret.text().strip()
        if not key and self._provider_id:
            provider = self.database.get_provider(self._provider_id)
            key = provider.get("api_key", "") if provider else ""
        self.fetch_models_button.setEnabled(False)
        self.status.setText("正在读取该密钥可用的模型…")
        self._model_worker = ModelListWorker(self.base_url.text().strip(), key, self._protocol, self.timeout.value())
        self._model_worker.completed.connect(self._models_received)
        self._model_worker.start()

    def _models_received(self, models, error):
        self.fetch_models_button.setEnabled(True)
        if models:
            selected = self.model.currentText()
            self._set_model_options(models, selected or models[0])
            self.status.setText(f"已读取 {len(models)} 个可用模型，可在下拉框中选择。")
        elif error:
            self.status.setText(error + "仍可从预置列表选择或手动输入模型标识。")

    def new_provider(self):
        self._provider_id = None
        custom_index = self.vendor.findData("自定义 OpenAI 兼容接口")
        self.vendor.setCurrentIndex(max(0, custom_index))
        self._protocol = "openai"
        self._set_model_options([], "")
        for field in (self.name, self.base_url, self.secret):
            field.clear()
        self.timeout.setValue(90)
        self.status.setText("填写新模型服务配置。")

    def save_provider(self):
        try:
            self._provider_id = self.database.save_provider(
                self._provider_id, self.name.text().strip(), self.base_url.text().strip(),
                self.model.currentText().strip(), self.secret.text(), self.timeout.value(), self._protocol,
            )
            self.secret.clear()
            self.refresh()
            self.status.setText("模型配置已保存，密钥未写入普通配置文件。")
            return True
        except Exception as exc:
            QMessageBox.warning(self, "保存失败", str(exc))
            return False

    def test_connection(self):
        if not self._provider_id and (not self.name.text().strip() or not self.base_url.text().strip() or not self.model.currentText().strip()):
            QMessageBox.information(self, "配置未填写", "请先选择供应商并选择模型；本地模型至少填写模型名称。")
            return
        if not self.save_provider():
            return
        provider = self.database.get_provider(self._provider_id) if self._provider_id else None
        if not provider:
            return
        from xiaoyu_gis.services.conversation import ConnectionWorker
        self._worker = ConnectionWorker(provider)
        self._worker.completed.connect(self._connection_done)
        self._worker.start()
        self.status.setText("正在测试模型连接…")

    def _connection_done(self, ok, message):
        self.status.setText(message)

    def set_default(self):
        row = self.providers.currentRow()
        items = self.database.list_providers()
        if 0 <= row < len(items):
            self.database.set_default_provider(items[row]["id"])
            self.refresh()

    def delete_provider(self):
        row = self.providers.currentRow()
        items = self.database.list_providers()
        if not 0 <= row < len(items):
            return
        item = items[row]
        if QMessageBox.question(self, "删除模型配置", f"确定删除“{item['name']}”及其系统凭据吗？") != QMessageBox.StandardButton.Yes:
            return
        self.database.delete_provider(item["id"])
        self._provider_id = None
        self.refresh()
        self.status.setText("模型配置已删除。")


class EnvironmentWorker(QThread):
    completed = Signal(object, object)

    def __init__(self, runtime, executable=""):
        super().__init__()
        self.runtime = runtime
        self.executable = executable

    def run(self):
        versions = {}
        for distribution in ("geopandas", "shapely", "pyproj"):
            try:
                versions[distribution] = importlib.metadata.version(distribution)
            except importlib.metadata.PackageNotFoundError:
                versions[distribution] = "未安装"
            except Exception as exc:
                versions[distribution] = f"检测失败：{exc}"
        info = self.runtime.verify(self.executable) if self.executable else self.runtime.detect()
        self.completed.emit(versions, info)


class SettingsPage(QWidget):
    preferences_changed = Signal(object)
    data_changed = Signal()
    runtime_changed = Signal(object)

    def __init__(self, database, runtime, bridge=None):
        super().__init__()
        self.database = database
        self.runtime = runtime
        self.bridge = bridge
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(10)
        layout.addWidget(QLabel("设置", objectName="title"))
        layout.addWidget(QLabel("管理模型连接、对话行为、GIS 环境和本地数据。", objectName="muted"))
        splitter = QSplitter(Qt.Orientation.Horizontal)
        self.categories = QListWidget()
        self.categories.setObjectName("settingsCategories")
        for title in ("模型服务", "助手接入", "常规与对话", "GIS 环境", "数据管理", "应用信息"):
            self.categories.addItem(title)
        self.panels = QStackedWidget()
        self.model_panel = ModelSettingsPanel(database)
        self.panels.addWidget(self.model_panel)
        self.assistant_panel = self._assistant_panel()
        self.panels.addWidget(self.assistant_panel)
        self.panels.addWidget(self._general_panel())
        self.environment_panel = self._environment_panel()
        self.panels.addWidget(self.environment_panel)
        self.panels.addWidget(self._data_panel())
        self.panels.addWidget(self._about_panel())
        self.categories.currentRowChanged.connect(self.panels.setCurrentIndex)
        self.categories.setCurrentRow(0)
        splitter.addWidget(self.categories)
        splitter.addWidget(self.panels)
        splitter.setSizes([190, 1000])
        layout.addWidget(splitter, 1)
        self._assistant_timer = QTimer(self)
        self._assistant_timer.setInterval(1500)
        self._assistant_timer.timeout.connect(self.refresh_assistant_status)
        self._assistant_timer.start()

    def refresh(self):
        self.model_panel.refresh()
        self._load_general()
        self._load_assistant_settings()
        self.refresh_assistant_status()

    def _assistant_panel(self):
        panel = QScrollArea()
        panel.setWidgetResizable(True)
        panel.setFrameShape(QFrame.Shape.NoFrame)
        panel.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        content = QWidget()
        content.setMinimumWidth(0)
        content.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        layout = QVBoxLayout(content)
        layout.setContentsMargins(16, 14, 16, 18)
        layout.setSpacing(12)
        layout.addWidget(QLabel("助手接入", objectName="section"))
        layout.addWidget(QLabel("设置桌面端与 ArcGIS Pro 插件的本机连接，也可把 MCP 服务接入 Codex、Claude Desktop、WorkBuddy 等外部助手。", objectName="muted"))
        status_card = QFrame(objectName="sideCard")
        status_layout = QVBoxLayout(status_card)
        status_layout.setContentsMargins(14, 12, 14, 12)
        status_layout.setSpacing(6)
        status_layout.addWidget(QLabel("小鱼智能连接状态", objectName="section"))
        self.assistant_service_status = QLabel("桥接服务：检查中…", objectName="contextMeta")
        self.assistant_plugin_status = QLabel("ArcGIS Pro 插件：等待状态", objectName="contextMeta")
        self.assistant_endpoint = QLabel("连接地址：—", objectName="contextMeta")
        self.assistant_mcp_status = QLabel("外部助手 MCP：未启动", objectName="contextMeta")
        for label in (self.assistant_service_status, self.assistant_plugin_status, self.assistant_endpoint, self.assistant_mcp_status):
            label.setWordWrap(True)
            status_layout.addWidget(label)
        layout.addWidget(status_card)
        form = QFormLayout()
        self.assistant_host = QLineEdit("127.0.0.1")
        self.assistant_host.setReadOnly(True)
        self.assistant_port = QSpinBox()
        self.assistant_port.setRange(0, 65535)
        self.assistant_port.setSpecialValueText("自动分配")
        self.assistant_auto_start = QCheckBox("桌面端启动时自动启动桥接")
        self.assistant_auto_mcp = QCheckBox("自动启动桥接时同时启动 MCP 服务")
        form.addRow("监听地址", self.assistant_host)
        form.addRow("本机端口（0 为自动）", self.assistant_port)
        form.addRow("启动行为", self.assistant_auto_start)
        form.addRow("外部助手", self.assistant_auto_mcp)
        layout.addLayout(form)
        actions = QGridLayout()
        save = QPushButton("保存接入设置", objectName="primary")
        save.clicked.connect(self.save_assistant_settings)
        start = QPushButton("启动 / 重新连接")
        start.clicked.connect(self.start_assistant_services)
        stop = QPushButton("停止桥接")
        stop.clicked.connect(self.stop_assistant_services)
        ping = QPushButton("诊断 Pro 连接")
        ping.clicked.connect(self.diagnose_assistant_connection)
        for index, button in enumerate((save, start, stop, ping)):
            actions.addWidget(button, index // 2, index % 2)
        actions.setColumnStretch(0, 1)
        actions.setColumnStretch(1, 1)
        layout.addLayout(actions)
        self.copy_assistant_mcp = QPushButton("复制外部助手 MCP 配置")
        self.copy_assistant_mcp.clicked.connect(self.copy_assistant_mcp_configuration)
        mcp_actions = QHBoxLayout()
        self.start_assistant_mcp = QPushButton("启动 MCP 服务")
        self.start_assistant_mcp.clicked.connect(self.start_assistant_mcp_service)
        mcp_actions.addWidget(self.start_assistant_mcp)
        mcp_actions.addWidget(self.copy_assistant_mcp)
        mcp_actions.addStretch(1)
        layout.addLayout(mcp_actions)
        self.assistant_message = QLabel("令牌不会显示在页面；复制配置时才会写入剪贴板。重启桥接后，Pro 插件可通过工具栏的重连图标重新读取连接配置。", objectName="muted")
        self.assistant_message.setWordWrap(True)
        layout.addWidget(self.assistant_message)

        clients = QFrame(objectName="sideCard")
        clients_layout = QVBoxLayout(clients)
        clients_layout.setContentsMargins(16, 14, 16, 14)
        clients_layout.setSpacing(10)
        clients_layout.addWidget(QLabel("一键接入外部助手", objectName="section"))
        clients_layout.addWidget(QLabel("一键配置会先启动本机 MCP，再把连接项合并写入对应助手的用户配置；已有配置会先备份并保留。豆包桌面端通过自定义连接器添加。", objectName="muted"))
        client_column = QVBoxLayout()
        client_column.setSpacing(8)
        self.external_assistant_cards = {}
        codex_card = self._assistant_client_card("codex", "Codex", "写入 Codex 用户配置，并备份原配置。", self.connect_codex)
        workbuddy_card = self._assistant_client_card("workbuddy", "WorkBuddy Code", "合并写入用户级 MCP 配置，不覆盖其他服务器。", self.connect_workbuddy)
        doubao_card = self._assistant_client_card("doubao", "豆包桌面端", "准备本机 MCP 配置，并引导你在自定义连接器中完成添加。", self.show_doubao_setup)
        for card in (codex_card, workbuddy_card, doubao_card):
            client_column.addWidget(card)
        clients_layout.addLayout(client_column)
        layout.addWidget(clients)

        manual = QFrame(objectName="sideCard")
        manual_layout = QVBoxLayout(manual)
        manual_layout.setContentsMargins(16, 14, 16, 14)
        manual_layout.setSpacing(8)
        manual_layout.addWidget(QLabel("手动 MCP 接入", objectName="section"))
        manual_layout.addWidget(QLabel("支持手动添加的助手：复制配置后，在助手的 MCP 设置中新增 Streamable HTTP 服务。配置会包含本机访问令牌，请勿发给他人。", objectName="muted"))
        manual_layout.addWidget(QLabel("服务名称：xiaoyu-gis · 传输：Streamable HTTP · 地址：", objectName="muted"))
        self.manual_mcp_endpoint = QLabel("启动后显示", objectName="contextMeta")
        self.manual_mcp_endpoint.setWordWrap(True)
        self.manual_mcp_endpoint.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        manual_layout.addWidget(self.manual_mcp_endpoint)
        self.manual_mcp_button = QPushButton("复制手动接入配置")
        self.manual_mcp_button.clicked.connect(self.copy_assistant_mcp_configuration)
        manual_layout.addWidget(self.manual_mcp_button, 0, Qt.AlignmentFlag.AlignLeft)
        layout.addWidget(manual)

        guide = QFrame(objectName="sideCard")
        guide_layout = QVBoxLayout(guide)
        guide_layout.setContentsMargins(16, 14, 16, 14)
        guide_layout.setSpacing(8)
        guide_layout.addWidget(QLabel("连接流程", objectName="section"))
        guide_text = QLabel(
            "① 保存监听端口与启动选项，再点击「启动 / 重新连接」。桌面端桥接用于桌面应用和 Pro 插件同步；MCP 服务用于外部助手连接。\n"
            "② 使用外部助手时，先启动 MCP 服务（勾选自动启动，或在 GIS 插件中心点击重新连接）。然后点击上方「复制外部助手 MCP 配置」。\n"
            "③ 打开外部助手的 MCP / 连接器设置，新增本地 HTTP MCP 服务，并粘贴刚复制的配置。不同助手的设置入口名称可能不同。\n"
            "④ 按外部助手提示保存配置并重新加载或新建会话；确认助手能列出小鱼 GIS 工具后即可使用。\n"
            "⑤ ArcGIS Pro 插件未连接时，确认 Pro 已打开且小鱼助手面板已加载，再点插件工具栏的重连图标；可用「诊断 Pro 连接」检查心跳。",
            objectName="muted")
        guide_text.setWordWrap(True)
        guide_text.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        guide_layout.addWidget(guide_text)
        layout.addWidget(guide)

        details = QFrame(objectName="sideCard")
        details_layout = QVBoxLayout(details)
        details_layout.setContentsMargins(16, 14, 16, 14)
        details_layout.setSpacing(7)
        details_layout.addWidget(QLabel("连接信息与安全说明", objectName="section"))
        self.assistant_config_details = QLabel("桥接地址：本机回环地址（127.0.0.1）\nMCP 地址：启动后显示在 GIS 插件中心\n配置文件：" + str(APP_DIR / "bridge.json"), objectName="muted")
        self.assistant_config_details.setWordWrap(True)
        self.assistant_config_details.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        details_layout.addWidget(self.assistant_config_details)
        details_layout.addWidget(QLabel("桥接与 MCP 仅绑定本机回环地址。访问令牌不会显示在设置页；复制 MCP 配置会将令牌放入剪贴板，请只粘贴到你信任的助手配置中。停止桥接会同时中断 Pro 插件同步。", objectName="muted"))
        layout.addWidget(details)
        layout.addStretch(1)
        self._load_assistant_settings()
        self.refresh_assistant_status()
        panel.setWidget(content)
        return panel

    def _assistant_client_card(self, client_id, title, description, callback):
        card = QFrame(objectName="externalAssistantCard")
        card.setMinimumWidth(0)
        card_layout = QHBoxLayout(card)
        card_layout.setContentsMargins(12, 12, 12, 12)
        card_layout.setSpacing(12)
        text_panel = QWidget()
        text_panel.setMinimumWidth(0)
        text_panel.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        text_layout = QVBoxLayout(text_panel)
        text_layout.setContentsMargins(0, 0, 0, 0)
        text_layout.setSpacing(5)
        text_layout.addWidget(QLabel(title, objectName="contextTitle"))
        detail = QLabel(description, objectName="muted")
        detail.setMinimumWidth(0)
        detail.setWordWrap(True)
        text_layout.addWidget(detail)
        status = QLabel("尚未接入", objectName="assistantClientStatus")
        status.setMinimumWidth(0)
        status.setWordWrap(True)
        text_layout.addWidget(status)
        card_layout.addWidget(text_panel, 1)
        button = QPushButton("一键连接")
        button.setObjectName("assistantConnectButton")
        button.setFixedSize(156, 40)
        button.setVisible(True)
        button.clicked.connect(callback)
        card_layout.addWidget(button)
        card.client_id = client_id
        card.status_label = status
        card.action_button = button
        self.external_assistant_cards[client_id] = card
        return card

    def _save_assistant_client_state(self, client_id, status, config_path=""):
        self.database.set_setting(f"assistant_{client_id}_configured", "1")
        self.database.set_setting(f"assistant_{client_id}_status", status)
        if config_path:
            self.database.set_setting(f"assistant_{client_id}_config_path", str(config_path))
        self.refresh_assistant_status()

    def _refresh_external_assistant_cards(self, mcp_running):
        for client_id, card in getattr(self, "external_assistant_cards", {}).items():
            configured = self.database.get_setting(f"assistant_{client_id}_configured", "0") == "1"
            if not configured:
                card.status_label.setText("尚未接入 · 点击一键连接")
                card.action_button.setText("一键连接")
                continue
            if client_id == "doubao":
                connected = self.database.get_setting("assistant_doubao_status", "") == "connected"
                detail = "已确认接入" if connected else "配置已准备 · 等待豆包端确认"
                card.action_button.setText("已连接 ✓" if connected else "继续配置")
            else:
                detail = "接入成功 · MCP 服务运行中" if mcp_running else "已写入配置 · MCP 服务未启动"
                card.action_button.setText("已连接 ✓" if mcp_running else "启动并重连")
            card.status_label.setText("✓ " + detail)

    def _active_assistant_mcp(self):
        if not self.bridge:
            raise RuntimeError("桥接服务不可用。")
        if not self.bridge.mcp_status().get("running"):
            self.bridge.start()
            result = self.bridge.start_mcp()
            if not result.get("running"):
                raise RuntimeError(result.get("error") or "MCP 服务启动失败。")
        if self.database:
            self.database.set_setting("plugin_bridge_auto_start", "1")
            self.database.set_setting("plugin_bridge_auto_mcp", "1")
            self.assistant_auto_start.setChecked(True)
            self.assistant_auto_mcp.setChecked(True)
        status = self.bridge.mcp_status()
        service = getattr(self.bridge, "_mcp_service", None)
        token = getattr(service, "token", "") if service else ""
        if not status.get("running") or not status.get("endpoint") or not token:
            raise RuntimeError("MCP 服务尚未就绪，请重试。")
        self.refresh_assistant_status()
        return status["endpoint"], token

    @staticmethod
    def _backup_config(path):
        if not path.exists():
            return None
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        backup = path.with_name(path.name + ".bak-" + stamp)
        shutil.copy2(path, backup)
        return backup

    @staticmethod
    def _unique_mcp_name(existing, base="xiaoyu-gis"):
        if base not in existing:
            return base
        suffix = 2
        while f"{base}-{suffix}" in existing:
            suffix += 1
        return f"{base}-{suffix}"

    def connect_codex(self):
        try:
            endpoint, token = self._active_assistant_mcp()
            path = Path.home() / ".codex" / "config.toml"
            path.parent.mkdir(parents=True, exist_ok=True)
            original = path.read_text(encoding="utf-8") if path.exists() else ""
            parsed = tomllib.loads(original) if original.strip() else {}
            servers = parsed.get("mcp_servers", {})
            managed = re.search(r"(?ms)^# 小鱼智能 MCP 接入\r?\n^\[mcp_servers\.([A-Za-z0-9_-]+)\]\r?\n.*?(?=^\[|\Z)", original)
            name = managed.group(1) if managed else self._unique_mcp_name(servers)
            block = (f"# 小鱼智能 MCP 接入\n[mcp_servers.{name}]\n"
                     f"url = {json.dumps(endpoint)}\n"
                     f"http_headers = {{ Authorization = {json.dumps('Bearer ' + token)} }}\n")
            backup = self._backup_config(path)
            updated = original[:managed.start()] + block + original[managed.end():] if managed else original.rstrip() + "\n\n" + block
            path.write_text(updated, encoding="utf-8")
            self._save_assistant_client_state("codex", "configured", path)
            self.assistant_message.setText(f"Codex MCP 配置已写入：{path}。请在 Codex 设置中刷新 MCP，或重启 Codex。" + (f" 原配置备份：{backup}" if backup else ""))
        except Exception as exc:
            self.assistant_message.setText(f"Codex 接入失败：{type(exc).__name__}: {exc}")

    def connect_workbuddy(self):
        try:
            endpoint, token = self._active_assistant_mcp()
            home = Path.home()
            # WorkBuddy Code 官方用户级配置目录为 .codebuddy；兼容已存在的 WorkBuddy 通用目录。
            candidates = [home / ".codebuddy" / "mcp.json", home / ".workbuddy" / "mcp.json"]
            path = next((candidate for candidate in candidates if candidate.exists()), candidates[0])
            path.parent.mkdir(parents=True, exist_ok=True)
            original = json.loads(path.read_text(encoding="utf-8-sig")) if path.exists() else {}
            if not isinstance(original, dict):
                raise ValueError("MCP 配置根节点不是 JSON 对象，未修改原文件。")
            servers = original.setdefault("mcpServers", {})
            if not isinstance(servers, dict):
                raise ValueError("现有 mcpServers 不是对象，未修改原文件。")
            managed = next((name for name, value in servers.items() if isinstance(value, dict) and value.get("description") == "由小鱼智能管理的本机 ArcGIS Pro MCP 服务"), None)
            name = managed or self._unique_mcp_name(servers)
            servers[name] = {"type": "streamableHttp", "url": endpoint, "headers": {"Authorization": "Bearer " + token}, "description": "由小鱼智能管理的本机 ArcGIS Pro MCP 服务"}
            backup = self._backup_config(path)
            path.write_text(json.dumps(original, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            self._save_assistant_client_state("workbuddy", "configured", path)
            self.assistant_message.setText(f"WorkBuddy MCP 配置已合并写入：{path}。请在 WorkBuddy 的 MCP 设置中刷新或重新打开客户端。" + (f" 原配置备份：{backup}" if backup else ""))
        except Exception as exc:
            self.assistant_message.setText(f"WorkBuddy 接入失败：{type(exc).__name__}: {exc}")

    def show_doubao_setup(self):
        try:
            endpoint, token = self._active_assistant_mcp()
        except Exception as exc:
            self.assistant_message.setText(f"MCP 服务启动失败：{exc}")
            return
        self.manual_mcp_endpoint.setText(endpoint)
        configuration = {"mcpServers": {"xiaoyu-gis": {"type": "streamableHttp", "url": endpoint, "headers": {"Authorization": "Bearer " + token}}}}
        QGuiApplication.clipboard().setText(json.dumps(configuration, ensure_ascii=False, indent=2))
        self.assistant_message.setText("豆包接入配置已复制；请在豆包自定义连接器中按步骤填写。配置含本机令牌，请勿公开。")
        QMessageBox.information(
            self, "豆包桌面端接入步骤",
            "1. 打开豆包桌面端，在对话区进入「插件 / 技能 / 伙伴」或「自定义连接器」。\n"
            "2. 添加自定义 MCP 连接器，传输选择 HTTP / Streamable HTTP。\n"
            f"3. 服务地址填写：{endpoint}\n"
            "4. 如果界面支持导入 JSON，粘贴已复制的配置；如果需要分项填写，地址使用上方 MCP 地址，请从剪贴板 JSON 的 headers.Authorization 复制 Bearer 值。\n"
            "5. 保存并连接，确认连接器显示可用。若豆包当前版本不提供自定义请求头，使用 WorkBuddy 或 Codex 一键接入，或选择支持 Bearer HTTP 认证的 MCP 客户端。")
        if QMessageBox.question(self, "确认豆包连接", "你已在豆包桌面端保存连接器并确认连接成功了吗？") == QMessageBox.StandardButton.Yes:
            self._save_assistant_client_state("doubao", "connected", "豆包桌面端自定义连接器")
            self.assistant_message.setText("豆包接入状态已保存。下次启动桌面端后仍会显示已确认接入；本机 MCP 服务会按已保存设置自动启动。")
        else:
            self._save_assistant_client_state("doubao", "prepared", "")
            self.assistant_message.setText("接入配置已准备。完成豆包端添加后，再点击此处并确认连接，即可保存接入状态。")

    def copy_assistant_mcp_configuration(self):
        if not self.bridge:
            self.assistant_message.setText("桥接服务不可用。请重启桌面端后再试。")
            return
        status = self.bridge.mcp_status()
        service = getattr(self.bridge, "_mcp_service", None)
        token = getattr(service, "token", "") if service else ""
        if not status.get("running") or not token:
            self.assistant_message.setText("MCP 尚未启动。请先勾选「自动启动桥接时同时启动 MCP 服务」并保存，或到 GIS 插件中心点击「重新连接」。")
            return
        configuration = {"mcpServers": {"xiaoyu-gis": {"type": "streamableHttp", "url": status["endpoint"], "headers": {"Authorization": "Bearer " + token}}}}
        QGuiApplication.clipboard().setText(json.dumps(configuration, ensure_ascii=False, indent=2))
        self.assistant_message.setText("MCP 配置已复制到剪贴板。请粘贴到外部助手的 MCP 配置中，保存后重新加载助手。配置包含本机访问令牌，请勿公开分享。")

    def start_assistant_mcp_service(self):
        if not self.bridge:
            self.assistant_message.setText("桥接服务不可用。请重启桌面端后再试。")
            return
        try:
            self.bridge.start()
            result = self.bridge.start_mcp()
            if result.get("running"):
                self.assistant_message.setText("MCP 服务已启动。现在可以复制配置并添加到外部助手。")
            else:
                self.assistant_message.setText("MCP 启动失败：" + str(result.get("error") or "请检查服务状态。"))
        except OSError as exc:
            self.assistant_message.setText(f"桥接启动失败，无法启动 MCP：{exc}")
        self.refresh_assistant_status()

    def _load_assistant_settings(self):
        if not hasattr(self, "assistant_port"):
            return
        try:
            self.assistant_port.setValue(int(self.database.get_setting("plugin_bridge_port", "0")))
        except (TypeError, ValueError):
            self.assistant_port.setValue(0)
        self.assistant_auto_start.setChecked(self.database.get_setting("plugin_bridge_auto_start", "0") == "1")
        self.assistant_auto_mcp.setChecked(self.database.get_setting("plugin_bridge_auto_mcp", "0") == "1")

    def refresh_assistant_status(self):
        if not hasattr(self, "assistant_service_status") or not self.bridge:
            return
        try:
            state = self.bridge.status()
            if self.bridge.running:
                self.assistant_service_status.setText("桥接服务：运行中" if state.get("connected") else "桥接服务：运行中，等待 ArcGIS Pro 插件心跳")
                self.assistant_endpoint.setText(f"连接地址：http://127.0.0.1:{self.bridge.port}（本机回环地址）")
            else:
                self.assistant_service_status.setText("桥接服务：未启动")
                self.assistant_endpoint.setText("连接地址：—")
            if state.get("connected"):
                self.assistant_plugin_status.setText(f"ArcGIS Pro 插件：已连接 · {state.get('project') or '工程已同步'}")
            else:
                self.assistant_plugin_status.setText("ArcGIS Pro 插件：尚未连接；请打开 Pro 助手面板，或使用插件工具栏重连")
            mcp = self.bridge.mcp_status()
            mcp_endpoint = mcp.get("endpoint") if mcp.get("running") else "未启动"
            self.assistant_mcp_status.setText(f"外部助手 MCP：运行中 · {mcp_endpoint}" if mcp.get("running") else "外部助手 MCP：未启动")
            self.manual_mcp_endpoint.setText(mcp_endpoint)
            self._refresh_external_assistant_cards(bool(mcp.get("running")))
            if hasattr(self, "assistant_config_details"):
                self.assistant_config_details.setText(
                    f"桥接地址：http://127.0.0.1:{self.bridge.port if self.bridge.running else '—'}（本机回环）\n"
                    f"MCP 地址：{mcp_endpoint}\n配置文件：{APP_DIR / 'bridge.json'}")
        except Exception as exc:
            self.assistant_service_status.setText(f"桥接服务：状态读取失败（{exc}）")

    def save_assistant_settings(self):
        old_port = self.database.get_setting("plugin_bridge_port", "0")
        port = str(self.assistant_port.value())
        self.database.set_setting("plugin_bridge_port", port)
        self.database.set_setting("plugin_bridge_auto_start", "1" if self.assistant_auto_start.isChecked() else "0")
        self.database.set_setting("plugin_bridge_auto_mcp", "1" if self.assistant_auto_mcp.isChecked() else "0")
        try:
            if self.bridge:
                if self.bridge.running and old_port != port:
                    self.bridge.stop()
                    self.bridge.start()
                elif self.assistant_auto_start.isChecked() and not self.bridge.running:
                    self.bridge.start()
                if self.bridge.running and self.assistant_auto_mcp.isChecked():
                    self.bridge.start_mcp()
                elif self.bridge.running:
                    self.bridge.stop_mcp()
            self.assistant_message.setText("接入设置已保存并应用。若端口发生变化，请点击 Pro 插件工具栏的重连图标。")
        except OSError as exc:
            self.assistant_message.setText(f"设置已保存，但桥接启动失败：{exc}")
        self.refresh_assistant_status()

    def start_assistant_services(self):
        if not self.bridge:
            return
        try:
            port = self.bridge.start()
            mcp_note = ""
            if self.assistant_auto_mcp.isChecked():
                result = self.bridge.start_mcp()
                mcp_note = "；MCP 已启动" if result.get("running") else "；MCP 启动失败：" + str(result.get("error", "未知错误"))
            self.assistant_message.setText(f"桌面桥接已启动，端口 {port}{mcp_note}。Pro 插件会自动重试，也可点击插件顶部重连图标。")
        except OSError as exc:
            self.assistant_message.setText(f"桥接启动失败：{exc}。请更换端口或设为自动分配后重试。")
        self.refresh_assistant_status()

    def stop_assistant_services(self):
        if self.bridge:
            self.bridge.stop()
        self.assistant_message.setText("本机桥接与 MCP 服务已停止；ArcGIS Pro 插件下次启动或重连时会重新读取状态。")
        self.refresh_assistant_status()

    def diagnose_assistant_connection(self):
        if not self.bridge or not self.bridge.running:
            self.assistant_message.setText("桥接服务未启动。请先启动桥接，再在 ArcGIS Pro 插件中重连。")
            return
        state = self.bridge.status()
        if not state.get("connected"):
            self.assistant_message.setText("桌面桥接正在监听，但尚未收到 Pro 心跳。请确认 ArcGIS Pro 已启动并打开小鱼助手，然后点插件顶部的重连图标。")
            return
        command_id = self.bridge.enqueue_command("ping")
        self.assistant_message.setText(f"已发送连接诊断（{command_id[:8]}），等待 Pro 插件响应。")
        QTimer.singleShot(3500, lambda: self._finish_assistant_diagnostic(command_id))

    def _finish_assistant_diagnostic(self, command_id):
        result = self.bridge.command_result(command_id) if self.bridge else None
        if result:
            self.assistant_message.setText("诊断成功：" + (result.get("message") or "ArcGIS Pro 插件已响应。"))
        else:
            self.assistant_message.setText("暂未收到插件响应。检查 Pro 助手面板状态，或点击插件顶部重连图标后重试。")

    def _general_panel(self):
        panel = QWidget()
        layout = QVBoxLayout(panel)
        layout.addWidget(QLabel("常规与对话", objectName="section"))
        layout.addWidget(QLabel("配置输入习惯和 GIS 输出文件的默认位置。", objectName="muted"))
        form = QFormLayout()
        self.enter_sends = QCheckBox("按回车发送消息（Shift+回车始终换行）")
        self.output_directory = QLineEdit()
        self.output_directory.setPlaceholderText("留空时使用系统文档目录")
        directory_row = QHBoxLayout()
        directory_row.addWidget(self.output_directory, 1)
        browse = QPushButton("选择目录…")
        browse.clicked.connect(self._choose_output_directory)
        directory_row.addWidget(browse)
        self.output_format = QComboBox()
        self.output_format.addItem("GeoPackage（.gpkg）", ".gpkg")
        self.output_format.addItem("GeoJSON（.geojson）", ".geojson")
        self.output_format.addItem("Shapefile（.shp）", ".shp")
        form.addRow("输入行为", self.enter_sends)
        form.addRow("默认输出目录", directory_row)
        form.addRow("默认矢量格式", self.output_format)
        layout.addLayout(form)
        save = QPushButton("保存常规设置", objectName="primary")
        save.clicked.connect(self.save_general)
        layout.addWidget(save)
        self.general_status = QLabel("", objectName="muted")
        layout.addWidget(self.general_status)
        layout.addStretch(1)
        self._load_general()
        return panel

    def _load_general(self):
        if not hasattr(self, "enter_sends"):
            return
        self.enter_sends.setChecked(self.database.get_setting("chat_enter_sends", "1") != "0")
        self.output_directory.setText(self.database.get_setting("default_output_directory", ""))
        index = self.output_format.findData(self.database.get_setting("default_vector_format", ".gpkg"))
        self.output_format.setCurrentIndex(max(0, index))

    def _choose_output_directory(self):
        path = QFileDialog.getExistingDirectory(self, "选择默认 GIS 输出目录", self.output_directory.text().strip() or str(Path.home()))
        if path:
            self.output_directory.setText(path)

    def save_general(self):
        directory = self.output_directory.text().strip()
        if directory and not Path(directory).is_dir():
            answer = QMessageBox.question(self, "目录不存在", "该目录当前不存在，是否创建？")
            if answer != QMessageBox.StandardButton.Yes:
                return
            try:
                Path(directory).mkdir(parents=True, exist_ok=True)
            except OSError as exc:
                QMessageBox.warning(self, "无法创建目录", str(exc))
                return
        values = {
            "chat_enter_sends": "1" if self.enter_sends.isChecked() else "0",
            "default_output_directory": directory,
            "default_vector_format": self.output_format.currentData(),
        }
        for key, value in values.items():
            self.database.set_setting(key, value)
        self.preferences_changed.emit(values)
        self.general_status.setText("常规设置已保存并应用。")

    def _environment_panel(self):
        panel = QWidget()
        layout = QVBoxLayout(panel)
        layout.addWidget(QLabel("GIS 环境", objectName="section"))
        layout.addWidget(QLabel("点击检测系统是否安装 ArcGIS Pro，并分别验证 ArcPy 解释器和 GIS Python 依赖。", objectName="muted"))
        self.arcgis_install_status = QLabel("ArcGIS Pro：尚未检测", objectName="contextMeta")
        self.arcpy_status = QLabel("ArcPy：尚未检测", objectName="contextMeta")
        layout.addWidget(self.arcgis_install_status)
        layout.addWidget(self.arcpy_status)
        self.package_status = QLabel("GeoPandas：尚未检测\nShapely：尚未检测\nPyProj：尚未检测", objectName="contextMeta")
        layout.addWidget(self.package_status)
        controls = QHBoxLayout()
        self.detect_button = QPushButton("开始检测", objectName="primary")
        self.detect_button.clicked.connect(self.detect_environment)
        controls.addWidget(self.detect_button)
        controls.addStretch(1)
        layout.addLayout(controls)
        self.manual_box = QWidget()
        manual_layout = QVBoxLayout(self.manual_box)
        manual_layout.setContentsMargins(0, 8, 0, 0)
        manual_layout.addWidget(QLabel("未检测到可用 ArcPy 环境。若已安装 ArcGIS Pro，请手动选择其 Python 解释器；若系统未安装 ArcGIS Pro，需先安装后才能运行 ArcPy。", objectName="muted"))
        path_row = QHBoxLayout()
        self.python_path = QLineEdit(self.database.get_setting("arcpy_python_path", ""))
        self.python_path.setPlaceholderText(r"选择 ArcGIS Pro Python\envs\arcgispro-py3\python.exe")
        path_row.addWidget(self.python_path, 1)
        choose = QPushButton("浏览…")
        choose.clicked.connect(self.choose_python)
        path_row.addWidget(choose)
        self.verify_button = QPushButton("验证并保存")
        self.verify_button.clicked.connect(self.verify_python)
        path_row.addWidget(self.verify_button)
        manual_layout.addLayout(path_row)
        self.manual_box.setVisible(bool(self.database.get_setting("arcpy_python_path", "")))
        layout.addWidget(self.manual_box)
        self.environment_message = QLabel("", objectName="muted")
        self.environment_message.setWordWrap(True)
        layout.addWidget(self.environment_message)
        layout.addStretch(1)
        return panel

    def detect_environment(self):
        if getattr(self, "_environment_worker", None) and self._environment_worker.isRunning():
            return
        self.detect_button.setEnabled(False)
        self.environment_message.setText("正在检测 ArcGIS Pro、ArcPy 和 GIS 依赖，请稍候…")
        self._environment_worker = EnvironmentWorker(self.runtime)
        self._environment_worker.completed.connect(self._environment_detected)
        self._environment_worker.start()

    def _environment_detected(self, versions, info):
        self.detect_button.setEnabled(True)
        self.arcgis_install_status.setText("ArcGIS Pro：已安装" if info.installed else "ArcGIS Pro：未检测到安装")
        self.arcpy_status.setText(("ArcPy：可用（" + info.executable + "）") if info.available else "ArcPy：不可用")
        self.package_status.setText("\n".join(f"{name}：{version}" for name, version in versions.items()))
        self.environment_message.setText(info.message)
        self.manual_box.setVisible(not info.available)
        self.about_environment_status.setText("ArcGIS Pro：" + ("已安装" if info.installed else "未检测到安装") + "；" + ("ArcPy：可用" if info.available else "ArcPy：不可用"))
        if info.available:
            self.runtime.configured_path = info.executable
            self.database.set_setting("arcpy_python_path", info.executable)
            self.python_path.setText(info.executable)
        if info.install_path:
            self.runtime.configured_install_path = info.install_path
            self.database.set_setting("arcgis_pro_install_path", info.install_path)
        self.runtime_changed.emit(info)

    def choose_python(self):
        path, _ = QFileDialog.getOpenFileName(self, "选择 ArcGIS Pro Python 解释器", self.python_path.text().strip() or "", "Python 解释器 (python.exe);;所有文件 (*.*)")
        if path:
            self.python_path.setText(path)

    def verify_python(self):
        path = self.python_path.text().strip()
        if not path:
            QMessageBox.information(self, "选择解释器", "请先选择 ArcGIS Pro Python 的 python.exe。")
            return
        if getattr(self, "_environment_worker", None) and self._environment_worker.isRunning():
            return
        self.verify_button.setEnabled(False)
        self.environment_message.setText("正在验证所选解释器能否导入 ArcPy…")
        self._environment_worker = EnvironmentWorker(self.runtime, path)
        self._environment_worker.completed.connect(self._manual_path_verified)
        self._environment_worker.start()

    def _manual_path_verified(self, versions, info):
        self.verify_button.setEnabled(True)
        self.package_status.setText("\n".join(f"{name}：{version}" for name, version in versions.items()))
        self.environment_message.setText(info.message)
        self.about_environment_status.setText("ArcGIS Pro：" + ("已安装" if info.installed else "未检测到安装") + "；" + ("ArcPy：可用" if info.available else "ArcPy：不可用"))
        self.arcgis_install_status.setText("ArcGIS Pro：已安装" if info.installed else "ArcGIS Pro：未检测到安装")
        if not info.available:
            self.arcpy_status.setText("ArcPy：验证失败")
            self.runtime_changed.emit(info)
            return
        self.runtime.configured_path = info.executable
        self.database.set_setting("arcpy_python_path", info.executable)
        self.arcpy_status.setText("ArcPy：可用（" + info.executable + "）")
        self.manual_box.setVisible(False)
        self.environment_message.setText("解释器验证成功，已保存并应用到 Python 脚本页面。")
        if info.install_path:
            self.runtime.configured_install_path = info.install_path
            self.database.set_setting("arcgis_pro_install_path", info.install_path)
        self.runtime_changed.emit(info)

    def _data_panel(self):
        panel = QWidget()
        layout = QVBoxLayout(panel)
        layout.addWidget(QLabel("数据管理", objectName="section"))
        from xiaoyu_gis.config import DB_PATH
        self.data_paths = QLabel(f"数据库：{DB_PATH}\n应用目录：{APP_DIR}", objectName="contextMeta")
        self.data_paths.setWordWrap(True)
        layout.addWidget(self.data_paths)
        actions = QHBoxLayout()
        backup = QPushButton("备份数据库…")
        backup.clicked.connect(self.backup_database)
        restore = QPushButton("从备份恢复…")
        restore.clicked.connect(self.restore_database)
        actions.addWidget(backup)
        actions.addWidget(restore)
        layout.addLayout(actions)
        clear_row = QHBoxLayout()
        clear_tasks = QPushButton("清空任务历史…")
        clear_tasks.clicked.connect(self.clear_tasks)
        clear_conversations = QPushButton("清空对话记录…")
        clear_conversations.clicked.connect(self.clear_conversations)
        clear_row.addWidget(clear_tasks)
        clear_row.addWidget(clear_conversations)
        layout.addLayout(clear_row)
        layout.addWidget(QLabel("数据库备份包含本地配置、智能体、工作流、知识库和历史记录；API 密钥由 Windows 系统凭据存储管理，不包含在备份中。", objectName="muted"))
        self.data_status = QLabel("", objectName="muted")
        layout.addWidget(self.data_status)
        layout.addStretch(1)
        return panel

    def backup_database(self):
        from xiaoyu_gis.config import DB_PATH
        default = str(Path.home() / f"小鱼智能备份_{datetime.now():%Y%m%d_%H%M%S}.sqlite3")
        path, _ = QFileDialog.getSaveFileName(self, "备份本地数据库", default, "SQLite 数据库 (*.sqlite3 *.db)")
        if not path:
            return
        try:
            self.database.backup_to(path)
            self.data_status.setText("数据库备份完成：" + path)
        except Exception as exc:
            QMessageBox.warning(self, "备份失败", str(exc))

    def restore_database(self):
        path, _ = QFileDialog.getOpenFileName(self, "选择数据库备份", "", "SQLite 数据库 (*.sqlite3 *.db);;所有文件 (*.*)")
        if not path:
            return
        answer = QMessageBox.question(self, "确认恢复数据库", "恢复将替换当前的本地配置、助手、工作流、知识库和历史记录。当前数据库会先生成回滚备份；API 密钥仍由系统凭据单独管理。确定继续吗？", QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel, QMessageBox.StandardButton.Cancel)
        if answer != QMessageBox.StandardButton.Yes:
            return
        try:
            rollback = self.database.restore_from(path)
            self.database.initialize()
            self.data_status.setText("数据库已恢复。恢复前回滚副本：" + str(rollback))
            self.data_changed.emit()
        except Exception as exc:
            QMessageBox.warning(self, "恢复失败", str(exc))

    def clear_tasks(self):
        answer = QMessageBox.question(self, "清空任务历史", "将删除所有 GIS 工具、脚本、工作流和数据检查任务记录，不影响其他数据。确定继续吗？", QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel, QMessageBox.StandardButton.Cancel)
        if answer == QMessageBox.StandardButton.Yes:
            self.database.clear_tasks()
            self.data_status.setText("任务历史已清空。")
            self.data_changed.emit()

    def clear_conversations(self):
        answer = QMessageBox.question(self, "清空对话记录", "将删除所有本地对话及消息，不影响模型、智能体、工作流或知识库。确定继续吗？", QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel, QMessageBox.StandardButton.Cancel)
        if answer == QMessageBox.StandardButton.Yes:
            self.database.clear_conversations()
            self.data_status.setText("对话记录已清空。")
            self.data_changed.emit()

    def _about_panel(self):
        panel = QWidget()
        layout = QVBoxLayout(panel)
        layout.addWidget(QLabel("应用信息", objectName="section"))
        from xiaoyu_gis.config import DB_PATH
        info = QLabel(f"小鱼智能 · GIS AI 助手\n版本：0.1.0\nPython：{sys.version.split()[0]}\n配置目录：{APP_DIR}\n数据库：{DB_PATH}", objectName="contextMeta")
        info.setWordWrap(True)
        layout.addWidget(info)
        self.about_environment_status = QLabel("GIS 环境：尚未检测", objectName="muted")
        layout.addWidget(self.about_environment_status)
        open_folder = QPushButton("打开应用数据目录")
        open_folder.clicked.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(APP_DIR))))
        layout.addWidget(open_folder)
        layout.addStretch(1)
        return panel
