from PySide6.QtWidgets import QMessageBox


def confirm_tool(parent, title, params, output_path=""):
    summary = "\n".join(f"{key}：{value}" for key, value in params.items())
    warning = "\n\n执行前请确认参数正确。" 
    if output_path:
        warning += f"\n输出文件：{output_path}"
    if output_path:
        import os
        if os.path.exists(output_path):
            warning += "\n该文件已存在，确认后将覆盖。"
    answer = QMessageBox.question(parent, f"确认执行：{title}", summary + warning,
                                  QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
                                  QMessageBox.StandardButton.Cancel)
    return answer == QMessageBox.StandardButton.Yes
