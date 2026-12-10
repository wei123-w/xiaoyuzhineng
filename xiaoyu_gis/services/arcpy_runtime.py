from __future__ import annotations

import os
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path


@dataclass(slots=True)
class RuntimeInfo:
    available: bool
    executable: str = ""
    message: str = ""
    installed: bool = False
    install_path: str = ""


class ArcPyRuntime:
    def __init__(self, configured_path="", configured_install_path=""):
        self.configured_path = configured_path
        self.configured_install_path = configured_install_path

    def _candidates(self):
        values = [self.configured_path, os.environ.get("ARCGIS_PRO_PYTHON", "")]
        roots = self._installation_paths()
        for install in roots:
            environment_root = Path(install, "bin", "Python", "envs")
            if environment_root.is_dir():
                values.extend(str(path / "python.exe") for path in environment_root.iterdir() if (path / "python.exe").is_file())
            values.append(str(Path(install, "bin", "Python", "python.exe")))
        for root in (os.environ.get("ProgramFiles", "C:/Program Files"), os.environ.get("ProgramW6432", "C:/Program Files")):
            values.extend(str(path) for path in Path(root).glob("ArcGIS/Pro/bin/Python/envs/*/python.exe"))
            values.extend(str(path) for path in Path(root).glob("ArcGIS/Pro/bin/Python/python.exe"))
        return list(dict.fromkeys(filter(None, values)))

    def _installation_paths(self):
        paths = []
        if self.configured_install_path:
            configured_install = Path(self.configured_install_path)
            if (configured_install / "bin" / "ArcGISPro.exe").is_file():
                paths.append(str(configured_install))
        for configured in (self.configured_path, os.environ.get("ARCGIS_PRO_PYTHON", "")):
            if configured:
                for parent in Path(configured).parents:
                    if parent.name.casefold() == "pro" and (parent / "bin" / "ArcGISPro.exe").is_file():
                        paths.append(str(parent))
                        break
        for root in (os.environ.get("ProgramFiles", "C:/Program Files"), os.environ.get("ProgramW6432", "C:/Program Files")):
            candidate = Path(root, "ArcGIS", "Pro")
            if (candidate / "bin" / "ArcGISPro.exe").is_file():
                paths.append(str(candidate))
        if sys.platform == "win32":
            try:
                import winreg
                locations = (
                    (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\ESRI\ArcGISPro"),
                    (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\ESRI\ArcGISPro"),
                )
                for root, key_path in locations:
                    try:
                        with winreg.OpenKey(root, key_path) as key:
                            for value_name in ("InstallDir", "InstallPath"):
                                try:
                                    value, _ = winreg.QueryValueEx(key, value_name)
                                except OSError:
                                    continue
                                candidate = Path(value)
                                if (candidate / "bin" / "ArcGISPro.exe").is_file():
                                    paths.append(str(candidate))
                    except OSError:
                        continue
                uninstall_roots = (
                    r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall",
                    r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall",
                )
                for key_path in uninstall_roots:
                    try:
                        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, key_path) as root_key:
                            count = winreg.QueryInfoKey(root_key)[0]
                            for index in range(count):
                                try:
                                    subkey_name = winreg.EnumKey(root_key, index)
                                    with winreg.OpenKey(root_key, subkey_name) as subkey:
                                        display_name, _ = winreg.QueryValueEx(subkey, "DisplayName")
                                        if "arcgis pro" not in str(display_name).casefold():
                                            continue
                                        for value_name in ("InstallLocation", "InstallDir"):
                                            try:
                                                value, _ = winreg.QueryValueEx(subkey, value_name)
                                            except OSError:
                                                continue
                                            candidate = Path(value)
                                            if (candidate / "bin" / "ArcGISPro.exe").is_file():
                                                paths.append(str(candidate))
                                except OSError:
                                    continue
                    except OSError:
                        continue
            except ImportError:
                pass
        return list(dict.fromkeys(paths))

    def detect(self):
        installations = self._installation_paths()
        for candidate in self._candidates():
            checked = self.verify(candidate)
            if checked.available:
                install_path = next((path for path in installations if Path(candidate).is_relative_to(Path(path))), "")
                installed = bool(installations)
                message = checked.message
                if installed:
                    message += f"；已检测到 ArcGIS Pro 安装：{install_path or installations[0]}"
                else:
                    message += "；未发现标准位置的 ArcGIS Pro 主程序，当前解释器仍可导入 ArcPy"
                return RuntimeInfo(True, candidate, message, installed, install_path or (installations[0] if installations else ""))
        if installations:
            return RuntimeInfo(False, message=f"已检测到 ArcGIS Pro 安装：{installations[0]}，但未找到可导入 ArcPy 的 Python 环境。请手动选择 ArcGIS Pro 的 Python 解释器。", installed=True, install_path=installations[0])
        return RuntimeInfo(False, message="未检测到 ArcGIS Pro 安装，也未找到可用的 ArcPy Python 环境。可手动选择已配置 ArcPy 的 Python 解释器。")

    def verify(self, executable):
        if not executable or not Path(executable).is_file():
            return RuntimeInfo(False, message="所选路径不是有效的 Python 解释器文件。")
        try:
            creation_flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            result = subprocess.run([executable, "-c", "import arcpy; print(arcpy.GetInstallInfo().get('Version','未知版本'))"],
                                    capture_output=True, text=True, timeout=25, creationflags=creation_flags)
            if result.returncode != 0:
                detail = (result.stderr or result.stdout).strip().splitlines()
                return RuntimeInfo(False, message="该解释器无法导入 ArcPy。" + (f" {detail[-1]}" if detail else ""))
            version = result.stdout.strip().splitlines()[-1] if result.stdout.strip() else "版本未知"
            installations = self._installation_paths()
            candidate = Path(executable)
            install_path = next((path for path in installations if candidate.is_relative_to(Path(path))), "")
            installed = bool(installations)
            message = f"ArcPy 环境可用：{executable}（版本 {version}）"
            if installed:
                message += f"；已检测到 ArcGIS Pro 安装：{install_path or installations[0]}"
            return RuntimeInfo(True, executable, message, installed, install_path or (installations[0] if installations else ""))
        except subprocess.TimeoutExpired:
            return RuntimeInfo(False, message="验证 ArcPy 超时，请确认解释器可正常启动。")
        except OSError as exc:
            return RuntimeInfo(False, message=f"无法启动所选解释器：{exc}")
