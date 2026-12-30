"""Unit and integration tests for Hybrid Jarvis."""

from __future__ import annotations

import json
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import requests

from jarvis.brain.gemini_client import GeminiBrain
from jarvis.brain.ollama_client import OllamaBrain
from jarvis.brain.router import HybridRouter
from jarvis.config import JarvisConfig
from jarvis.safety import ConfirmationStore
from jarvis.server import create_server
from jarvis.tools import ToolRegistry


def _make_config(tmp_dir: str, **overrides) -> JarvisConfig:
    root = Path(tmp_dir)
    kwargs = dict(
        root=root,
        data_dir=root / "data",
        youtube_client_secrets=root / "config" / "youtube_client_secret.json",
        youtube_token_path=root / "config" / "youtube_token.json",
        host="127.0.0.1",
        port=0,
    )
    kwargs.update(overrides)
    return JarvisConfig(**kwargs)


class JarvisCoreTests(unittest.TestCase):
    def test_config_sanitizes_invalid_mode_and_hides_api_key(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = _make_config(tmp, mode="INVALID", gemini_api_key="secret-test-key", youtube_default_privacy="bad")
            self.assertEqual(cfg.mode, "auto")
            self.assertEqual(cfg.youtube_default_privacy, "private")
            self.assertTrue(cfg.has_gemini)
            summary = cfg.public_summary()
            self.assertTrue(summary["gemini_configured"])
            self.assertNotIn("secret-test-key", json.dumps(summary))

    def test_tool_schemas_exported_for_gemini_and_ollama(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            reg = ToolRegistry(_make_config(tmp))
            g = reg.gemini_schemas()
            o = reg.ollama_schemas()
            self.assertEqual(len(g), len(o))
            self.assertGreaterEqual(len(g), 18)
            self.assertEqual(g[0]["type"], "function")
            self.assertIn("name", g[0])
            self.assertEqual(o[0]["type"], "function")
            self.assertIn("function", o[0])

    def test_sensitive_actions_require_confirmation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = _make_config(tmp)
            target = cfg.data_dir / "temp.txt"
            target.write_text("keep me", encoding="utf-8")
            store = ConfirmationStore()
            reg = ToolRegistry(cfg, store)

            # Attempting delete_file via execute MUST NOT delete the file immediately.
            res = reg.execute("delete_file", {"path": str(target)})
            self.assertTrue(res["pending_confirmation"])
            self.assertTrue(target.exists())
            aid = res["action"]["id"]

            # Rejecting keeps the file intact.
            rej = store.resolve(aid, False, reg.execute_approved)
            self.assertTrue(rej["ok"])
            self.assertEqual(rej["action"]["status"], "rejected")
            self.assertTrue(target.exists())

            # Queuing again and approving executes delete_file.
            res2 = reg.execute("delete_file", {"path": str(target)})
            app = store.resolve(res2["action"]["id"], True, reg.execute_approved)
            self.assertTrue(app["ok"])
            self.assertEqual(app["action"]["status"], "executed")
            self.assertFalse(target.exists())

            # yt_upload_video also requires confirmation.
            yt_res = reg.execute("yt_upload_video", {"video_path": "fake.mp4", "title": "Test"})
            self.assertTrue(yt_res["pending_confirmation"])
            self.assertIn("privacy=private", yt_res["action"]["summary"])

    def test_reminders_notes_and_youtube_draft_queue(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            reg = ToolRegistry(_make_config(tmp))
            note = reg.execute("write_note", {"title": "My Video Ideas", "content": "Idea 1"})
            self.assertTrue(note["ok"])
            self.assertTrue(Path(note["path"]).exists())

            rem = reg.execute("add_reminder", {"text": "Record intro", "due": "2026-12-31"})
            self.assertTrue(rem["ok"])
            rid = rem["reminder"]["id"]
            self.assertEqual(reg.execute("list_reminders", {})["count"], 1)
            self.assertTrue(reg.execute("complete_reminder", {"reminder_id": rid})["ok"])
            self.assertEqual(reg.execute("list_reminders", {})["count"], 0)

            draft = reg.execute(
                "yt_create_video_draft",
                {
                    "title": "Top 5 AI Tools 2027",
                    "description": "Best AI tools review",
                    "tags": ["ai", "tech"],
                    "script": "Hook -> Demo -> Outro",
                    "scheduled_for": "2027-01-01 18:00",
                },
            )
            self.assertTrue(draft["ok"])
            self.assertTrue(Path(draft["draft_json"]).exists())
            self.assertTrue(Path(draft["draft_markdown"]).exists())
            queue = reg.execute("list_youtube_queue", {})
            self.assertEqual(queue["count"], 1)
            self.assertEqual(queue["queue"][0]["title"], "Top 5 AI Tools 2027")

    def test_gemini_interactions_tool_calling_loop(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = _make_config(tmp, gemini_api_key="fake-key")
            reg = ToolRegistry(cfg)
            brain = GeminiBrain(cfg)

            mock_client = MagicMock()
            step_call = SimpleNamespace(type="function_call", id="call_1", name="add_reminder", arguments={"text": "Edit video"})
            first_resp = SimpleNamespace(id="int_1", steps=[step_call], output_text="")
            second_resp = SimpleNamespace(id="int_2", steps=[], output_text="Reminder add kar diya hai!")
            mock_client.interactions.create.side_effect = [first_resp, second_resp]

            brain._client = mock_client
            out = brain.chat("remind me to edit video", reg.gemini_schemas(), reg.execute)
            self.assertTrue(out["ok"])
            self.assertEqual(out["text"], "Reminder add kar diya hai!")
            self.assertEqual(mock_client.interactions.create.call_count, 2)
            # Second call must pass function_result with matching call_id and previous_interaction_id.
            second_kwargs = mock_client.interactions.create.call_args_list[1].kwargs
            self.assertEqual(second_kwargs["previous_interaction_id"], "int_1")
            self.assertEqual(second_kwargs["input"][0]["type"], "function_result")
            self.assertEqual(second_kwargs["input"][0]["call_id"], "call_1")
            self.assertEqual(reg.execute("list_reminders", {})["count"], 1)

    def test_ollama_offline_tool_calling_loop(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = _make_config(tmp)
            reg = ToolRegistry(cfg)
            brain = OllamaBrain(cfg)

            tags_resp = MagicMock(status_code=200)
            tags_resp.json.return_value = {"models": [{"name": "qwen2.5:7b"}]}
            tags_resp.raise_for_status.return_value = None

            chat_1 = MagicMock(status_code=200)
            chat_1.raise_for_status.return_value = None
            chat_1.json.return_value = {
                "message": {
                    "role": "assistant",
                    "content": "",
                    "tool_calls": [
                        {"function": {"name": "add_reminder", "arguments": {"text": "Upload thumbnail"}}}
                    ],
                }
            }
            chat_2 = MagicMock(status_code=200)
            chat_2.raise_for_status.return_value = None
            chat_2.json.return_value = {"message": {"role": "assistant", "content": "Offline reminder saved!"}}

            with patch.object(brain._session, "get", return_value=tags_resp), patch.object(
                brain._session, "post", side_effect=[chat_1, chat_2]
            ):
                out = brain.chat("offline reminder", reg.ollama_schemas(), reg.execute)

            self.assertTrue(out["ok"])
            self.assertEqual(out["provider"], "ollama")
            self.assertEqual(out["text"], "Offline reminder saved!")
            self.assertEqual(reg.execute("list_reminders", {})["count"], 1)

    def test_router_fallback_to_direct_command_when_no_brains(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = _make_config(tmp)
            reg = ToolRegistry(cfg)
            router = HybridRouter(cfg, reg)
            with patch.object(router.ollama, "list_models", return_value=[]):
                reply = router.chat("system status")
                self.assertTrue(reply.ok)
                self.assertEqual(reply.provider, "local-direct")
                self.assertIn("Disk Free", reply.text)

    def test_http_hud_server_endpoints(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = _make_config(tmp)
            server, app = create_server(cfg)
            port = server.server_address[1]
            t = threading.Thread(target=server.serve_forever, daemon=True)
            t.start()
            try:
                base = f"http://127.0.0.1:{port}"
                session = requests.Session()
                session.trust_env = False
                html_resp = session.get(base + "/", timeout=5)
                self.assertEqual(html_resp.status_code, 200)
                self.assertIn("J.A.R.V.I.S.", html_resp.text)

                with patch.object(app.router.ollama, "list_models", return_value=[]):
                    st = session.get(base + "/api/status", timeout=5).json()
                    self.assertTrue(st["ok"])

                    m = session.post(base + "/api/mode", json={"mode": "ollama"}, timeout=5).json()
                    self.assertTrue(m["ok"])
                    self.assertEqual(m["mode"], "ollama")

                    chat = session.post(base + "/api/chat", json={"message": "system status"}, timeout=5).json()
                    self.assertTrue(chat["ok"])
                    self.assertEqual(chat["provider"], "local-direct")

                draft = session.post(
                    base + "/api/draft",
                    json={"title": "HUD Test Video", "description": "Testing draft API", "tags": ["test"]},
                    timeout=5,
                ).json()
                self.assertTrue(draft["ok"])
                self.assertEqual(len(draft["youtube_queue"]), 1)

                # Quick lock_screen must queue confirmation, never lock the screen.
                lk = session.post(base + "/api/quick", json={"action": "lock_screen"}, timeout=5).json()
                self.assertTrue(lk["pending_confirmation"])
                self.assertEqual(len(lk["pending_actions"]), 1)
                rej = session.post(
                    base + "/api/confirm",
                    json={"action_id": lk["pending_actions"][0]["id"], "approve": False},
                    timeout=5,
                ).json()
                self.assertTrue(rej["ok"])
                self.assertEqual(len(rej["pending_actions"]), 0)
            finally:
                server.shutdown()
                server.server_close()


if __name__ == "__main__":
    unittest.main()
