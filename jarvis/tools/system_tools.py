"""Windows laptop control tools (safe execution with confirmation gates for risky actions)."""

from __future__ import annotations

import datetime as dt
import os
import re
import shutil
import subprocess
import webbrowser
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from jarvis.config import JarvisConfig

APP_ALIASES: dict[str, list[str]] = {
    "notepad": ["notepad.exe"],
    "नोटपैड": ["notepad.exe"],
    "calculator": ["calc.exe"],
    "calc": ["calc.exe"],
    "कैलकुलेटर": ["calc.exe"],
    "explorer": ["explorer.exe"],
    "file explorer": ["explorer.exe"],
    "files": ["explorer.exe"],
    "cmd": ["cmd.exe"],
    "terminal": ["wt.exe"],
    "powershell": ["powershell.exe"],
    "paint": ["mspaint.exe"],
    "task manager": ["taskmgr.exe"],
    "taskmgr": ["taskmgr.exe"],
    "settings": ["ms-settings:"],
    "camera": ["microsoft.windows.camera:"],
    "chrome": ["chrome.exe"],
    "edge": ["msedge.exe"],
    "vscode": ["code"],
    "vs code": ["code"],
    "code": ["code"],
    "obs": ["obs64.exe"],
    "capcut": ["CapCut.exe"],
    "spotify": ["spotify:"],
    "whatsapp": ["whatsapp:"],
}


def _safe_filename(name: str, default_ext: str = ".md") -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9._-]+", "_", name.strip()).strip("._")
    if not cleaned:
        cleaned = f"note_{dt.datetime.now().strftime('%Y%m%d_%H%M%S')}"
    if "." not in cleaned:
        cleaned += default_ext
    return cleaned


