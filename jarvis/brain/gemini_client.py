"""Gemini Interactions API client (google-genai >= 3.8.0)."""

from __future__ import annotations

import json
from typing import Any, Callable

from jarvis.config import JarvisConfig

SYSTEM_INSTRUCTION = """You are JARVIS, a loyal, sharp, practical personal AI assistant running on the user's Windows laptop.
- Reply concisely and naturally in the user's language (Hindi, Hinglish, or English). If the user writes or speaks Hindi/Hinglish, respond in clean Hinglish/Hindi.
- You have tools to control the laptop (apps, websites, files, notes, screenshots, volume, system stats), manage reminders, and manage the user's YouTube channel (generate scripts/SEO drafts, search videos, read channel stats, queue drafts, and upload videos).
- Safety rule: Sensitive actions (run_powershell, lock_screen, delete_file, yt_upload_video) NEVER execute silently — calling them queues a confirmation card for the user. Clearly tell the user what is queued and ask them to approve it in the dashboard or CLI.
- Never claim a file was deleted, a command ran, or a YouTube video was uploaded unless the tool returned ok=True and completed status (not pending_confirmation).
- Be concise, proactive, and helpful."""


class GeminiBrain:
    """Wrapper around google.genai Interactions API with stateful tool calling."""

    def __init__(self, config: JarvisConfig) -> None:
        self.config = config
        self._client: Any = None
        self._previous_interaction_id: str | None = None

    @property
    def is_configured(self) -> bool:
        return self.config.has_gemini

    def _get_client(self) -> Any:
        if self._client is None:
            from google import genai  # lazy import so offline mode works without SDK installed

            self._client = genai.Client(api_key=self.config.gemini_api_key)
        return self._client

    def reset(self) -> None:
        self._previous_interaction_id = None

    def chat(
        self,
        user_message: str,
        gemini_tools: list[dict[str, Any]],
        execute_tool: Callable[[str, dict[str, Any]], dict[str, Any]],
        model_override: str | None = None,
        max_tool_rounds: int = 6,
    ) -> dict[str, Any]:
        if not self.is_configured:
            return {
                "ok": False,
                "error": "GEMINI_API_KEY is not set in .env.",
                "provider": "gemini",
            }

        try:
            client = self._get_client()
        except ImportError:
            return {
                "ok": False,
                "error": "google-genai package is not installed. Run pip install -U google-genai.",
                "provider": "gemini",
            }

        model = model_override or self.config.gemini_model
        current_input: Any = user_message
        prev_id = self._previous_interaction_id
        tool_events: list[dict[str, Any]] = []
        pending_actions: list[dict[str, Any]] = []

        try:
            interaction = None
            for _ in range(max_tool_rounds):
                kwargs: dict[str, Any] = {
                    "model": model,
                    "input": current_input,
                    "system_instruction": SYSTEM_INSTRUCTION,
                    "tools": gemini_tools,
                }
                if prev_id:
                    kwargs["previous_interaction_id"] = prev_id

                interaction = client.interactions.create(**kwargs)
                prev_id = interaction.id

                function_results: list[dict[str, Any]] = []
                for step in getattr(interaction, "steps", None) or []:
                    if getattr(step, "type", None) == "function_call":
                        name = step.name
                        args = dict(step.arguments or {})
                        result = execute_tool(name, args)
                        tool_events.append({"tool": name, "args": args, "result": result})
                        if result.get("pending_confirmation") and result.get("action"):
                            pending_actions.append(result["action"])
                        function_results.append(
                            {
                                "type": "function_result",
                                "name": name,
                                "call_id": step.id,
                                "result": [
                                    {
                                        "type": "text",
                                        "text": json.dumps(result, ensure_ascii=False, default=str),
                                    }
                                ],
                            }
                        )

                if not function_results:
                    break
                current_input = function_results

            self._previous_interaction_id = prev_id
            text = (getattr(interaction, "output_text", None) or "").strip()
            if not text and pending_actions:
                text = "Maine action approval ke liye queue kar diya hai. Kripya neeche confirm karein."
            return {
                "ok": True,
                "provider": "gemini",
                "model": model,
                "text": text or "(No text response returned.)",
                "tool_events": tool_events,
                "pending_actions": pending_actions,
            }
        except Exception as exc:
            # Reset conversation pointer on stale/invalid interaction ID errors.
            if "previous_interaction" in str(exc).lower() or "not found" in str(exc).lower():
                self._previous_interaction_id = None
            return {
                "ok": False,
                "provider": "gemini",
                "model": model,
                "error": str(exc),
                "tool_events": tool_events,
                "pending_actions": pending_actions,
            }
