"""Central configuration for Hybrid Jarvis."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent.parent


@dataclass
class JarvisConfig:
    """Runtime settings loaded from .env and environment variables."""

    root: Path = PROJECT_ROOT
    mode: str = "auto"  # auto | gemini | ollama
    gemini_api_key: str = ""
    gemini_model: str = "gemini-helium"
    gemini_pro_model: str = "gemini-4-neon"
    ollama_url: str = "http://127.0.0.1:11434"
    ollama_model: str = "qwen2.5:7b"
    youtube_client_secrets: Path = field(default_factory=lambda: PROJECT_ROOT / "config" / "youtube_client_secret.json")
    youtube_token_path: Path = field(default_factory=lambda: PROJECT_ROOT / "config" / "youtube_token.json")
    youtube_default_privacy: str = "private"
    host: str = "127.0.0.1"
    port: int = 8765
    language: str = "hi-IN"
    enable_local_tts: bool = False
    data_dir: Path = field(default_factory=lambda: PROJECT_ROOT / "data")

    def __post_init__(self) -> None:
        self.mode = self.mode.strip().lower()
        if self.mode not in {"auto", "gemini", "ollama"}:
            self.mode = "auto"
        self.youtube_default_privacy = self.youtube_default_privacy.strip().lower()
        if self.youtube_default_privacy not in {"private", "unlisted", "public"}:
            self.youtube_default_privacy = "private"
        self.data_dir.mkdir(parents=True, exist_ok=True)
        (self.data_dir / "notes").mkdir(parents=True, exist_ok=True)
        (self.data_dir / "screenshots").mkdir(parents=True, exist_ok=True)
        (self.data_dir / "youtube_drafts").mkdir(parents=True, exist_ok=True)
        (self.root / "config").mkdir(parents=True, exist_ok=True)

    @property
    def has_gemini(self) -> bool:
        return bool(self.gemini_api_key and self.gemini_api_key.strip())

    @property
    def has_youtube_secrets(self) -> bool:
        return self.youtube_client_secrets.exists()

    @property
    def has_youtube_token(self) -> bool:
        return self.youtube_token_path.exists()

    def public_summary(self) -> dict:
        """Safe status summary without leaking secrets or API keys."""
        return {
            "mode": self.mode,
            "gemini_configured": self.has_gemini,
            "gemini_model": self.gemini_model,
            "ollama_url": self.ollama_url,
            "ollama_model": self.ollama_model,
            "youtube_secrets_found": self.has_youtube_secrets,
            "youtube_token_found": self.has_youtube_token,
            "youtube_default_privacy": self.youtube_default_privacy,
            "language": self.language,
            "host": self.host,
            "port": self.port,
        }


def _resolve_path(raw: str, root: Path, default_rel: str) -> Path:
    val = (raw or default_rel).strip()
    p = Path(val)
    return p if p.is_absolute() else (root / p)


def _as_bool(raw: str, default: bool = False) -> bool:
    if not raw:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def load_config(env_path: Path | None = None) -> JarvisConfig:
    """Load configuration from .env (if present) and process environment."""
    target_env = env_path or (PROJECT_ROOT / ".env")
    if target_env.exists():
        load_dotenv(target_env, override=False)

    api_key = os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY") or ""
    port_raw = os.getenv("JARVIS_PORT", "8765").strip()
    try:
        port = int(port_raw)
    except ValueError:
        port = 8765

    return JarvisConfig(
        root=PROJECT_ROOT,
        mode=os.getenv("JARVIS_MODE", "auto"),
        gemini_api_key=api_key.strip(),
        gemini_model=os.getenv("GEMINI_MODEL", "gemini-helium").strip() or "gemini-helium",
        gemini_pro_model=os.getenv("GEMINI_PRO_MODEL", "gemini-4-neon").strip() or "gemini-4-neon",
        ollama_url=os.getenv("OLLAMA_URL", "http://127.0.0.1:11434").strip().rstrip("/"),
        ollama_model=os.getenv("OLLAMA_MODEL", "qwen2.5:7b").strip() or "qwen2.5:7b",
        youtube_client_secrets=_resolve_path(
            os.getenv("YOUTUBE_CLIENT_SECRETS", ""),
            PROJECT_ROOT,
            "config/youtube_client_secret.json",
        ),
        youtube_token_path=_resolve_path(
            os.getenv("YOUTUBE_TOKEN_PATH", ""),
            PROJECT_ROOT,
            "config/youtube_token.json",
        ),
        youtube_default_privacy=os.getenv("YOUTUBE_DEFAULT_PRIVACY", "private"),
        host=os.getenv("JARVIS_HOST", "127.0.0.1").strip() or "127.0.0.1",
        port=port,
        language=os.getenv("JARVIS_LANGUAGE", "hi-IN").strip() or "hi-IN",
        enable_local_tts=_as_bool(os.getenv("JARVIS_ENABLE_LOCAL_TTS", "false")),
        data_dir=_resolve_path(os.getenv("JARVIS_DATA_DIR", ""), PROJECT_ROOT, "data"),
    )
