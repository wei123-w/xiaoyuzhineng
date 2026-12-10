from pathlib import Path

_CHEVRON_PATH = (Path(__file__).resolve().parents[2] / "resources" / "chevron_down.svg").as_posix()

APP_STYLE = """
* { font-family: 'Microsoft YaHei UI'; font-size: 9.5pt; color: #1d3152; }
QMainWindow, QWidget#root { background: #eef4fc; }
QWidget#chatPage[externalMode="true"] { background: #eef4fc; }
QFrame#topbar, QFrame#sidebar, QFrame#rightColumn, QFrame#workspaceCard,
QFrame#sideCard { background: #ffffff; border: 1px solid #dfe9f7; border-radius: 13px; }
QFrame#topbar { border-radius: 22px; }
QFrame#workspaceCard { background: #ffffff; }
QFrame#sideCard { background: #ffffff; }
QFrame#composer { background: #ffffff; border: 1px solid #d4e1f2; border-radius: 16px; }
QTextEdit#composerInput { background: transparent; border: 0; border-radius: 0; padding: 7px 8px; color: #243b59; font-size: 10pt; }
QFrame#composer QPushButton { min-height: 36px; background: #f8faff; border: 1px solid #e2eaf5; border-radius: 10px; padding: 5px 9px; }
QFrame#composer QPushButton:hover { background: #edf5ff; border-color: #b3d3f8; }
QPushButton#composerMore { background: #f2f6fc; border: 0; border-radius: 19px; color: #375779; font-size: 20px; font-weight: 400; }
QPushButton#composerMore:hover { background: #e6f0ff; color: #0878ed; }
QFrame#composer QPushButton#sendButton { background: #1678e8; border: 0; border-radius: 20px; color: white; font-family: 'Segoe UI Symbol'; font-size: 13px; font-weight: 700; padding: 0; }
QFrame#composer QPushButton#sendButton:hover { background: #096cdb; }
QFrame#composer QPushButton#sendButton:disabled { background: #d9e6f6; color: white; }
QFrame#composer QPushButton#stopGeneration { min-width: 38px; max-width: 38px; min-height: 38px; max-height: 38px; padding: 0; border-radius: 19px; color: #6d7f95; background: #f1f5fa; border: 0; }
QFrame#composer QPushButton#stopGeneration:enabled { color: #ffffff; background: #e85d68; border-color: #e85d68; }
QLabel#composerContext { color: #74849b; padding-left: 3px; font-size: 9pt; }
QLabel#composerHint { padding-left: 5px; }
QComboBox#sessionPicker { min-height: 30px; background: #f8faff; border: 1px solid #e2eaf5; border-radius: 9px; padding: 3px 8px; }
QPushButton#subtleButton { background: #f2f7ff; border: 1px solid #dce8f8; border-radius: 9px; color: #176fc8; }
QPushButton#sessionActions { background: #f6f9fe; border: 1px solid #e1eaf6; border-radius: 10px; color: #54708f; font-size: 16pt; padding: 0; }
QPushButton#sessionActions:hover { background: #eaf3ff; color: #1378ec; }
QFrame#externalAssistantPanel { background: #f5f8fd; border: 1px solid #dce7f5; border-radius: 14px; }
QFrame#externalAssistantCard { background: #ffffff; border: 1px solid #e0e9f5; border-radius: 12px; }
QFrame#externalAssistantCard:hover { border-color: #aacdf3; }
QPushButton#assistantConnectButton { color: #176fc8; background: #f2f7ff; border: 1px solid #c9ddf8; border-radius: 9px; padding: 7px 12px; min-height: 36px; font-weight: 600; }
QPushButton#assistantConnectButton:hover { color: #0d62bd; background: #e6f1ff; border-color: #8dbdf2; }
QLabel#assistantClientStatus { color: #16834a; font-weight: 600; }
QFrame#externalAssistantCard QPlainTextEdit { background: #f9fbff; border: 1px solid #e1eaf6; border-radius: 9px; padding: 7px; }
QFrame#externalChatWorkspace { background: transparent; border: 0; }
QLabel#externalIntro { color: #173d70; font-size: 11pt; font-weight: 600; padding: 2px 4px; }
QPushButton#externalExpand { min-width: 34px; min-height: 34px; color: #41658e; background: #ffffff; border: 1px solid #dce8f8; border-radius: 10px; font-size: 13pt; padding: 0; }
QPushButton#externalExpand:hover { background: #eaf3ff; border-color: #9dcaff; }
QFrame#externalChatCard { background: #ffffff; border: 1px solid #dce8f8; border-radius: 13px; min-height: 150px; max-height: 180px; }
QFrame#externalChatCard:hover { background: #fbfdff; border-color: #9dcaff; }
QLabel#externalCardIcon { min-width: 36px; max-width: 36px; min-height: 36px; max-height: 36px; color: #1678e8; background: #eaf3ff; border: 1px solid #d4e7ff; border-radius: 10px; font-size: 16pt; font-weight: 600; }
QLabel#externalCardTitle { color: #173d70; font-size: 11pt; font-weight: 700; }
QLabel#externalCardDescription { color: #657d9d; font-size: 9pt; }
QLabel#externalProviderBadge { color: #41658e; background: #f3f7fd; border: 1px solid #e3ebf6; border-radius: 9px; padding: 3px 7px; font-size: 8pt; }
QPushButton#externalCardAction { color: #176fc8; background: #f2f7ff; border: 1px solid #dce8f8; border-radius: 9px; padding: 6px 12px; min-height: 30px; }
QPushButton#externalCardAction:hover { background: #e6f1ff; border-color: #a9cdf4; }
QPushButton#externalBackButton { color: #176fc8; background: #f2f7ff; border: 1px solid #dce8f8; border-radius: 9px; padding: 7px 12px; }
QFrame#composer[externalMode="true"] { background: #ffffff; border-color: #d4e1f2; }
QFrame#composer[externalMode="true"] QTextEdit#composerInput { color: #243b59; }
QFrame#composer[externalMode="true"] QLabel#composerContext { color: #74849b; }
QFrame#composer[externalMode="true"] QComboBox#composerModel { color: #1d3152; background: #ffffff; border-color: #dce6f3; }
QFrame#composer[externalMode="true"] QPushButton#composerMore { background: #f2f6fc; color: #375779; }
QFrame#composer[externalMode="true"] QPushButton#sendButton { background: #1678e8; }
QFrame#composer[externalMode="true"] QPushButton#sendButton:hover { background: #096cdb; }
QLabel#title { font-size: 17pt; font-weight: 700; color: #123d7a; }
QLabel#section { font-size: 10.5pt; font-weight: 700; color: #123d7a; }
QLabel#muted { color: #7c8ba2; }
QLabel#contextTitle { font-size: 10pt; font-weight: 700; color: #1c3153; }
QLabel#contextMeta { line-height: 1.4; }
QPushButton { background: #f4f8ff; border: 1px solid #dce8f8; border-radius: 9px; padding: 7px 10px; }
QPushButton:hover { background: #e9f3ff; border-color: #9dcaff; }
QPushButton:pressed { background: #dcecff; }
QPushButton:disabled { color: #a8b4c3; background: #f5f7fa; border-color: #edf0f4; }
QPushButton#primary { background: #1681f7; color: white; border: 0; font-weight: 700; }
QPushButton#primary:hover { background: #0b70df; }
QPushButton#nav { text-align: left; padding: 8px 12px; border: 0; background: transparent; font-size: 10pt; }
QPushButton#nav:checked { background: #2189f4; color: white; font-weight: 700; }
QPushButton#nav:hover:!checked { background: #eaf3ff; }
QPushButton#linkButton { background: transparent; border: 0; color: #61738f; padding: 4px 6px; }
QPushButton#linkButton:hover { color: #1676e8; background: #eff6ff; }
QPushButton#topIconButton { min-width: 36px; min-height: 36px; border: 0; background: transparent; color: #143c74; font-size: 15pt; }
QLabel#notificationBadge { background: #e64f5b; color: white; border: 2px solid white; border-radius: 9px; font-size: 8pt; font-weight: 700; padding: 0 2px; }
QDialog#notificationDialog { background: #ffffff; border: 1px solid #d8e5f5; border-radius: 14px; }
QLabel#notificationHeading { color: #123d7a; font-size: 12pt; font-weight: 700; }
QListWidget#notificationList { background: #f7faff; border: 1px solid #e4edf8; border-radius: 10px; padding: 5px; }
QListWidget#notificationList::item { background: #ffffff; border: 1px solid #e5edf8; border-radius: 8px; padding: 8px; color: #243b59; }
QListWidget#notificationList::item:hover { background: #edf5ff; border-color: #c5dcfa; }
QListWidget#notificationList::item:selected { background: #e8f3ff; color: #123d7a; }
QFrame#modelPicker { background: transparent; border: 0; }
QLabel#modelStatus { min-width: 10px; font-size: 12px; }
QComboBox#topModelSelector { min-height: 28px; background: #ffffff; border: 1px solid #d8e5f6; border-radius: 18px; padding: 4px 12px; }
QComboBox#composerModel { min-height: 30px; padding: 4px 9px; border-radius: 15px; }
QComboBox#topModelSelector::drop-down, QComboBox#composerModel::drop-down { border: 0; width: 24px; subcontrol-origin: padding; subcontrol-position: right center; }
QPushButton#windowControl, QPushButton#windowClose { min-width: 34px; min-height: 34px; border: 0; background: transparent; font-size: 13pt; }
QPushButton#windowControl:hover { background: #e9f2ff; }
QPushButton#windowClose:hover { background: #e74c59; color: white; }
QPushButton#quickCard { text-align: left; font-size: 9pt; font-weight: 600; background: #f1f6ff; border: 1px solid #e1ebf9; border-radius: 12px; padding: 8px 10px; }
QPushButton#quickCard:hover { background: #e8f2ff; border-color: #9bc8ff; }
QPushButton#toolTile { background: #eff5ff; border: 1px solid #d9e8fb; border-radius: 10px; color: #1378ec; font-size: 9pt; font-weight: 600; padding: 6px; }
QPushButton#toolTile:hover { background: #e2efff; border-color: #8dbfff; }
QPushButton#categoryTab { background: transparent; border: 0; border-radius: 0; padding: 5px 3px; color: #6e7e95; }
QPushButton#categoryTab:enabled:hover { color: #0878ed; border-bottom: 2px solid #1685f5; }
QPushButton#suggestionChip { min-height: 32px; border-radius: 16px; padding: 5px 12px; color: #176fc8; background: #f1f7ff; border: 1px solid #e4edf9; }
QPushButton#suggestionChip:hover { background: #e8f2ff; border-color: #c5dcfa; }
QLineEdit, QTextEdit, QPlainTextEdit, QComboBox, QSpinBox {
    background: #fff; border: 1px solid #dce6f3; border-radius: 9px; padding: 7px 9px;
    selection-background-color: #2784ed;
}
QLineEdit#globalSearch { background: #f8fbff; border-radius: 19px; padding-left: 16px; min-height: 28px; }
QTextEdit { border: 0; background: transparent; }
QTextEdit#conversationTranscript { background: #ffffff; padding: 8px 12px; border: 1px solid #e7edf5; border-radius: 14px; line-height: 1.5; }
QComboBox { min-height: 26px; }
QListWidget { background: transparent; border: 0; }
QListWidget::item { padding: 9px 6px; border-radius: 7px; }
QListWidget::item:selected { background: #eaf4ff; color: #126fe0; }
QSplitter#mainSplitter::handle { background: #e8eef7; width: 5px; }
QSplitter#agentSplitter::handle { background: #e8eef7; width: 6px; margin: 8px 2px; border-radius: 3px; }
QFrame#agentLibrary, QFrame#agentEditor { background: #ffffff; border: 1px solid #dfe9f7; border-radius: 14px; }
QFrame#toolLibrary, QFrame#toolDetails { background: #ffffff; border: 1px solid #dfe9f7; border-radius: 14px; }
QFrame#toolLibrary QListWidget { background: #f8fbff; border: 1px solid #e5edf8; border-radius: 10px; padding: 5px; }
QFrame#toolLibrary QListWidget::item { padding: 11px 8px; margin: 2px 0; border-radius: 8px; }
QFrame#toolLibrary QListWidget::item:selected { background: #e8f3ff; color: #126fe0; }
QListWidget#settingsCategories { min-width: 150px; max-width: 210px; background: #ffffff; border: 1px solid #dfe9f7; border-radius: 12px; padding: 6px; }
QListWidget#settingsCategories::item { padding: 12px 10px; margin: 3px 0; border-radius: 8px; }
QListWidget#settingsCategories::item:selected { background: #e8f3ff; color: #126fe0; font-weight: 700; }
QListWidget#agentList { background: #f8fbff; border: 1px solid #e5edf8; border-radius: 10px; padding: 5px; }
QListWidget#agentList::item { padding: 12px 10px; margin: 2px 0; border-radius: 9px; }
QListWidget#agentList::item:selected { background: #e8f3ff; color: #126fe0; }
QTextEdit#agentPrompt { background: #fbfdff; border: 1px solid #dce6f3; border-radius: 10px; padding: 10px 12px; }
QScrollArea { border: 0; background: transparent; }
"""

APP_STYLE += f'\nQComboBox#topModelSelector::down-arrow, QComboBox#composerModel::down-arrow {{ image: url("{_CHEVRON_PATH}"); width: 12px; height: 12px; }}\n'
