from __future__ import annotations

import subprocess
import tempfile
import os
import threading
import time
import queue
from pathlib import Path

from PySide6.QtCore import QThread, Signal


class _GISWorker(QThread):
    completed = Signal(object)

    def __init__(self, registry, name, params):
        super().__init__()
        self.registry, self.name, self.params = registry, name, params

    def run(self):
        try:
            self.completed.emit(self.registry.execute(self.name, self.params))
        except Exception as exc:
            from xiaoyu_gis.gis.result import GISResult
            self.completed.emit(GISResult(False, "参数校验失败，工具未执行。", error=f"{type(exc).__name__}: {exc}"))


class _ScriptWorker(QThread):
    output = Signal(str)
    completed = Signal(str)

    def __init__(self, executable, code, timeout=3600):
        super().__init__()
        self.executable, self.code, self.timeout = executable, code, timeout
        self.process = None

    def run(self):
        script_path = None
        try:
            with tempfile.NamedTemporaryFile("w", suffix=".py", encoding="utf-8", delete=False) as stream:
                stream.write(self.code)
                script_path = stream.name
            self.process = subprocess.Popen([self.executable, "-u", script_path], stdout=subprocess.PIPE,
                                            stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace",
                                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            lines = queue.Queue()
            reader = threading.Thread(target=self._read_output, args=(lines,), daemon=True)
            reader.start()
            chunks = []
            deadline = time.monotonic() + self.timeout
            while self.process.poll() is None:
                if time.monotonic() > deadline:
                    self._terminate_tree()
                    chunks.append("\n任务超过时限，进程已终止。")
                    break
                try:
                    text = lines.get(timeout=0.1)
                    chunks.append(text)
                    self.output.emit(text)
                except queue.Empty:
                    pass
            reader.join(timeout=2)
            while not lines.empty():
                text = lines.get_nowait()
                chunks.append(text)
                self.output.emit(text)
            chunks.append(f"\n\n进程退出代码：{self.process.returncode}")
            self.completed.emit("".join(chunks))
        except Exception as exc:
            self.completed.emit(f"启动失败：{type(exc).__name__}: {exc}")
        finally:
            if script_path:
                try:
                    os.unlink(script_path)
                except OSError:
                    pass

    def cancel(self):
        if self.process and self.process.poll() is None:
            self._terminate_tree()

    def _read_output(self, lines):
        if self.process and self.process.stdout:
            for line in self.process.stdout:
                lines.put(line)

    def _terminate_tree(self):
        if not self.process or self.process.poll() is not None:
            return
        if os.name == "nt":
            try:
                subprocess.Popen(["taskkill", "/PID", str(self.process.pid), "/T", "/F"],
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                 creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            except OSError:
                self.process.kill()
        else:
            self.process.kill()


class TaskRunner:
    def __init__(self, parent=None):
        self.parent = parent
        self.workers = []

    def _retain(self, worker):
        self.workers.append(worker)
        worker.finished.connect(lambda w=worker: self.workers.remove(w) if w in self.workers else None)

    def run_gis(self, registry, name, params, callback):
        worker = _GISWorker(registry, name, params)
        worker.completed.connect(callback)
        self._retain(worker)
        worker.start()
        return worker

    def run_script(self, executable, code, callback):
        worker = _ScriptWorker(executable, code)
        worker.completed.connect(callback)
        self._retain(worker)
        worker.start()
        return worker
