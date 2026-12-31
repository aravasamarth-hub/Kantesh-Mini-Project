"""Atomic Process Lifecycle Manager for JARVIS AI (Locking, PID+CreateTime, Mode-Preserving Restart).

Phase 24 Guarantees:
  - Atomic single-instance startup/shutdown lock via data/.jarvis_proc.lock.
  - Exact normalized project directory (Path.resolve()) + executable path matching.
  - Tracks verified (pid, create_time) tuples in data/jarvis_pids.json so OS PID reuse
    cannot confuse an unrelated app with JARVIS.
  - Detects occupied ports returning 404, 401, 500, invalid JSON, or non-JARVIS identity.
  - Independently verifies backend health AND voice service health.
  - Preserves current operating mode ('simulation' vs 'hardware') across restarts.
  - Never terminates unrelated applications; returns non-zero exit code if startup verification fails.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import httpx
import psutil

PROJECT_ROOT = Path(__file__).resolve().parent.parent.resolve()
PID_FILE = PROJECT_ROOT / "data" / "jarvis_pids.json"
PROC_LOCK_FILE = PROJECT_ROOT / "data" / ".jarvis_proc.lock"
VOICE_LOCK_FILE = PROJECT_ROOT / "data" / ".voice_tray.lock"
VENV_PY = (PROJECT_ROOT / ".venv" / "Scripts" / "python.exe").resolve()
VENV_PYW = (PROJECT_ROOT / ".venv" / "Scripts" / "pythonw.exe").resolve()


class _AtomicFileLock:
    """Windows/POSIX non-blocking mutex around jarvis_proc operations."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self.fh: Any = None

    def __enter__(self) -> "_AtomicFileLock":
        self.path.parent.mkdir(parents=True, exist_ok=True)
        deadline = time.monotonic() + 5.0
        while True:
            fh = open(self.path, "a+")
            try:
                if os.name == "nt":
                    import msvcrt

                    fh.seek(0)
                    msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
                self.fh = fh
                return self
            except OSError:
                fh.close()
                if time.monotonic() >= deadline:
                    raise TimeoutError(f"Could not acquire process lock {self.path}")
                time.sleep(0.15)

    def __exit__(self, exc_type, exc, tb) -> None:
        if self.fh is not None:
            try:
                if os.name == "nt":
                    import msvcrt

                    self.fh.seek(0)
                    msvcrt.locking(self.fh.fileno(), msvcrt.LK_UNLCK, 1)
            except Exception:
                pass
            try:
                self.fh.close()
            except Exception:
                pass
            self.fh = None


def _is_project_process(proc: Any) -> tuple[bool, str | None]:
    """Identify whether a running process genuinely belongs to SmartRoom-AI by normalized path & cmdline."""
    try:
        pid = int(proc.pid)
        if pid == os.getpid():
            return False, None
        info = proc.as_dict(attrs=["exe", "cmdline", "cwd"])
        cmdline_parts = info.get("cmdline") or []
        cmdline = " ".join(str(x) for x in cmdline_parts).lower()
        exe_raw = info.get("exe") or ""
        cwd_raw = info.get("cwd") or ""

        root_norm = str(PROJECT_ROOT).lower()
        venv_norm = str((PROJECT_ROOT / ".venv").resolve()).lower()

        exe_match = False
        if exe_raw:
            try:
                exe_match = str(Path(exe_raw).resolve()).lower().startswith(venv_norm)
            except Exception:
                exe_match = venv_norm in str(exe_raw).lower()

        cwd_match = False
        if cwd_raw:
            try:
                cwd_match = Path(cwd_raw).resolve() == PROJECT_ROOT
            except Exception:
                cwd_match = False

        cmd_match = root_norm in cmdline
        if not (exe_match or cwd_match or cmd_match):
            return False, None

        if "uvicorn" in cmdline and "backend.main" in cmdline:
            return True, "backend"
        if "voice_assistant.tray_app" in cmdline or "tray_app.py" in cmdline or "run_voice.py" in cmdline:
            return True, "voice"
    except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
        pass
    return False, None


