from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap, QPainter, QIcon, QColor, QFont
from PySide6.QtCore import QSize
from PySide6.QtWidgets import QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QFrame


class HomePage(QWidget):
    def __init__(self, chat_page, on_navigate):
        super().__init__()
        self.on_navigate = on_navigate
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(7)

        self.hero = QLabel()
        self.hero.setObjectName("heroBanner")
        self.hero.setMinimumHeight(136)
        self.hero.setMaximumHeight(176)
        self.hero.setScaledContents(True)
        banner = Path(__file__).resolve().parents[3] / "resources" / "hero_banner.png"
        if banner.exists():
            self.hero.setPixmap(QPixmap(str(banner)))
        else:
            self.hero.setText("你好，我是小鱼智能！\n让 GIS 更智能，让空间分析更简单")
        layout.addWidget(self.hero)

        self.quick = QFrame(objectName="workspaceCard")
        quick_layout = QVBoxLayout(self.quick)
        quick_layout.setContentsMargins(12, 8, 12, 10)
        title_row = QHBoxLayout()
        title_row.addWidget(QLabel("◆  快捷操作", objectName="section"))
        title_row.addStretch(1)
        more = QPushButton("更多  ›")
        more.setObjectName("linkButton")
        more.clicked.connect(lambda: self.on_navigate("tools"))
        title_row.addWidget(more)
        quick_layout.addLayout(title_row)
        row = QHBoxLayout()
        row.setSpacing(8)
        actions = [
            ("◉", "空间分析", "数据空间分析", "tools", "#2685f4"),
            ("▥", "地图制图", "快速生成地图", "tools", "#f39a21"),
            ("▤", "数据处理", "批量处理数据", "tools", "#18ad76"),
            ("⌖", "坐标转换", "坐标系转换", "tools", "#2685f4"),
            ("▣", "Python 脚本", "生成或运行脚本", "scripts", "#2685f4"),
            ("▦", "工作流", "自动化流程", "workflow", "#18ad91"),
        ]
        for symbol, name, detail, page, color in actions:
            pixmap = QPixmap(36, 36)
            pixmap.fill(Qt.GlobalColor.transparent)
            painter = QPainter(pixmap)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(color))
            painter.drawRoundedRect(0, 0, 36, 36, 9, 9)
            painter.setPen(QColor("white"))
            painter.setFont(QFont("Segoe UI Symbol", 17, QFont.Weight.Bold))
            painter.drawText(pixmap.rect(), Qt.AlignmentFlag.AlignCenter, symbol)
            painter.end()
            card = QPushButton()
            card.setObjectName("quickCard")
            card.setMinimumHeight(64)
            card.setIcon(QIcon(pixmap))
            card.setIconSize(QSize(36, 36))
            card.setText(f"{name}\n{detail}")
            card.setStyleSheet("QPushButton#quickCard { text-align:left; color:#233957; }")
            card.clicked.connect(lambda checked=False, target=page: self.on_navigate(target))
            row.addWidget(card, 1)
        quick_layout.addLayout(row)
        layout.addWidget(self.quick)

        self.chat_frame = QFrame(objectName="workspaceCard")
        chat_layout = QVBoxLayout(self.chat_frame)
        chat_layout.setContentsMargins(8, 8, 8, 4)
        chat_layout.addWidget(chat_page, 1)
        layout.addWidget(self.chat_frame, 1)

    def set_mode(self, mode):
        is_chat = mode == "chat"
        self.hero.setVisible(not is_chat)
        self.quick.setVisible(not is_chat)
