"""QProcess-based background job runner."""

from __future__ import annotations

import json
import sys
from pathlib import Path

from PySide6.QtCore import QObject, QProcess, QTemporaryDir, QTimer, Signal


class JobRunner(QObject):
    progress = Signal(str, str, int, int, str)
    finished = Signal(str, str, object)
    failed = Signal(str, str, str, str)
    cancelled = Signal(str, str)
    busy_changed = Signal(bool)

    def __init__(self, parent: QObject | None = None, worker_command: list[str] | None = None) -> None:
        super().__init__(parent)
        self._worker_command = worker_command
        self._process: QProcess | None = None
        self._temp_dir: QTemporaryDir | None = None
        self._buffer = b""
        self._stderr = ""
        self._job_id = ""
        self._kind = ""
        self._seq = 0
        self._cancelled = False
        self._terminal_event = False
        self._pending_event: tuple[str, dict] | None = None

    @property
    def is_running(self) -> bool:
        return self._process is not None

    @property
    def current_job_id(self) -> str:
        return self._job_id

    def run(self, kind: str, options: dict, layout_text: str, rules_text: str | None = None) -> str:
        if self.is_running:
            return ""
        self._seq += 1
        self._job_id = f"job-{self._seq}"
        self._kind = kind
        self._cancelled = False
        self._terminal_event = False
        self._pending_event = None
        self._buffer = b""
        self._stderr = ""
        temp_dir = QTemporaryDir()
        if not temp_dir.isValid():
            QTimer.singleShot(
                0, lambda: self.failed.emit(self._job_id, kind, "Could not create temporary job directory.", "")
            )
            return self._job_id
        temp_path = Path(temp_dir.path())
        layout_path = temp_path / "layout.MSK"
        layout_path.write_text(layout_text, encoding="utf-8")
        spec: dict = {
            "kind": kind,
            "layout_path": str(layout_path),
            "options": options,
        }
        if rules_text is not None:
            rules_path = temp_path / "rules.rul"
            rules_path.write_text(rules_text, encoding="utf-8")
            spec["rules_path"] = str(rules_path)
        spec_path = temp_path / "spec.json"
        spec_path.write_text(json.dumps(spec), encoding="utf-8")

        process = QProcess(self)
        process.setProcessChannelMode(QProcess.ProcessChannelMode.SeparateChannels)
        process.readyReadStandardOutput.connect(self._read_stdout)
        process.readyReadStandardError.connect(self._read_stderr)
        process.finished.connect(self._on_finished)
        process.errorOccurred.connect(self._on_error)
        if self._worker_command:
            command = [*self._worker_command, str(spec_path)]
        else:
            command = [sys.executable, "-m", "siliconcanvas", "_worker", str(spec_path)]
        self._process = process
        self._temp_dir = temp_dir
        process.start(command[0], command[1:])
        self.busy_changed.emit(True)
        return self._job_id

    def cancel(self) -> None:
        if self._process is None:
            return
        self._cancelled = True
        self._process.terminate()
        QTimer.singleShot(2000, self._kill_if_running)

    def shutdown(self) -> None:
        if self._process is not None:
            self._process.kill()
            self._process.waitForFinished(1000)
            self._cleanup()

    def _kill_if_running(self) -> None:
        if self._process is not None and self._process.state() != QProcess.ProcessState.NotRunning:
            self._process.kill()

    def _read_stderr(self) -> None:
        if self._process is not None:
            self._stderr += bytes(self._process.readAllStandardError()).decode("utf-8", "replace")

    def _read_stdout(self) -> None:
        if self._process is None:
            return
        self._buffer += bytes(self._process.readAllStandardOutput())
        self._drain_lines()

    def _drain_lines(self) -> None:
        while b"\n" in self._buffer:
            line, self._buffer = self._buffer.split(b"\n", 1)
            text = line.decode("utf-8", "replace").strip()
            if text:
                self._dispatch_line(text)

    def _dispatch_line(self, text: str) -> None:
        try:
            event = json.loads(text)
        except ValueError:
            self._stderr += text + "\n"
            return
        name = event.get("event")
        kind = str(event.get("kind") or self._kind)
        if name == "progress":
            self.progress.emit(
                self._job_id,
                kind,
                int(event.get("done", 0)),
                int(event.get("total", 0)),
                str(event.get("message", "")),
            )
        elif name == "result":
            self._terminal_event = True
            self._pending_event = ("result", event)
        elif name == "error":
            self._terminal_event = True
            self._pending_event = ("error", event)

    def _on_finished(self, exit_code: int, _exit_status) -> None:
        if self._process is not None:
            self._read_stdout()
            self._read_stderr()
        if self._buffer.strip():
            text = self._buffer.decode("utf-8", "replace").strip()
            self._buffer = b""
            if text:
                self._dispatch_line(text)
        job_id = self._job_id
        kind = self._kind
        cancelled = self._cancelled
        terminal = self._terminal_event
        pending = self._pending_event
        exit_code_value = exit_code
        stderr = self._stderr.strip()
        self._cleanup()
        if cancelled:
            self.cancelled.emit(job_id, kind)
        elif pending is not None and pending[0] == "result":
            data = pending[1].get("data", {})
            self.finished.emit(job_id, str(pending[1].get("kind") or kind), data)
        elif pending is not None and pending[0] == "error":
            self.failed.emit(
                job_id,
                str(pending[1].get("kind") or kind),
                str(pending[1].get("message", "Worker failed")),
                str(pending[1].get("traceback", "")),
            )
        elif not terminal:
            message = stderr or f"Worker exited with code {exit_code_value} without a result."
            self.failed.emit(job_id, kind, message, stderr)

    def _on_error(self, error) -> None:
        if self._process is None:
            return
        if error == QProcess.ProcessError.FailedToStart:
            self._terminal_event = True
            self.failed.emit(self._job_id, self._kind, "Could not start the background worker.", self._stderr)
            self._cleanup()

    def _cleanup(self) -> None:
        process = self._process
        self._process = None
        self._temp_dir = None
        if process is not None:
            process.deleteLater()
        self.busy_changed.emit(False)
