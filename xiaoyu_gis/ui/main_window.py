from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, QSize, QTimer, QPoint
from PySide6.QtGui import QPixmap, QPainter, QIcon, QColor, QFont, QPainterPath
from PySide6.QtWidgets import (
    QMainWindow, QWidget, QHBoxLayout, QVBoxLayout, QFrame, QLabel, QPushButton,
    QStackedWidget, QSplitter, QFileDialog, QLineEdit, QComboBox, QGridLayout,
    QScrollArea, QMessageBox, QDialog, QListWidget, QListWidgetItem,
)

from xiaoyu_gis.gis.registry import ToolRegistry
from xiaoyu_gis.services.plugin_bridge import PluginBridge
from xiaoyu_gis.services.arcpy_runtime import ArcPyRuntime
from xiaoyu_gis.services.task_runner import TaskRunner
from xiaoyu_gis.ui.pages.chat import ChatPage
from xiaoyu_gis.ui.pages.home import HomePage
from xiaoyu_gis.ui.pages.scripts import ScriptsPage
from xiaoyu_gis.ui.pages.settings import SettingsPage
from xiaoyu_gis.ui.pages.tools import ToolsPage
from xiaoyu_gis.ui.pages.agents import AgentsPage
from xiaoyu_gis.ui.pages.workflows import WorkflowsPage
from xiaoyu_gis.ui.pages.knowledge import KnowledgePage
from xiaoyu_gis.ui.pages.checks import ChecksPage
from xiaoyu_gis.ui.pages.history import HistoryPage
from xiaoyu_gis.ui.pages.skills import SkillsPage
from xiaoyu_gis.ui.pages.gis_plugin import GisPluginPage


class HeaderBar(QFrame):
    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            handle = self.window().windowHandle()
            if handle:
                handle.startSystemMove()
        super().mousePressEvent(event)

    def mouseDoubleClickEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            window = self.window()
            window.showNormal() if window.isMaximized() else window.showMaximized()
        super().mouseDoubleClickEvent(event)


def _glyph_pixmap(glyph, color, size=24):
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(QColor(color))
    painter.setFont(QFont("Segoe UI Symbol", int(size * 0.72), QFont.Weight.DemiBold))
    painter.drawText(pixmap.rect(), Qt.AlignmentFlag.AlignCenter, glyph)
    painter.end()
    return pixmap


def _bell_pixmap(size=22):
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    pen = painter.pen()
    pen.setColor(QColor("#173c75"))
    pen.setWidthF(1.7)
    painter.setPen(pen)
    path = QPainterPath()
    path.moveTo(5, 15)
    path.cubicTo(7, 13, 6, 9, 7, 7)
    path.cubicTo(8, 3, 14, 3, 15, 7)
    path.cubicTo(16, 9, 15, 13, 17, 15)
    painter.drawPath(path)
    painter.drawLine(5, 16, 17, 16)
    painter.drawArc(9, 16, 4, 4, 180 * 16, 180 * 16)
    painter.end()
    return pixmap


