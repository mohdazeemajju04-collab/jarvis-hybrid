"""Offline Ollama REST client with native tool calling and fallback."""

from __future__ import annotations

import json
from typing import Any, Callable

import requests

from jarvis.brain.gemini_client import SYSTEM_INSTRUCTION
from jarvis.config import JarvisConfig


class OllamaBrain:
    """Local offline brain powered by Ollama (/api/chat)."""

    def __init__(self, config: JarvisConfig) -> None:
        self.config = config
        self._messages: list[dict[str, Any]] = []
        self._session = requests.Session()
        # Local Ollama calls should never route through an HTTP proxy.
        self._session.trust_env = False

    def reset(self) -> None:
        self._messages.clear()

    def list_models(self, timeout: float = 1.5) -> list[str]:
        try:
            resp = self._session.get(f"{self.config.ollama_url}/api/tags", timeout=timeout)
            resp.raise_for_status()
            data = resp.json()
            return [m.get("name", "") for m in data.get("models", []) if m.get("name")]
        except Exception:
            return []

    def is_available(self, timeout: float = 1.5) -> bool:
        try:
            resp = self._session.get(f"{self.config.ollama_url}/api/tags", timeout=timeout)
            return resp.status_code == 200
        except Exception:
            return False

    def _pick_model(self) -> str:
        installed = self.list_models()
        if not installed:
            return self.config.ollama_model
        if self.config.ollama_model in installed:
            return self.config.ollama_model
        # Match by base name before colon (e.g. qwen2.5 matches qwen2.5:7b-instruct)
        prefix = self.config.ollama_model.split(":")[0]
        for m in installed:
            if m.startswith(prefix):
                return m
        return installed[0]

    def chat(
        self,
        user_message: str,
        ollama_tools: list[dict[str, Any]],
        execute_tool: Callable[[str, dict[str, Any]], dict[str, Any]],
        max_tool_rounds: int = 6,
    ) -> dict[str, Any]:
        installed = self.list_models()
        if not installed:
            return {
                "ok": False,
                "provider": "ollama",
                "error": (
                    f"Ollama server is not reachable at {self.config.ollama_url} "
                    "or no model is installed. Run scripts/install_ollama.ps1 or start Ollama."
                ),
            }

        model = self._pick_model()
        messages = [{"role": "system", "content": SYSTEM_INSTRUCTION}, *self._messages[-16:]]
        messages.append({"role": "user", "content": user_message})

        tool_events: list[dict[str, Any]] = []
        pending_actions: list[dict[str, Any]] = []
        use_tools = bool(ollama_tools)

        try:
            reply_text = ""
            for _ in range(max_tool_rounds):
                payload: dict[str, Any] = {
                    "model": model,
                    "messages": messages,
                    "stream": False,
                }
                if use_tools:
                    payload["tools"] = ollama_tools

                resp = self._session.post(
                    f"{self.config.ollama_url}/api/chat",
                    json=payload,
                    timeout=120,
                )

                # Some lightweight local models don't support native tool calling.
                if resp.status_code == 400 and use_tools and "tool" in resp.text.lower():
                    use_tools = False
                    payload.pop("tools", None)
                    resp = self._session.post(
                        f"{self.config.ollama_url}/api/chat",
                        json=payload,
                        timeout=120,
                    )

                resp.raise_for_status()
                data = resp.json()
                msg = data.get("message") or {}
                messages.append(msg)
                reply_text = (msg.get("content") or "").strip()

                tool_calls = msg.get("tool_calls") or []
                if not tool_calls:
                    break

                for tc in tool_calls:
                    fn = tc.get("function") or {}
                    name = fn.get("name", "")
                    args = fn.get("arguments") or {}
                    if isinstance(args, str):
                        try:
                            args = json.loads(args)
                        except json.JSONDecodeError:
                            args = {}
                    result = execute_tool(name, args)
                    tool_events.append({"tool": name, "args": args, "result": result})
                    if result.get("pending_confirmation") and result.get("action"):
                        pending_actions.append(result["action"])
                    messages.append(
                        {
                            "role": "tool",
                            "content": json.dumps(result, ensure_ascii=False, default=str),
                        }
                    )

            # Persist only clean user/assistant turns to local memory.
            self._messages.append({"role": "user", "content": user_message})
            self._messages.append({"role": "assistant", "content": reply_text})

            if not reply_text and pending_actions:
                reply_text = "Maine action approval ke liye queue kar diya hai. Kripya neeche confirm karein."
            return {
                "ok": True,
                "provider": "ollama",
                "model": model,
                "text": reply_text or "(No response from local model.)",
                "tool_events": tool_events,
                "pending_actions": pending_actions,
            }
        except Exception as exc:
            return {
                "ok": False,
                "provider": "ollama",
                "model": model,
                "error": str(exc),
                "tool_events": tool_events,
                "pending_actions": pending_actions,
            }
