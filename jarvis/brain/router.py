"""Hybrid Router: switches cleanly between Gemini API, Offline Ollama, and direct local commands."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from jarvis.brain.gemini_client import GeminiBrain
from jarvis.brain.ollama_client import OllamaBrain
from jarvis.config import JarvisConfig
from jarvis.tools import ToolRegistry

_OFFLINE_HINTS = (
    "offline",
    "local",
    "private",
    "bina internet",
    "बिना इंटरनेट",
    "लोकल",
    "ऑफलाइन",
    "ऑफ़लाइन",
)

_COMPLEX_CLOUD_HINTS = (
    "youtube",
    "script",
    "seo",
    "title",
    "thumbnail",
    "research",
    "plan",
    "strategy",
    "यूट्यूब",
    "स्क्रिप्ट",
    "वीडियो आइडिया",
)


@dataclass
class BrainResponse:
    """Normalized response returned to CLI and local HUD server."""

    ok: bool
    provider: str  # "gemini" | "ollama" | "local-direct" | "none"
    model: str
    text: str
    tool_events: list[dict[str, Any]] = field(default_factory=list)
    pending_actions: list[dict[str, Any]] = field(default_factory=list)
    fallback_reason: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "provider": self.provider,
            "model": self.model,
            "text": self.text,
            "tool_events": self.tool_events,
            "pending_actions": self.pending_actions,
            "fallback_reason": self.fallback_reason,
        }


class HybridRouter:
    """Routes turns between Gemini cloud API and local Ollama with automatic fallback."""

    def __init__(self, config: JarvisConfig, registry: ToolRegistry) -> None:
        self.config = config
        self.registry = registry
        self.mode = config.mode
        self.gemini = GeminiBrain(config)
        self.ollama = OllamaBrain(config)

    def set_mode(self, mode: str) -> str:
        norm = mode.strip().lower()
        if norm not in {"auto", "gemini", "ollama"}:
            raise ValueError("Mode must be one of: auto, gemini, ollama")
        self.mode = norm
        self.config.mode = norm
        return self.mode

    def reset_memory(self) -> None:
        self.gemini.reset()
        self.ollama.reset()

    def status(self) -> dict[str, Any]:
        ollama_models = self.ollama.list_models(timeout=1.0)
        return {
            "mode": self.mode,
            "gemini_configured": self.gemini.is_configured,
            "gemini_model": self.config.gemini_model,
            "ollama_running": bool(ollama_models),
            "ollama_url": self.config.ollama_url,
            "ollama_models": ollama_models,
            "ollama_selected_model": self.ollama._pick_model() if ollama_models else self.config.ollama_model,
            "youtube_secrets_found": self.config.has_youtube_secrets,
            "youtube_token_found": self.config.has_youtube_token,
        }

    def _choose_provider_order(self, message: str) -> list[str]:
        if self.mode == "gemini":
            return ["gemini"]
        if self.mode == "ollama":
            return ["ollama"]

        lower = message.lower()
        prefers_offline = any(h in lower for h in _OFFLINE_HINTS)
        prefers_cloud = any(h in lower for h in _COMPLEX_CLOUD_HINTS)

        if prefers_offline and not prefers_cloud:
            return ["ollama", "gemini"]
        if prefers_cloud:
            return ["gemini", "ollama"]
        # Default auto order: Gemini first if configured, else Ollama, with fallback.
        if self.gemini.is_configured:
            return ["gemini", "ollama"]
        return ["ollama", "gemini"]

    def _try_direct_command(self, message: str) -> BrainResponse | None:
        """Handles essential laptop & YouTube queue commands even before any LLM is configured."""
        raw = message.strip()
        lower = raw.lower()

        if any(k in lower for k in ("system status", "laptop status", "cpu", "ram", "battery", "बैटरी", "सिस्टम स्टेटस")):
            res = self.registry.execute("system_status", {})
            text = (
                f"Laptop Status — CPU: {res.get('cpu_percent')}%, "
                f"RAM: {res.get('ram_used_gb')}/{res.get('ram_total_gb')} GB ({res.get('ram_percent')}%), "
                f"Disk Free: {res.get('disk_free_gb')} GB"
            )
            if res.get("battery_percent") is not None:
                text += f", Battery: {res.get('battery_percent')}%"
            return BrainResponse(
                ok=True,
                provider="local-direct",
                model="built-in",
                text=text,
                tool_events=[{"tool": "system_status", "args": {}, "result": res}],
            )

        if any(k in lower for k in ("screenshot", "screen shot", "स्क्रीनशॉट")):
            res = self.registry.execute("take_screenshot", {})
            msg = f"Screenshot saved: {res.get('path')}" if res.get("ok") else f"Screenshot failed: {res.get('error')}"
            return BrainResponse(
                ok=bool(res.get("ok")),
                provider="local-direct",
                model="built-in",
                text=msg,
                tool_events=[{"tool": "take_screenshot", "args": {}, "result": res}],
            )

        open_match = re.match(r"^(?:open|launch|start|खोलो)\s+(.+)$", lower)
        if open_match:
            target = open_match.group(1).strip().strip(".")
            if any(w in target for w in ("youtube", "google", "gmail", "github", "studio")):
                site_map = {
                    "youtube studio": "https://studio.youtube.com",
                    "studio": "https://studio.youtube.com",
                    "youtube": "https://www.youtube.com",
                    "google": "https://www.google.com",
                    "gmail": "https://mail.google.com",
                    "github": "https://github.com",
                }
                url = site_map.get(target, f"https://www.{target}.com" if "." not in target else f"https://{target}")
                res = self.registry.execute("open_website", {"url": url})
            else:
                res = self.registry.execute("open_app", {"app_name": target})
            msg = res.get("message") or res.get("error") or str(res)
            return BrainResponse(
                ok=bool(res.get("ok")),
                provider="local-direct",
                model="built-in",
                text=msg,
                tool_events=[{"tool": "open", "args": {"target": target}, "result": res}],
            )

        if any(k in lower for k in ("list reminders", "reminders", "रिमाइंडर दिखाओ")):
            res = self.registry.execute("list_reminders", {})
            items = res.get("reminders", [])
            if not items:
                text = "Abhi koi reminder saved nahi hai."
            else:
                lines = [f"- [{r['id']}] {r['text']} ({r.get('due', 'no time')})" for r in items]
                text = "Saved reminders:\n" + "\n".join(lines)
            return BrainResponse(
                ok=True,
                provider="local-direct",
                model="built-in",
                text=text,
                tool_events=[{"tool": "list_reminders", "args": {}, "result": res}],
            )

        if any(k in lower for k in ("youtube queue", "list queue", "queued videos", "ड्राफ्ट दिखाओ")):
            res = self.registry.execute("list_youtube_queue", {})
            items = res.get("queue", [])
            if not items:
                text = "YouTube draft queue abhi khaali hai."
            else:
                lines = [f"- [{q['id']}] {q['title']} ({q['status']})" for q in items]
                text = "YouTube queue:\n" + "\n".join(lines)
            return BrainResponse(
                ok=True,
                provider="local-direct",
                model="built-in",
                text=text,
                tool_events=[{"tool": "list_youtube_queue", "args": {}, "result": res}],
            )

        return None

    def chat(self, user_message: str) -> BrainResponse:
        order = self._choose_provider_order(user_message)
        gemini_tools = self.registry.gemini_schemas()
        ollama_tools = self.registry.ollama_schemas()
        errors: list[str] = []

        for idx, provider in enumerate(order):
            fallback_reason = "; ".join(errors) if idx > 0 and errors else None
            if provider == "gemini":
                if not self.gemini.is_configured:
                    errors.append("Gemini API key not configured")
                    continue
                cloud_model = (
                    self.config.gemini_pro_model
                    if any(w in user_message.lower() for w in ("full script", "10 min", "10 minute", "detailed plan"))
                    else self.config.gemini_model
                )
                out = self.gemini.chat(
                    user_message,
                    gemini_tools=gemini_tools,
                    execute_tool=self.registry.execute,
                    model_override=cloud_model,
                )
                if out.get("ok"):
                    return BrainResponse(
                        ok=True,
                        provider="gemini",
                        model=out.get("model", cloud_model),
                        text=out["text"],
                        tool_events=out.get("tool_events", []),
                        pending_actions=out.get("pending_actions", []),
                        fallback_reason=fallback_reason,
                    )
                errors.append(f"Gemini error: {out.get('error')}")
            elif provider == "ollama":
                out = self.ollama.chat(
                    user_message,
                    ollama_tools=ollama_tools,
                    execute_tool=self.registry.execute,
                )
                if out.get("ok"):
                    return BrainResponse(
                        ok=True,
                        provider="ollama",
                        model=out.get("model", self.config.ollama_model),
                        text=out["text"],
                        tool_events=out.get("tool_events", []),
                        pending_actions=out.get("pending_actions", []),
                        fallback_reason=fallback_reason,
                    )
                errors.append(f"Ollama unavailable: {out.get('error')}")

        # Neither cloud nor local LLM succeeded — handle built-in laptop commands directly!
        direct = self._try_direct_command(user_message)
        if direct is not None:
            direct.fallback_reason = "; ".join(errors) if errors else None
            return direct

        setup_msg = (
            "Abhi koi AI brain active nahi hai.\n"
            "• Cloud (Gemini): .env file me GEMINI_API_KEY daalein.\n"
            "• Offline (Ollama): scripts/install_ollama.ps1 chalayein (ya `ollama serve` start karein).\n\n"
            "Tab tak main built-in commands seedhe chala sakta hoon: "
            "'system status', 'screenshot', 'open youtube', 'open notepad', 'list reminders', 'youtube queue'.\n\n"
            f"Details: {'; '.join(errors)}"
        )
        return BrainResponse(
            ok=False,
            provider="none",
            model="none",
            text=setup_msg,
            fallback_reason="; ".join(errors),
        )
