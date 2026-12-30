"""Interactive terminal CLI for Hybrid Jarvis."""

from __future__ import annotations

import json
import sys

from jarvis.brain import HybridRouter
from jarvis.config import load_config
from jarvis.safety import ConfirmationStore
from jarvis.tools import ToolRegistry
from jarvis.voice import listen_mic_once, speak_offline


def _print_banner(router: HybridRouter) -> None:
    st = router.status()
    gem = f"READY ({st['gemini_model']})" if st["gemini_configured"] else "NO API KEY"
    oll = f"READY ({st['ollama_selected_model']})" if st["ollama_running"] else "OFFLINE"
    yt = "READY" if (st["youtube_secrets_found"] or st["youtube_token_found"]) else "DRAFT-ONLY"
    print("=" * 62)
    print("  J.A.R.V.I.S. — Hybrid Windows & YouTube AI Agent")
    print(f"  Mode: {st['mode'].upper()} | Gemini: {gem} | Ollama: {oll} | YouTube: {yt}")
    print("  Commands: /mode auto|gemini|ollama  /status  /voice  /queue")
    print("            /reminders  /pending  /approve <id>  /reject <id>  /tts  /quit")
    print("=" * 62)


def main() -> int:
    config = load_config()
    confirmations = ConfirmationStore()
    registry = ToolRegistry(config, confirmations)
    router = HybridRouter(config, registry)
    tts_on = config.enable_local_tts

    _print_banner(router)

    while True:
        try:
            user_text = input("\nYou > ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nJarvis shutting down.")
            return 0

        if not user_text:
            continue

        if user_text in {"/quit", "/exit", "quit", "exit"}:
            print("Alvida! Jarvis band ho raha hai.")
            return 0

        if user_text == "/help":
            _print_banner(router)
            continue

        if user_text == "/status":
            print(json.dumps({"brain": router.status(), "laptop": registry.execute("system_status", {})}, indent=2))
            continue

        if user_text.startswith("/mode "):
            new_mode = user_text.split(None, 1)[1].strip()
            try:
                router.set_mode(new_mode)
                print(f"Mode switched to: {router.mode.upper()}")
            except ValueError as exc:
                print(f"Error: {exc}")
            continue

        if user_text == "/reset":
            router.reset_memory()
            print("Conversation memory cleared.")
            continue

        if user_text == "/tts":
            tts_on = not tts_on
            print(f"Offline Windows TTS: {'ON' if tts_on else 'OFF'}")
            continue

        if user_text == "/tools":
            for t in registry.list_tools():
                flag = " [CONFIRM]" if t["requires_confirmation"] else ""
                print(f"  - {t['name']}{flag}: {t['description']}")
            continue

        if user_text == "/queue":
            print(json.dumps(registry.execute("list_youtube_queue", {}), indent=2, ensure_ascii=False))
            continue

        if user_text == "/reminders":
            print(json.dumps(registry.execute("list_reminders", {}), indent=2, ensure_ascii=False))
            continue

        if user_text == "/pending":
            pending = confirmations.list_pending()
            if not pending:
                print("No pending actions.")
            for a in pending:
                print(f"  [{a['id']}] ({a['risk_level']}) {a['summary']}")
            continue

        if user_text.startswith("/approve "):
            aid = user_text.split(None, 1)[1].strip()
            res = confirmations.resolve(aid, True, registry.execute_approved)
            print(json.dumps(res, indent=2, ensure_ascii=False))
            continue

        if user_text.startswith("/reject "):
            aid = user_text.split(None, 1)[1].strip()
            res = confirmations.resolve(aid, False, registry.execute_approved)
            print(json.dumps(res, indent=2, ensure_ascii=False))
            continue

        if user_text == "/voice":
            print(f"Listening ({config.language})...")
            heard = listen_mic_once(language=config.language)
            if not heard.get("ok"):
                print(f"Mic error: {heard.get('error')}")
                continue
            user_text = heard["text"]
            print(f"Heard > {user_text}")

        reply = router.chat(user_text)
        print(f"\nJARVIS [{reply.provider}:{reply.model}] > {reply.text}")
        if reply.fallback_reason:
            print(f"  (note: fallback used — {reply.fallback_reason})")
        for act in reply.pending_actions:
            print(f"\n  [APPROVAL REQUIRED] id={act['id']} risk={act['risk_level']}")
            print(f"    {act['summary']}")
            print(f"    Type '/approve {act['id']}' or '/reject {act['id']}'")
        if tts_on and reply.ok:
            speak_offline(reply.text)


if __name__ == "__main__":
    sys.exit(main())
