from __future__ import annotations

import shutil
import subprocess
import zipfile
import os
import json
from pathlib import Path

from PySide6.QtCore import QTimer, QThread, Signal, Qt
from PySide6.QtWidgets import QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QFrame, QGridLayout, QMessageBox, QFileDialog, QCheckBox, QPlainTextEdit, QScrollArea
from PySide6.QtGui import QGuiApplication

from xiaoyu_gis.services.arcpy_runtime import RuntimeInfo
from xiaoyu_gis.services.plugin_bridge import PluginBridge


ROOT = Path(__file__).resolve().parents[3]
ADDIN_PROJECT = ROOT / "arcgis_pro_addin" / "XiaoYuGIS.AddIn.csproj"
ADDIN_PACKAGE = ROOT / "dist" / "XiaoYuGIS.esriAddInX"


def _decode_process_output(output):
    if output is None:
        return ""
    if isinstance(output, str):
        return output
    for encoding in ("utf-8-sig", "gb18030"):
        try:
            return output.decode(encoding)
        except UnicodeDecodeError:
            continue
    return output.decode("utf-8", errors="replace")


class AddinBuildWorker(QThread):
    completed = Signal(bool, str)

    def __init__(self, project, pro_dir, output_dir, parent=None):
        super().__init__(parent)
        self.project, self.pro_dir, self.output_dir = project, pro_dir, output_dir

    def run(self):
        try:
            result = subprocess.run(["dotnet", "publish", str(self.project), "-c", "Release", "-o", str(self.output_dir),
                                     f"-p:ArcGisProDir={self.pro_dir}", "-p:NuGetAudit=false"],
                                    cwd=str(ROOT), capture_output=True, timeout=240)
            output = _decode_process_output(result.stderr) or _decode_process_output(result.stdout)
            self.completed.emit(result.returncode == 0, output[-5000:] or "构建进程未返回输出。")
        except subprocess.TimeoutExpired as exc:
            output = _decode_process_output(exc.stderr) or _decode_process_output(exc.stdout)
            detail = output[-5000:] if output else str(exc)
            self.completed.emit(False, f"构建超时：{detail}")
        except OSError as exc:
            self.completed.emit(False, f"{type(exc).__name__}: {exc}")