class SystemTools:
    """Safe Windows OS helper tools bound to JarvisConfig."""

    def __init__(self, config: JarvisConfig) -> None:
        self.config = config

    def system_status(self) -> dict[str, Any]:
        disk = shutil.disk_usage(self.config.root.anchor or "C:\\")
        info: dict[str, Any] = {
            "ok": True,
            "timestamp": dt.datetime.now().isoformat(timespec="seconds"),
            "cpu_count": os.cpu_count() or 1,
            "cpu_percent": None,
            "ram_used_gb": None,
            "ram_total_gb": None,
            "ram_percent": None,
            "disk_free_gb": round(disk.free / (1024**3), 1),
            "disk_total_gb": round(disk.total / (1024**3), 1),
            "battery_percent": None,
            "power_plugged": None,
        }
        try:
            import psutil

            info["cpu_percent"] = psutil.cpu_percent(interval=0.2)
            mem = psutil.virtual_memory()
            info["ram_used_gb"] = round(mem.used / (1024**3), 1)
            info["ram_total_gb"] = round(mem.total / (1024**3), 1)
            info["ram_percent"] = mem.percent
            bat = psutil.sensors_battery()
            if bat is not None:
                info["battery_percent"] = round(bat.percent)
                info["power_plugged"] = bool(bat.power_plugged)
        except Exception:
            pass
        return info

    def open_app(self, app_name: str) -> dict[str, Any]:
        key = app_name.strip().lower()
        if not key:
            return {"ok": False, "error": "app_name cannot be empty."}
        target = APP_ALIASES.get(key)
        if target is None:
            # Allow only known simple executable names without path traversal or shell metacharacters.
            if not re.match(r"^[a-zA-Z0-9 ._-]+$", key):
                return {"ok": False, "error": f"Unsupported app name: {app_name}"}
            target = [key]

        cmd = target[0]
        try:
            if cmd.endswith(":") or cmd.startswith("ms-"):
                os.startfile(cmd)  # type: ignore[attr-defined]
            else:
                exe = shutil.which(cmd) or cmd
                subprocess.Popen([exe], shell=False)
            return {"ok": True, "message": f"Opened app: {app_name}", "target": cmd}
        except FileNotFoundError:
            return {"ok": False, "error": f"App not found on PATH: {app_name} ({cmd})"}
        except Exception as exc:
            return {"ok": False, "error": f"Could not launch {app_name}: {exc}"}

    def open_website(self, url: str) -> dict[str, Any]:
        raw = url.strip()
        if not raw.startswith(("http://", "https://")):
            raw = "https://" + raw
        parsed = urlparse(raw)
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            return {"ok": False, "error": f"Invalid URL: {url}"}
        webbrowser.open(raw)
        return {"ok": True, "message": f"Opened website: {raw}", "url": raw}

    def list_directory(self, path: str = "") -> dict[str, Any]:
        target = Path(path).expanduser() if path.strip() else Path.home()
        if not target.exists():
            return {"ok": False, "error": f"Path does not exist: {target}"}
        if not target.is_dir():
            return {"ok": False, "error": f"Path is not a directory: {target}"}
        entries = []
        for item in sorted(target.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower()))[:60]:
            entries.append(
                {
                    "name": item.name,
                    "type": "dir" if item.is_dir() else "file",
                    "size_bytes": item.stat().st_size if item.is_file() else None,
                }
            )
        return {"ok": True, "path": str(target), "entries": entries, "count": len(entries)}

    def search_files(self, query: str, root_dir: str = "", max_results: int = 20) -> dict[str, Any]:
        term = query.strip().lower()
        if not term:
            return {"ok": False, "error": "query cannot be empty."}
        max_results = max(1, min(int(max_results or 20), 50))
        if root_dir.strip():
            roots = [Path(root_dir).expanduser()]
        else:
            home = Path.home()
            roots = [p for p in (home / "Desktop", home / "Documents", home / "Downloads", home / "Videos") if p.exists()]
            if not roots:
                roots = [home]

        matches: list[str] = []
        for base in roots:
            if not base.exists():
                continue
            for dirpath, dirnames, filenames in os.walk(base):
                # Skip noisy hidden/build directories.
                dirnames[:] = [
                    d for d in dirnames if not d.startswith(".") and d.lower() not in {"node_modules", "__pycache__", ".venv"}
                ]
                for fname in filenames:
                    if term in fname.lower():
                        matches.append(str(Path(dirpath) / fname))
                        if len(matches) >= max_results:
                            return {"ok": True, "query": query, "matches": matches, "truncated": True}
        return {"ok": True, "query": query, "matches": matches, "truncated": False}

    def read_text_file(self, path: str, max_chars: int = 8000) -> dict[str, Any]:
        target = Path(path).expanduser()
        if not target.exists() or not target.is_file():
            return {"ok": False, "error": f"File not found: {target}"}
        cap = max(200, min(int(max_chars or 8000), 20000))
        try:
            content = target.read_text(encoding="utf-8", errors="replace")
            return {
                "ok": True,
                "path": str(target),
                "content": content[:cap],
                "truncated": len(content) > cap,
            }
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def write_note(self, title: str, content: str) -> dict[str, Any]:
        fname = _safe_filename(title, ".md")
        target = self.config.data_dir / "notes" / fname
        target.write_text(content, encoding="utf-8")
        return {"ok": True, "path": str(target), "message": f"Saved note: {target.name}"}

    def take_screenshot(self, label: str = "screen") -> dict[str, Any]:
        stamp = dt.datetime.now().strftime("%Y%m%d_%H%M%S")
        fname = _safe_filename(f"{label}_{stamp}", ".png")
        out_path = self.config.data_dir / "screenshots" / fname
        try:
            from PIL import ImageGrab

            img = ImageGrab.grab()
            img.save(out_path)
            return {"ok": True, "path": str(out_path), "size": list(img.size)}
        except Exception as exc:
            return {"ok": False, "error": f"Screenshot failed: {exc}"}

    def control_volume(self, action: str, steps: int = 5) -> dict[str, Any]:
        act = action.strip().lower()
        steps = max(1, min(int(steps or 5), 25))
        key_map = {"up": "[char]175", "down": "[char]174", "mute": "[char]173"}
        if act not in key_map:
            return {"ok": False, "error": "action must be one of: up, down, mute"}
        repeat = 1 if act == "mute" else steps
        ps_cmd = (
            "$ws = New-Object -ComObject WScript.Shell; "
            f"1..{repeat} | ForEach-Object {{ $ws.SendKeys({key_map[act]}) }}"
        )
        try:
            subprocess.run(
                ["powershell", "-NoProfile", "-Command", ps_cmd],
                check=True,
                timeout=10,
                capture_output=True,
            )
            return {"ok": True, "message": f"Volume {act} executed ({repeat} step(s))."}
        except Exception as exc:
            return {"ok": False, "error": f"Volume control failed: {exc}"}

    def delete_file(self, path: str) -> dict[str, Any]:
        """Sensitive action: invoked only after explicit user confirmation."""
        target = Path(path).expanduser()
        if not target.exists():
            return {"ok": False, "error": f"Path not found: {target}"}
        try:
            if target.is_dir():
                return {"ok": False, "error": "Refusing to recursively delete directories; specify a single file."}
            target.unlink()
            return {"ok": True, "message": f"Deleted file: {target}"}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def lock_screen(self) -> dict[str, Any]:
        """Sensitive action: invoked only after explicit user confirmation."""
        try:
            subprocess.run(["rundll32.exe", "user32.dll,LockWorkStation"], check=True, timeout=5)
            return {"ok": True, "message": "Windows screen locked."}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def run_powershell(self, command: str) -> dict[str, Any]:
        """Sensitive action: invoked only after explicit user confirmation."""
        if not command.strip():
            return {"ok": False, "error": "command cannot be empty."}
        try:
            proc = subprocess.run(
                ["powershell", "-NoProfile", "-NonInteractive", "-Command", command],
                timeout=30,
                capture_output=True,
                text=True,
            )
            return {
                "ok": proc.returncode == 0,
                "returncode": proc.returncode,
                "stdout": (proc.stdout or "")[:4000],
                "stderr": (proc.stderr or "")[:4000],
            }
        except Exception as exc:
            return {"ok": False, "error": str(exc)}
