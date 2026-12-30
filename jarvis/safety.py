"""Safety confirmation queue for sensitive or external actions."""

from __future__ import annotations

import threading
import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Callable


@dataclass
class PendingAction:
    """Represents a sensitive tool call waiting for explicit user approval."""

    id: str
    tool_name: str
    arguments: dict[str, Any]
    summary: str
    risk_level: str  # "medium" | "high"
    created_at: float = field(default_factory=time.time)
    status: str = "pending"  # "pending" | "approved" | "rejected" | "executed" | "failed"
    result: Any = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "tool_name": self.tool_name,
            "arguments": self.arguments,
            "summary": self.summary,
            "risk_level": self.risk_level,
            "created_at": self.created_at,
            "status": self.status,
            "result": self.result,
        }


class ConfirmationStore:
    """Thread-safe store of actions awaiting user approval."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._actions: dict[str, PendingAction] = {}

    def request_approval(
        self,
        tool_name: str,
        arguments: dict[str, Any],
        summary: str,
        risk_level: str = "high",
    ) -> PendingAction:
        action_id = uuid.uuid4().hex[:10]
        action = PendingAction(
            id=action_id,
            tool_name=tool_name,
            arguments=dict(arguments),
            summary=summary,
            risk_level=risk_level,
        )
        with self._lock:
            self._actions[action_id] = action
        return action

    def list_pending(self) -> list[dict[str, Any]]:
        with self._lock:
            return [a.to_dict() for a in self._actions.values() if a.status == "pending"]

    def get(self, action_id: str) -> PendingAction | None:
        with self._lock:
            return self._actions.get(action_id)

    def resolve(
        self,
        action_id: str,
        approve: bool,
        executor: Callable[[str, dict[str, Any]], dict[str, Any]],
    ) -> dict[str, Any]:
        with self._lock:
            action = self._actions.get(action_id)
            if action is None:
                return {"ok": False, "error": f"Unknown action id: {action_id}"}
            if action.status != "pending":
                return {"ok": False, "error": f"Action {action_id} is already {action.status}"}
            if not approve:
                action.status = "rejected"
                action.result = {"ok": False, "cancelled": True, "message": "User rejected the action."}
                return {"ok": True, "action": action.to_dict()}
            action.status = "approved"
            name = action.tool_name
            args = dict(action.arguments)

        # Execute outside lock so long tasks (like YouTube uploads) don't block reads.
        try:
            res = executor(name, args)
            status = "executed" if res.get("ok", True) else "failed"
        except Exception as exc:  # pragma: no cover - defensive
            res = {"ok": False, "error": str(exc)}
            status = "failed"

        with self._lock:
            action.status = status
            action.result = res
            return {"ok": True, "action": action.to_dict()}
