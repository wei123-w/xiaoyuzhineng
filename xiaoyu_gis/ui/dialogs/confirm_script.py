from PySide6.QtWidgets import QDialog, QVBoxLayout, QLabel, QPlainTextEdit, QHBoxLayout, QPushButton


def confirm_script(parent, executable, code):
    dialog = QDialog(parent)
    dialog.setWindowTitle("确认运行 ArcPy 脚本")
    dialog.resize(820, 620)
    layout = QVBoxLayout(dialog)
    layout.addWidget(QLabel(f"执行解释器：{executable}"))
    layout.addWidget(QLabel("脚本拥有此 Python 环境权限范围内的能力。请检查完整代码后确认运行。"))
    view = QPlainTextEdit()
    view.setReadOnly(True)
    view.setPlainText(code)
    layout.addWidget(view, 1)
    buttons = QHBoxLayout()
    buttons.addStretch(1)
    cancel = QPushButton("取消")
    run = QPushButton("确认运行")
    run.setObjectName("primary")
    cancel.clicked.connect(dialog.reject)
    run.clicked.connect(dialog.accept)
    buttons.addWidget(cancel)
    buttons.addWidget(run)
    layout.addLayout(buttons)
    return dialog.exec() == QDialog.DialogCode.Accepted