class MainWindow(QMainWindow):
    NAV_ITEMS = [
        ("home", "⌂", "首页"), ("chat", "◈", "智能对话"),
        ("agents", "♧", "智能体中心"), ("tools", "◇", "GIS 工具箱"),
        ("workflow", "▦", "工作流"), ("knowledge", "▤", "知识库"),
        ("check", "☷", "数据检查"), ("scripts", "▣", "Python 脚本"),
        ("history", "◷", "任务历史"), ("skills", "✦", "Skills 管理"), ("gis_plugin", "⌘", "GIS 插件"),
        ("settings", "⚙", "设置"),
    ]

    def __init__(self, database):
        super().__init__()
        self.database = database
        self.registry = ToolRegistry()
        self.runner = TaskRunner(self)
        self.plugin_bridge = PluginBridge(database)
        self.runtime = ArcPyRuntime(database.get_setting("arcpy_python_path", ""), database.get_setting("arcgis_pro_install_path", ""))
        self.setWindowTitle("小鱼智能 · GIS AI 助手")
        icon_path = Path(__file__).resolve().parents[2] / "resources" / "xiaoyu_gis_icon.ico"
        if icon_path.is_file():
            self.setWindowIcon(QIcon(str(icon_path)))
        self.setWindowFlags(Qt.WindowType.Window | Qt.WindowType.FramelessWindowHint)
        self.resize(1540, 940)
        self.setMinimumSize(1100, 700)
        root = QWidget(objectName="root")
        outer = QVBoxLayout(root)
        outer.setContentsMargins(8, 6, 8, 8)
        outer.setSpacing(6)
        outer.addWidget(self._topbar())

        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setObjectName("mainSplitter")
        splitter.addWidget(self._sidebar())
        splitter.addWidget(self._center())
        splitter.addWidget(self._rightpanel())
        splitter.setStretchFactor(0, 0)
        splitter.setStretchFactor(1, 1)
        splitter.setStretchFactor(2, 0)
        splitter.setSizes([178, 1050, 360])
        outer.addWidget(splitter, 1)
        self.setCentralWidget(root)
        self.navigate("home")
        self._last_plugin_connected = bool(self.plugin_bridge.status().get("connected"))
        self._notification_timer = QTimer(self)
        self._notification_timer.setInterval(2000)
        self._notification_timer.timeout.connect(self._watch_notification_events)
        self._notification_timer.start()
        self.refresh_notification_badge()
        QTimer.singleShot(0, self._auto_start_plugin_bridge)
        QTimer.singleShot(0, self.pages["settings"].detect_environment)

    def _auto_start_plugin_bridge(self):
        if self.database.get_setting("plugin_bridge_auto_start", "0") != "1":
            return
        try:
            self.plugin_bridge.start()
            if self.database.get_setting("plugin_bridge_auto_mcp", "0") == "1":
                self.plugin_bridge.start_mcp()
            self.pages["settings"].refresh_assistant_status()
            self.pages["gis_plugin"].refresh_connection()
        except OSError:
            self.pages["settings"].refresh_assistant_status()

    def _runtime_detected(self, info):
        self.pages["scripts"].refresh_runtime(info)
        self.pages["gis_plugin"].apply_runtime_info(info)
        signature = "|".join((
            "已安装" if info.installed else "未安装",
            "ArcPy可用" if info.available else "ArcPy不可用",
            str(info.install_path or ""),
            str(info.executable or ""),
        ))
        try:
            if self.database.get_setting("last_gis_notification_signature", "") != signature:
                status = ("ArcGIS Pro 已安装" if info.installed else "未检测到 ArcGIS Pro") + "；" + ("ArcPy 环境可用" if info.available else "未找到可用 ArcPy 环境")
                path = info.executable or info.install_path
                if path:
                    status += "\n" + str(path)
                self.database.add_notification("environment", "GIS 环境检测完成", status)
                self.database.set_setting("last_gis_notification_signature", signature)
                self.refresh_notification_badge()
        except Exception:
            pass

    def _watch_notification_events(self):
        try:
            status = self.plugin_bridge.status()
            connected = bool(status.get("connected"))
            if connected != self._last_plugin_connected:
                if connected:
                    project = str(status.get("project") or "ArcGIS Pro 已连接")
                    detail = f"已连接到当前工程：{project}"
                    title = "ArcGIS Pro 插件已连接"
                else:
                    detail = "桌面端暂时没有收到 ArcGIS Pro 插件心跳。重新打开插件面板或启动桌面桥接即可恢复。"
                    title = "ArcGIS Pro 插件已断开"
                self.database.add_notification("plugin", title, detail)
                self._last_plugin_connected = connected
            self.refresh_notification_badge()
        except Exception:
            pass

    def refresh_notification_badge(self):
        if not hasattr(self, "notification_badge"):
            return
        try:
            unread = self.database.count_unread_notifications()
        except Exception:
            unread = 0
        self.notification_badge.setText("99+" if unread > 99 else str(unread))
        self.notification_badge.setVisible(unread > 0)

    def show_notification_center(self):
        if getattr(self, "_notification_dialog", None) and self._notification_dialog.isVisible():
            self._notification_dialog.raise_()
            return
        dialog = QDialog(self, Qt.WindowType.Popup | Qt.WindowType.FramelessWindowHint)
        dialog.setObjectName("notificationDialog")
        dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        dialog.setFixedSize(390, 470)
        self._notification_dialog = dialog
        layout = QVBoxLayout(dialog)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setSpacing(8)
        header = QHBoxLayout()
        heading = QLabel("通知中心")
        heading.setObjectName("notificationHeading")
        header.addWidget(heading)
        header.addStretch(1)
        unread_label = QLabel()
        unread_label.setObjectName("muted")
        header.addWidget(unread_label)
        layout.addLayout(header)
        notifications = QListWidget()
        notifications.setObjectName("notificationList")
        notifications.setSpacing(4)
        notifications.setWordWrap(True)
        layout.addWidget(notifications, 1)

        def reload_items():
            notifications.clear()
            try:
                records = self.database.list_notifications(50)
                unread_label.setText(f"{self.database.count_unread_notifications()} 条未读")
            except Exception as exc:
                unread_label.setText("暂时无法读取")
                item = QListWidgetItem("通知数据读取失败\n" + str(exc))
                item.setFlags(Qt.ItemFlag.NoItemFlags)
                notifications.addItem(item)
                return
            if not records:
                empty = QListWidgetItem("目前没有通知\n任务结果、插件连接和 GIS 环境变化会显示在这里。")
                empty.setFlags(Qt.ItemFlag.NoItemFlags)
                notifications.addItem(empty)
                return
            for record in records:
                marker = "●" if not record["is_read"] else "○"
                title = str(record["title"])
                message = str(record["message"] or "")[:180]
                created = str(record["created_at"] or "")
                item = QListWidgetItem(f"{marker}  {title}\n{message}\n{created}")
                item.setData(Qt.ItemDataRole.UserRole, record)
                item.setToolTip(message)
                item.setSizeHint(QSize(350, 86))
                notifications.addItem(item)

        reload_items()
        notifications.itemClicked.connect(lambda item: self._open_notification(item, dialog))
        actions = QHBoxLayout()
        mark_read = QPushButton("全部标为已读")
        mark_read.clicked.connect(lambda: self._mark_all_notifications_read(reload_items))
        clear_read = QPushButton("清除已读")
        clear_read.clicked.connect(lambda: self._clear_read_notifications(reload_items))
        close_button = QPushButton("完成")
        close_button.setObjectName("primary")
        close_button.clicked.connect(dialog.close)
        actions.addWidget(mark_read)
        actions.addWidget(clear_read)
        actions.addStretch(1)
        actions.addWidget(close_button)
        layout.addLayout(actions)
        global_pos = self.notification_button.mapToGlobal(QPoint(0, self.notification_button.height() + 4))
        current_screen = self.screen()
        screen = current_screen.availableGeometry() if current_screen else self.frameGeometry()
        x = min(max(screen.left() + 8, global_pos.x() + self.notification_button.width() - dialog.width()), max(screen.left() + 8, screen.right() - dialog.width() - 8))
        y = min(max(global_pos.y(), screen.top() + 8), max(screen.top() + 8, screen.bottom() - dialog.height() - 8))
        dialog.move(x, y)
        dialog.show()

    def _mark_all_notifications_read(self, reload_items):
        try:
            self.database.mark_all_notifications_read()
            self.refresh_notification_badge()
            reload_items()
        except Exception as exc:
            QMessageBox.warning(self, "通知操作失败", f"无法更新通知已读状态：{exc}")

    def _clear_read_notifications(self, reload_items):
        try:
            self.database.clear_read_notifications()
            self.refresh_notification_badge()
            reload_items()
        except Exception as exc:
            QMessageBox.warning(self, "通知操作失败", f"无法清除已读通知：{exc}")

    def _open_notification(self, item, dialog):
        record = item.data(Qt.ItemDataRole.UserRole)
        if not record:
            return
        try:
            self.database.mark_notification_read(record["id"])
            self.refresh_notification_badge()
        except Exception as exc:
            QMessageBox.warning(self, "通知操作失败", f"无法标记通知为已读：{exc}")
            return
        dialog.close()
        kind = record.get("kind")
        if kind == "task":
            self.navigate("history")
        elif kind in ("plugin", "environment"):
            self.navigate("gis_plugin")

    def _topbar(self):
        bar = HeaderBar(objectName="topbar")
        bar.setFixedHeight(56)
        layout = QHBoxLayout(bar)
        layout.setContentsMargins(16, 4, 16, 4)
        logo_path = Path(__file__).resolve().parents[2] / "resources" / "xiaoyu_gis_icon.png"
        logo = QLabel()
        if logo_path.exists():
            logo.setPixmap(QPixmap(str(logo_path)).scaled(38, 38, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
        layout.addWidget(logo)
        brand = QLabel("小鱼智能 · GIS AI 助手")
        brand.setStyleSheet("font-size:16px;font-weight:700;color:#123d7a")
        layout.addWidget(brand)
        layout.addStretch(1)
        self.search = QLineEdit()
        self.search.setObjectName("globalSearch")
        self.search.setPlaceholderText("⌕  搜索功能、工具或输入你的需求…    Ctrl+K")
        self.search.setFixedWidth(490)
        self.search.returnPressed.connect(self._submit_search)
        layout.addWidget(self.search)
        layout.addStretch(1)
        model_picker = QFrame(objectName="modelPicker")
        model_layout = QHBoxLayout(model_picker)
        model_layout.setContentsMargins(10, 2, 6, 2)
        model_layout.setSpacing(5)
        self.model_status = QLabel("●")
        self.model_status.setObjectName("modelStatus")
        model_layout.addWidget(self.model_status)
        self.model_selector = QComboBox()
        self.model_selector.setObjectName("topModelSelector")
        self.model_selector.setMinimumWidth(150)
        self.model_selector.setMaximumWidth(200)
        self.refresh_models()
        self.model_selector.currentIndexChanged.connect(self._select_chat_model)
        self.model_selector.activated.connect(self._activate_model_choice)
        model_layout.addWidget(self.model_selector)
        layout.addWidget(model_picker)
        notification = QPushButton()
        notification.setObjectName("topIconButton")
        notification.setFixedSize(42, 42)
        notification.setIcon(QIcon(_bell_pixmap()))
        notification.setIconSize(QSize(22, 22))
        notification.setToolTip("通知")
        notification.setAccessibleName("通知中心")
        notification.clicked.connect(self.show_notification_center)
        self.notification_button = notification
        self.notification_badge = QLabel("0", notification)
        self.notification_badge.setObjectName("notificationBadge")
        self.notification_badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.notification_badge.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.notification_badge.setGeometry(25, 0, 21, 18)
        self.notification_badge.hide()
        layout.addWidget(notification)
        self.maximize_button = QPushButton("□")
        self.maximize_button.setObjectName("windowControl")
        self.maximize_button.setToolTip("最大化")
        self.maximize_button.clicked.connect(self.toggle_maximized)
        minimize = QPushButton("—")
        minimize.setObjectName("windowControl")
        minimize.clicked.connect(self.showMinimized)
        close = QPushButton("×")
        close.setObjectName("windowClose")
        close.clicked.connect(self.close)
        layout.addWidget(minimize)
        layout.addWidget(self.maximize_button)
        layout.addWidget(close)
        return bar

    def toggle_maximized(self):
        if self.isMaximized():
            self.showNormal()
            self.maximize_button.setText("□")
        else:
            self.showMaximized()
            self.maximize_button.setText("❐")

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            pos = event.position().toPoint()
            margin = 6
            edges = Qt.Edge(0)
            if pos.x() <= margin:
                edges |= Qt.Edge.LeftEdge
            elif pos.x() >= self.width() - margin:
                edges |= Qt.Edge.RightEdge
            if pos.y() <= margin:
                edges |= Qt.Edge.TopEdge
            elif pos.y() >= self.height() - margin:
                edges |= Qt.Edge.BottomEdge
            if edges:
                handle = self.windowHandle()
                if handle:
                    handle.startSystemResize(edges)
                    return
        super().mousePressEvent(event)

    def refresh_models(self):
        if not hasattr(self, "model_selector"):
            return
        selected = self.model_selector.currentData()
        self.model_selector.blockSignals(True)
        self.model_selector.clear()
        providers = self.database.list_providers()
        for provider in providers:
            self.model_selector.addItem(provider["model"], provider["id"])
        if not providers:
            self.model_selector.addItem("模型未配置", None)
        wanted = selected
        if wanted is None:
            default = next((item for item in providers if item["is_default"]), providers[0] if providers else None)
            wanted = default["id"] if default else None
        selected_index = self.model_selector.findData(wanted)
        if selected_index >= 0:
            self.model_selector.setCurrentIndex(selected_index)
        self.model_selector.blockSignals(False)
        configured = bool(providers)
        self.model_status.setStyleSheet(f"color:{'#20aa66' if configured else '#93a1b4'};font-size:12px")
        self.model_status.setToolTip("已保存模型配置；连接状态请在设置页测试。" if configured else "尚未添加模型配置。")
        self._select_chat_model(self.model_selector.currentIndex())

    def _select_chat_model(self, index):
        provider_id = self.model_selector.itemData(index)
        chat = getattr(self, "chat_page", None)
        if provider_id is None:
            if chat:
                chat.refresh_models()
            return
        if chat:
            chat.refresh_models()
            match = chat.model.findData(provider_id)
            if match >= 0:
                chat.model.setCurrentIndex(match)

    def _activate_model_choice(self, index):
        if self.model_selector.itemData(index) is None:
            self.navigate("settings")

    def _select_top_model(self, provider_id):
        index = self.model_selector.findData(provider_id)
        if index >= 0 and index != self.model_selector.currentIndex():
            self.model_selector.setCurrentIndex(index)

    def _submit_search(self):
        value = self.search.text().strip()
        if not value:
            return
        self.navigate("chat")
        self.chat_page.input.setPlainText(value)
        self.chat_page.input.setFocus()

    def _sidebar(self):
        side = QFrame(objectName="sidebar")
        side.setMinimumWidth(166)
        side.setMaximumWidth(205)
        layout = QVBoxLayout(side)
        layout.setContentsMargins(7, 10, 7, 8)
        layout.setSpacing(2)
        self.nav_buttons = {}
        for key, symbol, title in self.NAV_ITEMS:
            icon = QIcon()
            icon.addPixmap(_glyph_pixmap(symbol, "#173c75"), QIcon.Mode.Normal, QIcon.State.Off)
            icon.addPixmap(_glyph_pixmap(symbol, "#ffffff"), QIcon.Mode.Normal, QIcon.State.On)
            button = QPushButton(title, objectName="nav")
            button.setIcon(icon)
            button.setIconSize(QSize(20, 20))
            button.setCheckable(True)
            button.setMinimumHeight(43)
            button.clicked.connect(lambda checked=False, name=key: self.navigate(name))
            layout.addWidget(button)
            self.nav_buttons[key] = button
        layout.addStretch(1)
        self.sidebar_brand = QLabel()
        self.sidebar_brand.setObjectName("sidebarBrand")
        self.sidebar_brand.setAlignment(Qt.AlignmentFlag.AlignCenter)
        asset = Path(__file__).resolve().parents[2] / "resources" / "sidebar_brand.png"
        if asset.exists():
            self.sidebar_brand.setPixmap(QPixmap(str(asset)))
            self.sidebar_brand.setScaledContents(True)
        self.sidebar_brand.setFixedHeight(254)
        layout.addWidget(self.sidebar_brand)
        return side

    def _center(self):
        self.stack = QStackedWidget()
        self.chat_page = ChatPage(self.database, self.registry, self.runner)
        self.chat_page.model_settings_requested.connect(lambda: self.navigate("settings"))
        self.chat_page.model_changed.connect(self._select_top_model)
        self.chat_page.external_assistant_requested.connect(lambda: self.navigate("gis_plugin"))
        self.home_page = HomePage(self.chat_page, self.navigate)
        self.pages = {
            "home": self.home_page,
            "chat": self.home_page,
            "tools": ToolsPage(self.registry, self.runner),
            "scripts": ScriptsPage(self.database, self.runtime, self.runner, self.plugin_bridge),
            "settings": SettingsPage(self.database, self.runtime, self.plugin_bridge),
            "agents": AgentsPage(self.database),
            "workflow": WorkflowsPage(self.database, self.registry, self.runner),
            "knowledge": KnowledgePage(self.database),
            "check": ChecksPage(self.database, self.registry, self.runner),
            "history": HistoryPage(self.database, self.plugin_bridge),
            "skills": SkillsPage(),
            "gis_plugin": GisPluginPage(self.runtime, self.database, self.plugin_bridge),
        }
        self.pages["tools"].database = self.database
        self.pages["tools"].refresh_tools()
        self.pages["settings"].preferences_changed.connect(self._apply_preferences)
        self.pages["settings"].data_changed.connect(self._database_changed)
        self.pages["settings"].runtime_changed.connect(self._runtime_detected)
        self.pages["gis_plugin"].request_environment_detection.connect(self.pages["settings"].detect_environment)
        for name in ("home", "tools", "scripts", "settings", "agents", "workflow", "knowledge", "check", "history", "skills", "gis_plugin"):
            self.stack.addWidget(self.pages[name])
        return self.stack

    def _apply_preferences(self, values):
        if "chat_enter_sends" in values:
            self.chat_page.input.send_on_enter = values["chat_enter_sends"] == "1"
        if "default_output_directory" in values or "default_vector_format" in values:
            self.pages["tools"].refresh_tools()

    def _database_changed(self):
        self.chat_page.create_session()
        self.pages["settings"].refresh()
        self.pages["agents"].refresh()
        self.pages["workflow"].refresh()
        self.pages["knowledge"].refresh()
        self.pages["history"].refresh()
        self.runtime.configured_path = self.database.get_setting("arcpy_python_path", "")
        self.runtime.configured_install_path = self.database.get_setting("arcgis_pro_install_path", "")
        self.refresh_models()
        self.refresh_recent_tasks()

    def _rightpanel(self):
        outer = QFrame(objectName="rightColumn")
        outer.setMinimumWidth(328)
        outer.setMaximumWidth(398)
        layout = QVBoxLayout(outer)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(7)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        content = QWidget()
        cards = QVBoxLayout(content)
        cards.setContentsMargins(0, 0, 0, 0)
        cards.setSpacing(7)
        cards.addWidget(self._context_card())
        cards.addWidget(self._toolbox_card())
        cards.addWidget(self._recent_card())
        cards.addStretch(1)
        scroll.setWidget(content)
        layout.addWidget(scroll)
        return outer

    def _context_card(self):
        card = QFrame(objectName="sideCard")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(12, 10, 12, 12)
        head = QHBoxLayout()
        head.addWidget(QLabel("●  当前工程上下文", objectName="section"))
        head.addStretch(1)
        refresh = QPushButton("⟳")
        refresh.setObjectName("linkButton")
        refresh.setToolTip("刷新数据上下文")
        refresh.clicked.connect(self.refresh_context)
        head.addWidget(refresh)
        layout.addLayout(head)
        self.context_name = QLabel("尚未加载工程或图层")
        self.context_name.setObjectName("contextTitle")
        self.context_name.setWordWrap(True)
        layout.addWidget(self.context_name)
        self.context_path = QLabel("选择一个本地矢量数据文件以开始分析")
        self.context_path.setObjectName("muted")
        self.context_path.setWordWrap(True)
        layout.addWidget(self.context_path)
        self.context_meta = QLabel("坐标系：—\n图层数量：—")
        self.context_meta.setObjectName("contextMeta")
        layout.addWidget(self.context_meta)
        add_data = QPushButton("＋  添加 GIS 数据")
        add_data.clicked.connect(self.choose_context)
        layout.addWidget(add_data)
        return card

    def _toolbox_card(self):
        card = QFrame(objectName="sideCard")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(12, 10, 12, 12)
        head = QHBoxLayout()
        head.addWidget(QLabel("◇  GIS 工具箱", objectName="section"))
        head.addStretch(1)
        self.toolbox_toggle = QPushButton("收起⌃")
        self.toolbox_toggle.setObjectName("linkButton")
        self.toolbox_toggle.clicked.connect(self.toggle_toolbox)
        head.addWidget(self.toolbox_toggle)
        layout.addLayout(head)
        self.toolbox_body = QWidget()
        body = QVBoxLayout(self.toolbox_body)
        body.setContentsMargins(0, 0, 0, 0)
        self.tool_search = QLineEdit()
        self.tool_search.setPlaceholderText("⌕  搜索工具…")
        self.tool_search.textChanged.connect(self.filter_tools)
        body.addWidget(self.tool_search)
        categories = QHBoxLayout()
        for title in ("全部", "矢量处理", "栅格处理", "坐标系", "更多⌄"):
            button = QPushButton(title)
            button.setObjectName("categoryTab")
            button.setEnabled(title in ("全部", "矢量处理", "坐标系"))
            categories.addWidget(button)
        body.addLayout(categories)
        self.tool_buttons = []
        grid = QGridLayout()
        grid.setSpacing(6)
        tool_items = [
            ("⌗", "裁剪", "clip"), ("⬡", "缓冲区", "buffer"),
            ("⌖", "投影转换", "project"), ("▦", "面积统计", "geometry_stats"),
            ("⊕", "数据检查", "check_vector"), ("↔", "字段计算", None),
            ("▤", "格式导出", "export_vector"), ("◉", "要素信息", "inspect_vector"),
        ]
        for i, (icon, label, tool_name) in enumerate(tool_items):
            button = QPushButton(f"{icon}\n{label}")
            button.setObjectName("toolTile")
            button.setMinimumHeight(72)
            button.setEnabled(tool_name is not None)
            button.clicked.connect(lambda checked=False, name=tool_name: self.open_tool(name))
            grid.addWidget(button, i // 4, i % 4)
            self.tool_buttons.append((button, label))
        body.addLayout(grid)
        layout.addWidget(self.toolbox_body)
        return card

    def _recent_card(self):
        card = QFrame(objectName="sideCard")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(12, 10, 12, 12)
        head = QHBoxLayout()
        head.addWidget(QLabel("▣  最近任务", objectName="section"))
        head.addStretch(1)
        more = QPushButton("更多  ›")
        more.setObjectName("linkButton")
        more.clicked.connect(lambda: self.navigate("history"))
        head.addWidget(more)
        layout.addLayout(head)
        self.recent_task_body = QVBoxLayout()
        self.recent_task_body.setSpacing(3)
        layout.addLayout(self.recent_task_body)
        self.refresh_recent_tasks()
        return card

    def refresh_recent_tasks(self):
        if not hasattr(self, "recent_task_body"):
            return
        while self.recent_task_body.count():
            item = self.recent_task_body.takeAt(0)
            widget = item.widget()
            if widget:
                widget.deleteLater()
        tasks = self.database.list_tasks(limit=4)
        if not tasks:
            empty = QLabel("暂无任务记录\n完成一次 GIS 处理后会显示在这里")
            empty.setObjectName("muted")
            empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
            empty.setMinimumHeight(58)
            self.recent_task_body.addWidget(empty)
            return
        for task in tasks:
            label = QLabel(f"●  {task['name']}    {task['state']}")
            label.setToolTip(task.get("input_summary", ""))
            self.recent_task_body.addWidget(label)

    def toggle_toolbox(self):
        visible = not self.toolbox_body.isVisible()
        self.toolbox_body.setVisible(visible)
        self.toolbox_toggle.setText("收起⌃" if visible else "展开⌄")

    def filter_tools(self, query):
        query = query.strip().casefold()
        for button, label in self.tool_buttons:
            button.setVisible(not query or query in label.casefold())

    def open_tool(self, tool_name):
        if not tool_name:
            return
        tools_page = self.pages["tools"]
        index = tools_page.tool.findData(tool_name)
        if index >= 0:
            tools_page.tool.setCurrentIndex(index)
        self.navigate("tools")

    def choose_context(self):
        path, _ = QFileDialog.getOpenFileName(self, "选择 GIS 数据", "", "矢量数据 (*.shp *.gpkg *.geojson *.json *.fgb);;所有文件 (*.*)")
        if path:
            self.context_path.setText(path)
            self.context_name.setText(Path(path).name)
            self.context_meta.setText("数据已选中\n信息读取后显示坐标系和图层数")

    def refresh_context(self):
        if self.context_name.text() == "尚未加载工程或图层":
            self.context_path.setText("当前没有已加载的 GIS 数据。")

    def navigate(self, name):
        if name not in self.nav_buttons:
            return
        if name in ("home", "chat"):
            self.stack.setCurrentWidget(self.home_page)
            self.home_page.set_mode(name)
        elif name in self.pages:
            self.stack.setCurrentWidget(self.pages[name])
        else:
            self.stack.setCurrentWidget(self.pages[name])
        for key, button in self.nav_buttons.items():
            button.setChecked(key == name)
        if name == "settings":
            self.pages["settings"].refresh()
        if name == "agents":
            self.pages["agents"].refresh()
        if name == "workflow":
            self.pages["workflow"].refresh()
        if name == "knowledge":
            self.pages["knowledge"].refresh()
        if name == "history":
            self.pages["history"].refresh()
        if name in ("home", "chat", "settings"):
            self.refresh_models()
        self.refresh_recent_tasks()
