"""Local reminders and YouTube content/upload queue storage."""

from __future__ import annotations

import datetime as dt
import json
import threading
import uuid
from pathlib import Path
from typing import Any

from jarvis.config import JarvisConfig


class SchedulerTools:
    """Thread-safe JSON storage for reminders and YouTube upload queue."""

    def __init__(self, config: JarvisConfig) -> None:
        self.config = config
        self._lock = threading.Lock()
        self.reminders_path: Path = config.data_dir / "reminders.json"
        self.queue_path: Path = config.data_dir / "youtube_queue.json"

    def _read_list(self, path: Path) -> list[dict[str, Any]]:
        if not path.exists():
            return []
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            return data if isinstance(data, list) else []
        except Exception:
            return []

    def _write_list(self, path: Path, items: list[dict[str, Any]]) -> None:
        path.write_text(json.dumps(items, indent=2, ensure_ascii=False), encoding="utf-8")

    def add_reminder(self, text: str, due: str = "") -> dict[str, Any]:
        if not text.strip():
            return {"ok": False, "error": "Reminder text cannot be empty."}
        item = {
            "id": uuid.uuid4().hex[:8],
            "text": text.strip(),
            "due": due.strip(),
            "done": False,
            "created_at": dt.datetime.now().isoformat(timespec="seconds"),
        }
        with self._lock:
            items = self._read_list(self.reminders_path)
            items.append(item)
            self._write_list(self.reminders_path, items)
        return {"ok": True, "reminder": item, "message": f"Reminder saved [{item['id']}]: {item['text']}"}

    def list_reminders(self, include_done: bool = False) -> dict[str, Any]:
        with self._lock:
            items = self._read_list(self.reminders_path)
        if not include_done:
            items = [r for r in items if not r.get("done")]
        return {"ok": True, "reminders": items, "count": len(items)}

    def complete_reminder(self, reminder_id: str) -> dict[str, Any]:
        with self._lock:
            items = self._read_list(self.reminders_path)
            for item in items:
                if item.get("id") == reminder_id.strip():
                    item["done"] = True
                    item["completed_at"] = dt.datetime.now().isoformat(timespec="seconds")
                    self._write_list(self.reminders_path, items)
                    return {"ok": True, "reminder": item}
        return {"ok": False, "error": f"Reminder not found: {reminder_id}"}

    def queue_youtube_draft(
        self,
        title: str,
        status: str = "draft",
        scheduled_for: str = "",
        draft_file: str = "",
        video_file: str = "",
        notes: str = "",
    ) -> dict[str, Any]:
        item = {
            "id": uuid.uuid4().hex[:8],
            "title": title.strip() or "Untitled YouTube Video",
            "status": status.strip() or "draft",
            "scheduled_for": scheduled_for.strip(),
            "draft_file": draft_file.strip(),
            "video_file": video_file.strip(),
            "notes": notes.strip(),
            "created_at": dt.datetime.now().isoformat(timespec="seconds"),
        }
        with self._lock:
            items = self._read_list(self.queue_path)
            items.append(item)
            self._write_list(self.queue_path, items)
        return {"ok": True, "item": item}

    def list_youtube_queue(self) -> dict[str, Any]:
        with self._lock:
            items = self._read_list(self.queue_path)
        return {"ok": True, "queue": items, "count": len(items)}