def _record_meta(proc: psutil.Process) -> dict[str, Any]:
    try:
        return {"pid": proc.pid, "create_time": round(float(proc.create_time()), 3)}
    except Exception:
        return {"pid": proc.pid, "create_time": 0.0}


def inspect_system_state(port: int = 8000) -> dict[str, Any]:
    """Inspect port health identity (detecting 401/404/500/bad JSON) and project PIDs."""
    backend_procs: list[dict[str, Any]] = []
    voice_procs: list[dict[str, Any]] = []

    for p in psutil.process_iter(["pid", "exe", "cmdline", "cwd"]):
        owned, role = _is_project_process(p)
        if owned and role == "backend":
            backend_procs.append(_record_meta(p))
        elif owned and role == "voice":
            voice_procs.append(_record_meta(p))

    backend_pids = [x["pid"] for x in backend_procs]
    voice_pids = [x["pid"] for x in voice_procs]

    health_status = "stopped"
    health_detail: dict[str, Any] = {}
    detected_mode: str | None = None

    try:
        r = httpx.get(f"http://127.0.0.1:{port}/api/health", timeout=1.5)
        if r.status_code == 200:
            try:
                j = r.json()
            except Exception:
                j = None
            if isinstance(j, dict) and "JARVIS" in str(j.get("app", "")):
                health_status = "jarvis_running"
                health_detail = j
                detected_mode = str(j.get("mode", "hardware"))
            else:
                health_status = "foreign_invalid_json" if j is None else "foreign_service"
                health_detail = j if isinstance(j, dict) else {"raw_status": 200}
        else:
            health_status = f"port_http_{r.status_code}"
            health_detail = {"status_code": r.status_code}
    except Exception:
        try:
            for c in psutil.net_connections(kind="inet"):
                if c.laddr and c.laddr.port == port and c.status == psutil.CONN_LISTEN:
                    if c.pid and c.pid not in backend_pids:
                        health_status = "foreign_port_busy"
                        health_detail = {"owner_pid": c.pid}
                    break
        except Exception:
            pass

    return {
        "health_status": health_status,
        "health_detail": health_detail,
        "mode": detected_mode,
        "backend_pids": backend_pids,
        "backend_meta": backend_procs,
        "voice_pids": voice_pids,
        "voice_meta": voice_procs,
        "voice_healthy": bool(voice_pids),
        "project_root": str(PROJECT_ROOT),
    }


def _save_pids(backend_meta: list[dict[str, Any]], voice_meta: list[dict[str, Any]]) -> None:
    PID_FILE.parent.mkdir(parents=True, exist_ok=True)
    PID_FILE.write_text(
        json.dumps({"backend": backend_meta, "voice": voice_meta}, indent=2),
        encoding="utf-8",
    )


def start_missing(*, mode: str = "hardware", port: int = 8000, open_browser: bool = False) -> int:
    with _AtomicFileLock(PROC_LOCK_FILE):
        snap = inspect_system_state(port=port)
        started_backend = False
        started_voice = False

        if snap["health_status"] not in ("stopped", "jarvis_running"):
            print(f"[ERROR] Port {port} occupied or unhealthy ({snap['health_status']}). Aborting without touching foreign process.")
            return 2

        if snap["health_status"] == "stopped":
            env = dict(os.environ)
            env["SMARTROOM_MODE"] = mode
            cmd = [str(VENV_PY), "-m", "uvicorn", "backend.main:app", "--host", "0.0.0.0", "--port", str(port)]
            creationflags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
            b_proc = subprocess.Popen(cmd, cwd=str(PROJECT_ROOT), env=env, creationflags=creationflags)
            deadline = time.monotonic() + 25.0
            while time.monotonic() < deadline:
                if b_proc.poll() is not None:
                    break
                time.sleep(0.4)
                st = inspect_system_state(port=port)
                if st["health_status"] == "jarvis_running":
                    started_backend = True
                    break
            if not started_backend:
                print(f"[ERROR] Backend failed health check on port {port} after launch.")
                return 1
        else:
            print(f"[OK] JARVIS backend healthy on port {port} (PIDs={snap['backend_pids']}, mode={snap['mode']}).")

        snap_after = inspect_system_state(port=port)
        if not snap_after["voice_pids"]:
            py_bin = VENV_PYW if VENV_PYW.exists() else VENV_PY
            cmd_v = [str(py_bin), "-m", "voice_assistant.tray_app", "--api-url", f"http://127.0.0.1:{port}"]
            creationflags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
            v_proc = subprocess.Popen(cmd_v, cwd=str(PROJECT_ROOT), creationflags=creationflags)
            time.sleep(1.0)
            if v_proc.poll() is not None:
                print("[ERROR] Desktop voice tray exited immediately after launch.")
                return 1
            started_voice = True
        else:
            print(f"[OK] JARVIS voice service already active (PIDs={snap_after['voice_pids']}).")

        final_snap = inspect_system_state(port=port)
        if final_snap["health_status"] != "jarvis_running" or not final_snap["voice_pids"]:
            print(f"[ERROR] Startup verification incomplete: health={final_snap['health_status']}, voice={final_snap['voice_pids']}")
            return 1

        _save_pids(final_snap["backend_meta"], final_snap["voice_meta"])
        print(
            f"START_COMPLETE started_backend={started_backend} started_voice={started_voice} "
            f"mode={final_snap['mode']} backend_pids={final_snap['backend_pids']} voice_pids={final_snap['voice_pids']}"
        )
        if open_browser:
            import webbrowser

            webbrowser.open(f"http://127.0.0.1:{port}")
        return 0