class GisPluginPage(QWidget):
    request_environment_detection = Signal()

    def __init__(self, runtime, database, bridge=None):
        super().__init__()
        self.runtime = runtime
        self.database = database
        self._diagnostic_id = ""
        self._launch_when_installed = False
        self.bridge = bridge or PluginBridge(database)
        saved_python = database.get_setting("arcpy_python_path", "")
        saved_install = database.get_setting("arcgis_pro_install_path", "")
        self.info = RuntimeInfo(bool(saved_python), saved_python, "启动时将在后台自动确认已保存的 GIS 环境。", bool(saved_install), saved_install)
        self.setObjectName("pluginPage")
        page_layout = QVBoxLayout(self)
        page_layout.setContentsMargins(0, 0, 0, 0)
        self.page_scroll = QScrollArea()
        self.page_scroll.setObjectName("pluginPageScroll")
        self.page_scroll.setWidgetResizable(True)
        self.page_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.page_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        content = QWidget()
        layout = QVBoxLayout(content)
        layout.setContentsMargins(26, 22, 26, 22)
        layout.setSpacing(14)
        layout.addWidget(QLabel("GIS 插件中心", objectName="title"))
        layout.addWidget(QLabel("管理桌面端与 ArcGIS Pro 的安全连接、加载项安装和工程上下文同步。", objectName="muted"))

        external = QFrame(objectName="externalAssistantPanel")
        external_layout = QVBoxLayout(external)
        external_layout.setContentsMargins(18, 16, 18, 16)
        external_layout.setSpacing(10)
        external_layout.addWidget(QLabel("外部助手接入", objectName="section"))
        external_layout.addWidget(QLabel("保持小鱼智能内部助手不变；也可以连接外部 MCP 助手，或复制任务说明。", objectName="muted"))
        cards = QHBoxLayout()
        cards.setSpacing(12)
        self.mcp_card = QFrame(objectName="externalAssistantCard")
        mcp_layout = QVBoxLayout(self.mcp_card)
        mcp_layout.setContentsMargins(15, 14, 15, 14)
        mcp_layout.addWidget(QLabel("直接连接 · MCP", objectName="section"))
        self.mcp_connection_label = QLabel("MCP 服务状态读取中…", objectName="muted")
        self.mcp_connection_label.setWordWrap(True)
        mcp_layout.addWidget(self.mcp_connection_label, 1)
        mcp_actions = QHBoxLayout()
        self.copy_mcp_button = QPushButton("复制连接配置")
        self.copy_mcp_button.setObjectName("primary")
        self.copy_mcp_button.clicked.connect(self.copy_mcp_configuration)
        self.mcp_reconnect_button = QPushButton("重新连接")
        self.mcp_reconnect_button.clicked.connect(self.reconnect_mcp)
        self.mcp_disconnect_button = QPushButton("断开")
        self.mcp_disconnect_button.clicked.connect(self.disconnect_mcp)
        mcp_actions.addWidget(self.copy_mcp_button)
        mcp_actions.addWidget(self.mcp_reconnect_button)
        mcp_actions.addWidget(self.mcp_disconnect_button)
        mcp_layout.addLayout(mcp_actions)
        cards.addWidget(self.mcp_card, 1)

        self.handoff_card = QFrame(objectName="externalAssistantCard")
        handoff_layout = QVBoxLayout(self.handoff_card)
        handoff_layout.setContentsMargins(15, 14, 15, 14)
        handoff_layout.addWidget(QLabel("交给第三方助手", objectName="section"))
        handoff_layout.addWidget(QLabel("生成可复制的任务说明。你可以粘贴到 Codex、WorkBuddy 等助手，再把计划带回确认执行。", objectName="muted"))
        self.include_layers = QCheckBox("附带当前工程与图层摘要")
        self.include_layers.setChecked(True)
        handoff_layout.addWidget(self.include_layers)
        self.handoff_prompt = QPlainTextEdit()
        self.handoff_prompt.setPlaceholderText("描述希望外部助手协助的 GIS 任务…")
        self.handoff_prompt.setMaximumHeight(68)
        handoff_layout.addWidget(self.handoff_prompt)
        self.copy_handoff_button = QPushButton("生成并复制任务指令")
        self.copy_handoff_button.setObjectName("primary")
        self.copy_handoff_button.clicked.connect(self.copy_handoff_prompt)
        handoff_layout.addWidget(self.copy_handoff_button, 0, Qt.AlignmentFlag.AlignRight)
        cards.addWidget(self.handoff_card, 1)
        external_layout.addLayout(cards)
        layout.addWidget(external)

        hero = QFrame(objectName="sideCard")
        hero_layout = QHBoxLayout(hero)
        hero_layout.setContentsMargins(20, 18, 20, 18)
        intro = QVBoxLayout()
        intro.addWidget(QLabel("连接 ArcGIS Pro，让 GIS 助手进入你的工程", objectName="section"))
        intro.addWidget(QLabel("启动本机安全桥接服务后，Pro 加载项会自动连接并同步工程与图层摘要。", objectName="muted"))
        hero_layout.addLayout(intro, 1)
        self.start_button = QPushButton("一键启动并连接")
        self.start_button.setObjectName("primary")
        self.start_button.setMinimumHeight(44)
        self.start_button.clicked.connect(self.start_and_launch)
        hero_layout.addWidget(self.start_button)
        layout.addWidget(hero)

        cards = QGridLayout()
        cards.setSpacing(12)
        self.pro_status = self._card("ArcGIS Pro", "正在自动检测…")
        self.arcpy_status = self._card("ArcPy 环境", "正在自动检测…")
        self.addin_status = self._card("小鱼 Pro 加载项", "未安装")
        self.connection_status = self._card("桌面连接", "未启动")
        cards.addWidget(self.pro_status, 0, 0)
        cards.addWidget(self.arcpy_status, 0, 1)
        cards.addWidget(self.addin_status, 1, 0)
        cards.addWidget(self.connection_status, 1, 1)
        layout.addLayout(cards)

        context = QFrame(objectName="sideCard")
        context_layout = QVBoxLayout(context)
        context_layout.setContentsMargins(18, 15, 18, 15)
        context_layout.addWidget(QLabel("ArcGIS Pro 当前工程", objectName="section"))
        self.project_label = QLabel("等待 Pro 加载项连接")
        self.project_label.setObjectName("contextTitle")
        context_layout.addWidget(self.project_label)
        self.layers_label = QLabel("图层摘要将在连接后同步到这里。")
        self.layers_label.setObjectName("muted")
        self.layers_label.setWordWrap(True)
        context_layout.addWidget(self.layers_label)
        layout.addWidget(context)

        actions = QHBoxLayout()
        for title, callback in (("检测环境", self.detect_environment), ("手动选择 Pro 程序", self.choose_pro_executable),
                                ("安装 / 更新加载项", self.install_addin),
                                ("打开 ArcGIS Pro", self.launch_pro), ("停止桌面桥接", self.stop_bridge),
                                ("查看连接说明", self.show_help)):
            button = QPushButton(title)
            button.clicked.connect(callback)
            actions.addWidget(button)
        layout.addLayout(actions)
        diagnostics = QPushButton("向 Pro 加载项发送连接诊断")
        diagnostics.clicked.connect(self.send_diagnostic)
        layout.addWidget(diagnostics)
        self.status = QLabel("桌面服务只绑定 127.0.0.1；访问需要随机令牌，桥接配置保存在用户应用数据目录。", objectName="muted")
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        layout.addStretch(1)
        self.page_scroll.setWidget(content)
        page_layout.addWidget(self.page_scroll)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.refresh_connection)
        self.timer.timeout.connect(self._refresh_mcp_status)
        self.timer.start(1500)
        self._refresh_mcp_status()

    def _card(self, title, value):
        card = QFrame(objectName="sideCard")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(16, 13, 16, 13)
        layout.addWidget(QLabel(title, objectName="muted"))
        label = QLabel(value, objectName="contextTitle")
        label.setWordWrap(True)
        layout.addWidget(label)
        card.value_label = label
        return card

    def apply_runtime_info(self, info):
        self.info = info
        if info.install_path:
            self.runtime.configured_install_path = info.install_path
            self.database.set_setting("arcgis_pro_install_path", info.install_path)
        if info.available and info.executable:
            self.database.set_setting("arcpy_python_path", info.executable)
        manual_exe = Path(self.database.get_setting("arcgis_pro_exe", ""))
        if self.info.installed:
            self.pro_status.value_label.setText(f"已安装 · {self.info.install_path}")
        elif manual_exe.is_file():
            self.pro_status.value_label.setText(f"已手动配置 · {manual_exe.parent.parent}")
        else:
            self.pro_status.value_label.setText("未检测到 ArcGIS Pro")
        self.arcpy_status.value_label.setText(f"可用 · {self.info.executable}" if self.info.available else "未找到可用 ArcPy 环境")
        self.addin_status.value_label.setText("已安装" if self._installed_addin_dir() else "尚未安装")
        self.refresh_connection()

    def _refresh_mcp_status(self):
        status = self.bridge.mcp_status()
        if status.get("running"):
            self.mcp_connection_label.setText(f"● 已启动 · {status.get('endpoint', '')}\n仅本机可访问。复制配置后，在外部助手中添加 MCP 服务。")
            self.copy_mcp_button.setEnabled(True)
        else:
            self.mcp_connection_label.setText("○ 尚未启动。启动桌面桥接后可连接外部助手。")
            self.copy_mcp_button.setEnabled(False)

    def copy_mcp_configuration(self):
        status = self.bridge.mcp_status()
        service = getattr(self.bridge, "_mcp_service", None)
        token = getattr(service, "token", "") if service else ""
        if not status.get("running") or not token:
            QMessageBox.information(self, "MCP 尚未启动", "请先启动桌面桥接服务，再复制连接配置。")
            self._refresh_mcp_status()
            return
        import json
        configuration = {"mcpServers": {"xiaoyu-gis": {"type": "streamable-http", "url": status["endpoint"], "headers": {"Authorization": "Bearer " + token}}}}
        QGuiApplication.clipboard().setText(json.dumps(configuration, ensure_ascii=False, indent=2))
        QMessageBox.information(self, "已复制连接配置", "MCP 配置已复制到剪贴板。令牌仅出现在你主动复制的配置中，请勿公开分享。")

    def reconnect_mcp(self):
        self.bridge.start()
        result = self.bridge.start_mcp()
        self._refresh_mcp_status()
        if not result.get("running"):
            QMessageBox.warning(self, "MCP 启动失败", str(result.get("error") or "请检查本机服务状态。"))

    def disconnect_mcp(self):
        self.bridge.stop_mcp()
        self._refresh_mcp_status()

    def copy_handoff_prompt(self):
        request = self.handoff_prompt.toPlainText().strip()
        if not request:
            QMessageBox.information(self, "填写任务", "先描述希望外部助手协助的 GIS 任务。")
            return
        parts = ["你是 GIS 助手。请先分析任务并给出可核对的操作计划，不要声称已修改或执行 ArcGIS Pro。所有会改变工程、图层或数据的步骤必须回到小鱼智能插件内由用户确认。"]
        if self.include_layers.isChecked():
            state = self.bridge.status()
            parts.append("当前工程上下文摘要：\n" + json.dumps({"connected": state.get("connected"), "project": state.get("project"), "version": state.get("version"), "layers": state.get("layers", [])[:100]}, ensure_ascii=False, indent=2)[:24000])
        parts.append("用户任务：\n" + request[:6000])
        QGuiApplication.clipboard().setText("\n\n".join(parts)[:64000])
        QMessageBox.information(self, "任务指令已复制", "已复制任务说明。你可以粘贴到外部助手，再把操作计划带回小鱼智能确认执行。")

    def _installed_addin_dir(self):
        root = Path.home() / "Documents" / "ArcGIS" / "AddIns" / "ArcGISPro"
        if not root.exists():
            return None
        return next((p for p in root.glob("*") if (p / "XiaoYuGIS.esriAddInX").is_file()), None)

    def detect_environment(self):
        self.status.setText("正在检测 ArcGIS Pro、ArcPy 与加载项……")
        self.pro_status.value_label.setText("正在检测…")
        self.arcpy_status.value_label.setText("正在检测…")
        self.request_environment_detection.emit()

    def _pro_install_path(self):
        if self.info.install_path:
            return Path(self.info.install_path)
        saved_install_value = self.database.get_setting("arcgis_pro_install_path", "")
        if saved_install_value:
            saved_install = Path(saved_install_value)
            if saved_install.is_dir():
                self.runtime.configured_install_path = str(saved_install)
                return saved_install
        manual_exe = Path(self.database.get_setting("arcgis_pro_exe", ""))
        if manual_exe.is_file():
            return manual_exe.parent.parent
        return None

    def choose_pro_executable(self):
        current = self.database.get_setting("arcgis_pro_exe", "")
        path, _ = QFileDialog.getOpenFileName(self, "选择 ArcGIS Pro 主程序", current or "E:/", "ArcGIS Pro (ArcGISPro.exe);;可执行文件 (*.exe)")
        if path:
            executable = Path(path)
            if executable.name.casefold() != "arcgispro.exe":
                QMessageBox.warning(self, "程序路径无效", "请选择 ArcGISPro.exe。")
                return
            self.database.set_setting("arcgis_pro_exe", str(executable))
            self.database.set_setting("arcgis_pro_install_path", str(executable.parent.parent))
            self.runtime.configured_install_path = str(executable.parent.parent)
            self.info = RuntimeInfo(self.info.available, self.info.executable, "已保存手动指定的 ArcGIS Pro 主程序路径。", True, str(executable.parent.parent))
            self.apply_runtime_info(self.info)
            self.status.setText(self.info.message)

    @staticmethod
    def _pro_process_running():
        try:
            creation_flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            result = subprocess.run(
                ["tasklist", "/FI", "IMAGENAME eq ArcGISPro.exe", "/FO", "CSV", "/NH"],
                capture_output=True, text=True, timeout=5, creationflags=creation_flags,
            )
            return any(line.strip().startswith('"ArcGISPro.exe"') for line in result.stdout.splitlines())
        except (OSError, subprocess.SubprocessError):
            return False

    def start_and_launch(self):
        if not self._pro_install_path():
            self.detect_environment()
            QMessageBox.information(self, "正在检测 GIS 环境", "正在后台自动确认 ArcGIS Pro 安装位置，请稍后再次点击启动。")
            return
        try:
            port = self.bridge.start()
        except OSError as exc:
            QMessageBox.warning(self, "桥接服务启动失败", f"本机 GIS 桥接服务无法启动：{exc}")
            return
        mcp_status = self.bridge.start_mcp()
        self.refresh_connection()
        mcp_note = f"MCP 已启动（127.0.0.1:{mcp_status['port']}）" if mcp_status.get("running") else f"MCP 不可用：{mcp_status.get('error', '未知错误')}；原桥接仍正常运行"
        addin = self._installed_addin_dir()
        if not addin:
            answer = QMessageBox.question(self, "尚未安装加载项", "桌面桥接服务已启动，但尚未安装小鱼 ArcGIS Pro 加载项。现在安装并继续启动吗？")
            if answer != QMessageBox.StandardButton.Yes:
                return
            self._launch_when_installed = True
            self.install_addin()
            return
        if self._pro_process_running():
            self.status.setText(f"桌面桥接已启动（本机端口 {port}）；{mcp_note}。检测到 ArcGIS Pro 已运行，请在现有窗口打开‘智能助手’功能区的‘小鱼助手’按钮。")
            return
        try:
            self.launch_pro()
            self.status.setText(f"桥接服务已启动（本机端口 {port}）；{mcp_note}。请在 ArcGIS Pro 中打开或新建工程，加载项会自动连接。")
        except OSError as exc:
            QMessageBox.warning(self, "ArcGIS Pro 启动失败", f"桌面桥接已启动，但 ArcGIS Pro 无法自动启动：{exc}\n请手动打开 ArcGIS Pro，再点击‘小鱼助手’。")

    def launch_pro(self):
        if self._pro_process_running():
            self.status.setText("ArcGIS Pro 已经运行。请在现有窗口打开‘智能助手’功能区的‘小鱼助手’；若刚安装或更新加载项，请先完全退出并重新打开 Pro。")
            return
        install = self._pro_install_path()
        manual_exe = Path(self.database.get_setting("arcgis_pro_exe", ""))
        executable = manual_exe if manual_exe.is_file() and not self.info.install_path else (install / "bin" / "ArcGISPro.exe" if install else None)
        if not executable or not executable.is_file():
            QMessageBox.information(self, "未检测到 ArcGIS Pro", "请先点击‘检测环境’，或在系统安装 ArcGIS Pro 后重试。")
            return
        try:
            subprocess.Popen([str(executable)], close_fds=True)
        except OSError as exc:
            if getattr(exc, "winerror", None) != 740:
                raise
            os.startfile(str(executable))
            self.status.setText("Windows 正在请求权限启动 ArcGIS Pro；桥接服务保持运行。")
            return
        self.status.setText(f"已请求启动 ArcGIS Pro：{executable}")

    def install_addin(self):
        if not ADDIN_PROJECT.is_file():
            QMessageBox.warning(self, "缺少加载项工程", "未找到随应用提供的 ArcGIS Pro 加载项工程。")
            return
        install = str(self._pro_install_path() or "")
        if not install:
            QMessageBox.information(self, "需要 ArcGIS Pro", "未检测到 ArcGIS Pro，请先自动检测或手动选择 ArcGISPro.exe。")
            return
        self.start_button.setEnabled(False)
        self.status.setText("正在构建 Pro 加载项…首次构建可能需要下载 .NET 8 目标包。")
        self.build_worker = AddinBuildWorker(ADDIN_PROJECT, install, ROOT / "dist" / "addin_build", self)
        self.build_worker.completed.connect(self._finish_addin_build)
        self.build_worker.start()

    def _finish_addin_build(self, success, output):
        self.start_button.setEnabled(True)
        if not success:
            self._launch_when_installed = False
            self.status.setText("加载项构建失败。")
            QMessageBox.warning(self, "构建失败", output or "dotnet 未返回错误详情。")
            return
        build_dir = ROOT / "dist" / "addin_build"
        config = ROOT / "arcgis_pro_addin" / "Config.daml"
        ADDIN_PACKAGE.parent.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(ADDIN_PACKAGE, "w", zipfile.ZIP_DEFLATED) as package:
            package.write(config, "Config.daml")
            package.write(ROOT / "arcgis_pro_addin" / "Images" / "XiaoYu.png", "Images/XiaoYu.png")
            package.write(ROOT / "arcgis_pro_addin" / "Images" / "HeroBanner.png", "Images/HeroBanner.png")
            for file in build_dir.iterdir():
                if file.is_file() and (file.name.endswith(".dll") or file.name.endswith(".deps.json") or file.suffix == ".pdb"):
                    package.write(file, f"Install/{file.name}")
        install_root = Path.home() / "Documents" / "ArcGIS" / "AddIns" / "ArcGISPro" / "9c55a1832c7c4c9c87bf9706b2a4a161"
        install_root.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ADDIN_PACKAGE, install_root / ADDIN_PACKAGE.name)
        self.addin_status.value_label.setText("已安装 · 需要重启 ArcGIS Pro 生效")
        self.status.setText(f"已安装加载项：{install_root / ADDIN_PACKAGE.name}。ArcGIS Pro 通常需重启后加载新版本。")
        QMessageBox.information(self, "安装完成", "小鱼智能 ArcGIS Pro 加载项已安装。如果 ArcGIS Pro 已经打开，请重启它；如果尚未运行，桌面端将继续启动 Pro。")
        if self._launch_when_installed:
            self._launch_when_installed = False
            self.launch_pro()

    def refresh_connection(self):
        if self._diagnostic_id:
            result = self.bridge.command_result(self._diagnostic_id)
            if result:
                self.status.setText(result["message"] or "ArcGIS Pro 已确认桌面端命令。")
                self._diagnostic_id = ""
        state = self.bridge.status()
        if state["connected"]:
            self.connection_status.value_label.setText("已连接 · Pro " + (state["version"] or "版本未知"))
            self.project_label.setText(state["project"] or "已连接，当前工程未命名")
            self.layers_label.setText("当前图层：" + ("、".join(state["layers"][:20]) if state["layers"] else "无图层"))
        elif self.bridge.running:
            self.connection_status.value_label.setText(f"桥接已启动 · 127.0.0.1:{self.bridge.port} · 等待 Pro")
            self.project_label.setText("等待 Pro 加载项连接")
            self.layers_label.setText("打开 ArcGIS Pro 并启用‘小鱼智能’功能区即可自动配对。")
        else:
            self.connection_status.value_label.setText("未启动")

    def stop_bridge(self):
        self.bridge.stop()
        self.refresh_connection()
        self.status.setText("本机桥接服务已停止。ArcGIS Pro 加载项将在下次心跳时显示为离线。")

    def send_diagnostic(self):
        if not self.bridge.running:
            QMessageBox.information(self, "桥接未启动", "请先点击‘一键启动并连接’启动本机桥接服务。")
            return
        if not self.bridge.status()["connected"]:
            QMessageBox.information(self, "加载项未连接", "桌面桥接已启动，但尚未收到 ArcGIS Pro 加载项心跳。")
            return
        command_id = self.bridge.enqueue_command("ping")
        self._diagnostic_id = command_id
        self.status.setText(f"已发送诊断命令（编号 {command_id[:8]}），等待 Pro 加载项确认。")

    def show_help(self):
        QMessageBox.information(self, "桌面端与 Pro 连接", "1. 点击‘一键启动并连接’。\n2. 首次使用会构建并安装 ArcGIS Pro 加载项。\n3. 重新启动 ArcGIS Pro。\n4. 在‘智能助手’功能区打开小鱼面板。\n5. 桌面端显示已连接后，即可同步工程名称与图层摘要。\n\n桥接仅监听本机回环地址，令牌不会显示在界面或日志中。")

    def closeEvent(self, event):
        self.bridge.stop()
        super().closeEvent(event)
