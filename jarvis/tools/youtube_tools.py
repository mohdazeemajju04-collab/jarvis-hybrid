"""YouTube Studio & Data API v3 automation tools (with safe draft-first defaults)."""

from __future__ import annotations

import datetime as dt
import json
import re
from pathlib import Path
from typing import Any

from jarvis.config import JarvisConfig
from jarvis.tools.scheduler_tools import SchedulerTools

YOUTUBE_SCOPES = [
    "https://www.googleapis.com/auth/youtube.readonly",
    "https://www.googleapis.com/auth/youtube.upload",
    "https://www.googleapis.com/auth/youtube.force-ssl",
]


def _slug(text: str) -> str:
    return re.sub(r"[^a-zA-Z0-9]+", "-", text.strip().lower()).strip("-")[:48] or "video-draft"


class YouTubeTools:
    """Manages local YouTube content drafts and optional YouTube Data API v3 calls."""

    def __init__(self, config: JarvisConfig, scheduler: SchedulerTools) -> None:
        self.config = config
        self.scheduler = scheduler

    def _build_service(self) -> tuple[Any | None, str | None]:
        if not self.config.has_youtube_secrets and not self.config.has_youtube_token:
            return (
                None,
                (
                    "YouTube OAuth client secret not found. "
                    f"Download Desktop OAuth JSON from Google Cloud Console and save to: "
                    f"{self.config.youtube_client_secrets}"
                ),
            )
        try:
            from google.auth.transport.requests import Request
            from google.oauth2.credentials import Credentials
            from google_auth_oauthlib.flow import InstalledAppFlow
            from googleapiclient.discovery import build
        except ImportError as exc:
            return (
                None,
                f"YouTube SDK packages missing ({exc}). Install google-api-python-client google-auth-oauthlib.",
            )

        creds = None
        token_path = self.config.youtube_token_path
        if token_path.exists():
            creds = Credentials.from_authorized_user_file(str(token_path), YOUTUBE_SCOPES)

        if not creds or not creds.valid:
            if creds and creds.expired and creds.refresh_token:
                creds.refresh(Request())
            else:
                if not self.config.has_youtube_secrets:
                    return None, f"Missing OAuth client secrets file: {self.config.youtube_client_secrets}"
                flow = InstalledAppFlow.from_client_secrets_file(
                    str(self.config.youtube_client_secrets), YOUTUBE_SCOPES
                )
                creds = flow.run_local_server(port=0)
            token_path.parent.mkdir(parents=True, exist_ok=True)
            token_path.write_text(creds.to_json(), encoding="utf-8")

        service = build("youtube", "v3", credentials=creds)
        return service, None

    def yt_create_video_draft(
        self,
        title: str,
        description: str,
        tags: list[str] | str = "",
        script: str = "",
        thumbnail_prompt: str = "",
        scheduled_for: str = "",
        video_file: str = "",
    ) -> dict[str, Any]:
        """Creates a local YouTube production draft & queues it (works 100% offline!)."""
        if isinstance(tags, str):
            tag_list = [t.strip() for t in tags.split(",") if t.strip()]
        else:
            tag_list = [str(t).strip() for t in (tags or []) if str(t).strip()]

        stamp = dt.datetime.now().strftime("%Y%m%d_%H%M%S")
        base = f"{stamp}_{_slug(title)}"
        draft_dir = self.config.data_dir / "youtube_drafts"
        json_path = draft_dir / f"{base}.json"
        md_path = draft_dir / f"{base}.md"

        payload = {
            "title": title.strip(),
            "description": description.strip(),
            "tags": tag_list,
            "script": script.strip(),
            "thumbnail_prompt": thumbnail_prompt.strip(),
            "scheduled_for": scheduled_for.strip(),
            "video_file": video_file.strip(),
            "privacy_default": self.config.youtube_default_privacy,
            "created_at": dt.datetime.now().isoformat(timespec="seconds"),
        }
        json_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")

        md_lines = [
            f"# {payload['title']}",
            "",
            f"- **Scheduled For:** {payload['scheduled_for'] or 'Not set'}",
            f"- **Privacy Default:** {payload['privacy_default']}",
            f"- **Video File:** {payload['video_file'] or 'Pending'}",
            f"- **Tags:** {', '.join(tag_list) or 'None'}",
            "",
            "## Description",
            payload["description"] or "(empty)",
            "",
            "## Thumbnail Prompt",
            payload["thumbnail_prompt"] or "(none)",
            "",
            "## Script / Outline",
            payload["script"] or "(none)",
            "",
        ]
        md_path.write_text("\n".join(md_lines), encoding="utf-8")

        queued = self.scheduler.queue_youtube_draft(
            title=payload["title"],
            status="ready_to_upload" if payload["video_file"] else "draft",
            scheduled_for=payload["scheduled_for"],
            draft_file=str(md_path),
            video_file=payload["video_file"],
        )
        return {
            "ok": True,
            "draft_json": str(json_path),
            "draft_markdown": str(md_path),
            "queue_item": queued.get("item"),
            "message": f"YouTube draft saved and queued: {payload['title']}",
        }

    def yt_channel_info(self) -> dict[str, Any]:
        service, err = self._build_service()
        if err or service is None:
            return {"ok": False, "error": err or "YouTube service unavailable"}
        try:
            resp = service.channels().list(part="snippet,statistics,contentDetails", mine=True).execute()
            items = resp.get("items", [])
            if not items:
                return {"ok": False, "error": "No YouTube channel found for the authorized Google account."}
            ch = items[0]
            stats = ch.get("statistics", {})
            snippet = ch.get("snippet", {})
            return {
                "ok": True,
                "channel_id": ch.get("id"),
                "title": snippet.get("title"),
                "custom_url": snippet.get("customUrl"),
                "subscribers": stats.get("subscriberCount"),
                "views": stats.get("viewCount"),
                "videos": stats.get("videoCount"),
                "uploads_playlist": ch.get("contentDetails", {}).get("relatedPlaylists", {}).get("uploads"),
            }
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def yt_list_videos(self, max_results: int = 10) -> dict[str, Any]:
        ch = self.yt_channel_info()
        if not ch.get("ok"):
            return ch
        uploads_id = ch.get("uploads_playlist")
        if not uploads_id:
            return {"ok": False, "error": "Uploads playlist ID not found."}
        service, err = self._build_service()
        if err or service is None:
            return {"ok": False, "error": err}
        try:
            limit = max(1, min(int(max_results or 10), 25))
            resp = (
                service.playlistItems()
                .list(part="snippet,contentDetails,status", playlistId=uploads_id, maxResults=limit)
                .execute()
            )
            videos = []
            for item in resp.get("items", []):
                sn = item.get("snippet", {})
                videos.append(
                    {
                        "video_id": item.get("contentDetails", {}).get("videoId"),
                        "title": sn.get("title"),
                        "published_at": sn.get("publishedAt"),
                        "privacy": item.get("status", {}).get("privacyStatus"),
                        "url": f"https://youtu.be/{item.get('contentDetails', {}).get('videoId')}",
                    }
                )
            return {"ok": True, "channel": ch.get("title"), "videos": videos, "count": len(videos)}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def yt_search_videos(self, query: str, max_results: int = 5) -> dict[str, Any]:
        if not query.strip():
            return {"ok": False, "error": "query cannot be empty."}
        service, err = self._build_service()
        if err or service is None:
            return {"ok": False, "error": err}
        try:
            limit = max(1, min(int(max_results or 5), 15))
            resp = (
                service.search()
                .list(part="snippet", q=query.strip(), type="video", maxResults=limit)
                .execute()
            )
            results = []
            for item in resp.get("items", []):
                vid = item.get("id", {}).get("videoId")
                sn = item.get("snippet", {})
                results.append(
                    {
                        "video_id": vid,
                        "title": sn.get("title"),
                        "channel": sn.get("channelTitle"),
                        "published_at": sn.get("publishedAt"),
                        "url": f"https://youtu.be/{vid}" if vid else "",
                    }
                )
            return {"ok": True, "query": query, "results": results}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def yt_upload_video(
        self,
        video_path: str,
        title: str,
        description: str = "",
        tags: list[str] | str = "",
        privacy_status: str = "",
        category_id: str = "22",
        publish_at: str = "",
    ) -> dict[str, Any]:
        """Sensitive action: executed ONLY after explicit user confirmation."""
        path = Path(video_path).expanduser()
        if not path.exists() or not path.is_file():
            return {"ok": False, "error": f"Video file not found: {path}"}

        service, err = self._build_service()
        if err or service is None:
            return {"ok": False, "error": err}

        if isinstance(tags, str):
            tag_list = [t.strip() for t in tags.split(",") if t.strip()]
        else:
            tag_list = [str(t).strip() for t in (tags or []) if str(t).strip()]

        privacy = (privacy_status or self.config.youtube_default_privacy or "private").strip().lower()
        if privacy not in {"private", "unlisted", "public"}:
            privacy = "private"

        status_body: dict[str, Any] = {"privacyStatus": privacy}
        if publish_at.strip():
            # YouTube API requires privacyStatus='private' when publishAt is specified.
            status_body["privacyStatus"] = "private"
            status_body["publishAt"] = publish_at.strip()

        body = {
            "snippet": {
                "title": title.strip()[:100],
                "description": description.strip()[:5000],
                "tags": tag_list[:30],
                "categoryId": str(category_id or "22"),
            },
            "status": status_body,
        }

        try:
            from googleapiclient.http import MediaFileUpload

            media = MediaFileUpload(str(path), chunksize=-1, resumable=True)
            req = service.videos().insert(part="snippet,status", body=body, media_body=media)
            response = None
            while response is None:
                _, response = req.next_chunk()
            vid = response.get("id")
            return {
                "ok": True,
                "video_id": vid,
                "url": f"https://youtu.be/{vid}" if vid else "",
                "privacy": status_body["privacyStatus"],
                "publish_at": status_body.get("publishAt"),
            }
        except Exception as exc:
            return {"ok": False, "error": str(exc)}