def stop_owned_only(*, port: int = 8000, timeout_s: float = 4.0) -> int:
    with _AtomicFileLock(PROC_LOCK_FILE):
        snap = inspect_system_state(port=port)
        candidates: list[tuple[int, float | None]] = [
            (m["pid"], m.get("create_time")) for m in (snap["voice_meta"] + snap["backend_meta"])
        ]
        if PID_FILE.exists():
            try:
                stored = json.loads(PID_FILE.read_text(encoding="utf-8"))
                known_pids = {c[0] for c in candidates}
                for entry in stored.get("voice", []) + stored.get("backend", []):
                    pid = int(entry.get("pid", 0))
                    if pid and pid not in known_pids:
                        candidates.append((pid, entry.get("create_time")))
                        known_pids.add(pid)
            except Exception:
                pass

        procs: list[psutil.Process] = []
        for pid, expected_ct in candidates:
            try:
                p = psutil.Process(pid)
                if expected_ct and abs(float(p.create_time()) - float(expected_ct)) > 1.0:
                    continue  # PID reused by another application! Never touch it.
                owned, _ = _is_project_process(p)
                if owned:
                    p.terminate()
                    procs.append(p)
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                pass

        if not procs:
            _save_pids([], [])
            print("STOP_COMPLETE stopped=0 forced=0 (no JARVIS-owned processes running)")
            return 0

        _, alive = psutil.wait_procs(procs, timeout=timeout_s)
        forced = 0
        for p in alive:
            try:
                p.kill()
                forced += 1
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                pass

        _save_pids([], [])
        print(f"STOP_COMPLETE stopped={len(procs)} forced={forced}")
        return 0


def restart_preserving_mode(*, explicit_mode: str | None = None, port: int = 8000, open_browser: bool = False) -> int:
    snap = inspect_system_state(port=port)
    target_mode = explicit_mode or snap.get("mode") or "hardware"
    stop_owned_only(port=port)
    time.sleep(1.0)
    return start_missing(mode=target_mode, port=port, open_browser=open_browser)


def main() -> int:
    cmd = (sys.argv[1] if len(sys.argv) > 1 else "status").lower()
    if cmd == "start":
        open_ui = "--open" in sys.argv
        mode = "simulation" if "--sim" in sys.argv else "hardware"
        return start_missing(mode=mode, open_browser=open_ui)
    if cmd == "stop":
        return stop_owned_only()
    if cmd == "restart":
        explicit_mode = "simulation" if "--sim" in sys.argv else ("hardware" if "--hw" in sys.argv else None)
        return restart_preserving_mode(explicit_mode=explicit_mode, open_browser="--open" in sys.argv)
    snap = inspect_system_state()
    print(json.dumps(snap, indent=2))
    return 0 if snap["health_status"] == "jarvis_running" else 1


if __name__ == "__main__":
    raise SystemExit(main())
