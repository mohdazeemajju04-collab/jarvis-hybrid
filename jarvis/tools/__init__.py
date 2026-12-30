"""Unified ToolRegistry exporting schemas for both Gemini Interactions API and Ollama."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable

from jarvis.config import JarvisConfig
from jarvis.safety import ConfirmationStore
from jarvis.tools.scheduler_tools import SchedulerTools
from jarvis.tools.system_tools import SystemTools
from jarvis.tools.youtube_tools import YouTubeTools


@dataclass
class ToolSpec:
    name: str
    description: str
    parameters: dict[str, Any]
    handler: Callable[..., dict[str, Any]]
    requires_confirmation: bool = False
    risk_level: str = "low"


class ToolRegistry:
    """Single source of truth for all Jarvis tools and safety confirmations."""

    def __init__(self, config: JarvisConfig, confirmations: ConfirmationStore | None = None) -> None:
        self.config = config
        self.confirmations = confirmations or ConfirmationStore()
        self.system = SystemTools(config)
        self.scheduler = SchedulerTools(config)
        self.youtube = YouTubeTools(config, self.scheduler)
        self._tools: dict[str, ToolSpec] = {}
        self._register_defaults()

    def register(self, spec: ToolSpec) -> None:
        self._tools[spec.name] = spec

    def list_tools(self) -> list[dict[str, Any]]:
        return [
            {
                "name": t.name,
                "description": t.description,
                "requires_confirmation": t.requires_confirmation,
                "risk_level": t.risk_level,
            }
            for t in self._tools.values()
        ]

    def gemini_schemas(self) -> list[dict[str, Any]]:
        return [
            {
                "type": "function",
                "name": t.name,
                "description": t.description,
                "parameters": t.parameters,
            }
            for t in self._tools.values()
        ]

    def ollama_schemas(self) -> list[dict[str, Any]]:
        return [
            {
                "type": "function",
                "function": {
                    "name": t.name,
                    "description": t.description,
                    "parameters": t.parameters,
                },
            }
            for t in self._tools.values()
        ]

    def _summarize(self, name: str, args: dict[str, Any]) -> str:
        if name == "run_powershell":
            return f"Run PowerShell command: {args.get('command', '')}"
        if name == "delete_file":
            return f"Delete file: {args.get('path', '')}"
        if name == "lock_screen":
            return "Lock Windows screen"
        if name == "yt_upload_video":
            privacy = args.get("privacy_status") or self.config.youtube_default_privacy
            return (
                f"Upload YouTube video '{args.get('title', '')}' "
                f"from {args.get('video_path', '')} (privacy={privacy})"
            )
        return f"Execute {name} with {args}"

    def execute(self, name: str, arguments: dict[str, Any] | None = None) -> dict[str, Any]:
        spec = self._tools.get(name)
        if spec is None:
            return {"ok": False, "error": f"Unknown tool: {name}"}
        args = dict(arguments or {})
        if spec.requires_confirmation:
            action = self.confirmations.request_approval(
                tool_name=name,
                arguments=args,
                summary=self._summarize(name, args),
                risk_level=spec.risk_level,
            )
            return {
                "ok": False,
                "pending_confirmation": True,
                "message": f"Confirmation required before executing {name}. Action ID: {action.id}",
                "action": action.to_dict(),
            }
        try:
            return spec.handler(**args)
        except TypeError as exc:
            return {"ok": False, "error": f"Invalid arguments for {name}: {exc}"}
        except Exception as exc:
            return {"ok": False, "error": f"Tool {name} failed: {exc}"}

    def execute_approved(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        """Runs a confirmed tool directly. Only called by ConfirmationStore.resolve()."""
        spec = self._tools.get(name)
        if spec is None:
            return {"ok": False, "error": f"Unknown tool: {name}"}
        try:
            return spec.handler(**dict(arguments or {}))
        except Exception as exc:
            return {"ok": False, "error": f"Approved tool {name} failed: {exc}"}

    def _register_defaults(self) -> None:
        empty_schema = {"type": "object", "properties": {}, "required": []}

        # --- Windows Laptop Control ---
        self.register(
            ToolSpec(
                name="system_status",
                description="Get laptop CPU, RAM, disk space, and battery status.",
                parameters=empty_schema,
                handler=self.system.system_status,
            )
        )
        self.register(
            ToolSpec(
                name="open_app",
                description="Open a Windows desktop app (e.g. notepad, calculator, chrome, edge, explorer, vscode, obs, capcut, settings, task manager).",
                parameters={
                    "type": "object",
                    "properties": {"app_name": {"type": "string", "description": "App name to launch"}},
                    "required": ["app_name"],
                },
                handler=self.system.open_app,
            )
        )
        self.register(
            ToolSpec(
                name="open_website",
                description="Open a website URL in the default browser (e.g. youtube.com, studio.youtube.com, google.com).",
                parameters={
                    "type": "object",
                    "properties": {"url": {"type": "string", "description": "Full or domain URL to open"}},
                    "required": ["url"],
                },
                handler=self.system.open_website,
            )
        )
        self.register(
            ToolSpec(
                name="list_directory",
                description="List files and folders in a directory (defaults to user home folder).",
                parameters={
                    "type": "object",
                    "properties": {"path": {"type": "string", "description": "Directory path"}},
                    "required": [],
                },
                handler=self.system.list_directory,
            )
        )
        self.register(
            ToolSpec(
                name="search_files",
                description="Search files by name inside Desktop, Documents, Downloads, Videos, or a specified folder.",
                parameters={
                    "type": "object",
                    "properties": {
                        "query": {"type": "string", "description": "Partial filename to search for"},
                        "root_dir": {"type": "string", "description": "Optional starting folder"},
                        "max_results": {"type": "integer", "description": "Maximum matches (1-50)"},
                    },
                    "required": ["query"],
                },
                handler=self.system.search_files,
            )
        )
        self.register(
            ToolSpec(
                name="read_text_file",
                description="Read contents of a local text or markdown file.",
                parameters={
                    "type": "object",
                    "properties": {
                        "path": {"type": "string", "description": "Absolute or home-relative file path"},
                        "max_chars": {"type": "integer", "description": "Max characters to read"},
                    },
                    "required": ["path"],
                },
                handler=self.system.read_text_file,
            )
        )
        self.register(
            ToolSpec(
                name="write_note",
                description="Save a local text/markdown note inside Jarvis data/notes.",
                parameters={
                    "type": "object",
                    "properties": {
                        "title": {"type": "string", "description": "Note filename/title"},
                        "content": {"type": "string", "description": "Markdown or plain text content"},
                    },
                    "required": ["title", "content"],
                },
                handler=self.system.write_note,
            )
        )
        self.register(
            ToolSpec(
                name="take_screenshot",
                description="Capture a screenshot of the laptop screen and save it to data/screenshots.",
                parameters={
                    "type": "object",
                    "properties": {"label": {"type": "string", "description": "Optional short label"}},
                    "required": [],
                },
                handler=self.system.take_screenshot,
            )
        )
        self.register(
            ToolSpec(
                name="control_volume",
                description="Adjust Windows master volume: up, down, or mute.",
                parameters={
                    "type": "object",
                    "properties": {
                        "action": {"type": "string", "enum": ["up", "down", "mute"]},
                        "steps": {"type": "integer", "description": "Number of key presses (1-25)"},
                    },
                    "required": ["action"],
                },
                handler=self.system.control_volume,
            )
        )
        self.register(
            ToolSpec(
                name="delete_file",
                description="Delete a single local file. ALWAYS requires explicit user confirmation.",
                parameters={
                    "type": "object",
                    "properties": {"path": {"type": "string", "description": "File path to delete"}},
                    "required": ["path"],
                },
                handler=self.system.delete_file,
                requires_confirmation=True,
                risk_level="high",
            )
        )
        self.register(
            ToolSpec(
                name="lock_screen",
                description="Lock the Windows laptop screen. ALWAYS requires explicit user confirmation.",
                parameters=empty_schema,
                handler=self.system.lock_screen,
                requires_confirmation=True,
                risk_level="medium",
            )
        )
        self.register(
            ToolSpec(
                name="run_powershell",
                description="Run a PowerShell command on Windows. ALWAYS requires explicit user confirmation.",
                parameters={
                    "type": "object",
                    "properties": {"command": {"type": "string", "description": "Exact PowerShell command"}},
                    "required": ["command"],
                },
                handler=self.system.run_powershell,
                requires_confirmation=True,
                risk_level="high",
            )
        )

        # --- Reminders & Queue ---
        self.register(
            ToolSpec(
                name="add_reminder",
                description="Save a local reminder for the user.",
                parameters={
                    "type": "object",
                    "properties": {
                        "text": {"type": "string", "description": "Reminder message"},
                        "due": {"type": "string", "description": "Optional time/date label"},
                    },
                    "required": ["text"],
                },
                handler=self.scheduler.add_reminder,
            )
        )
        self.register(
            ToolSpec(
                name="list_reminders",
                description="List saved reminders.",
                parameters={
                    "type": "object",
                    "properties": {"include_done": {"type": "boolean", "description": "Include completed reminders"}},
                    "required": [],
                },
                handler=self.scheduler.list_reminders,
            )
        )
        self.register(
            ToolSpec(
                name="complete_reminder",
                description="Mark a saved reminder as completed.",
                parameters={
                    "type": "object",
                    "properties": {"reminder_id": {"type": "string", "description": "Reminder ID"}},
                    "required": ["reminder_id"],
                },
                handler=self.scheduler.complete_reminder,
            )
        )
        self.register(
            ToolSpec(
                name="list_youtube_queue",
                description="List all queued local YouTube video drafts and scheduled items.",
                parameters=empty_schema,
                handler=self.scheduler.list_youtube_queue,
            )
        )

        # --- YouTube Studio & Data API ---
        self.register(
            ToolSpec(
                name="yt_create_video_draft",
                description="Create and save a complete YouTube video draft (title, description, tags, script, thumbnail prompt, optional schedule) locally and add it to the upload queue. Works offline.",
                parameters={
                    "type": "object",
                    "properties": {
                        "title": {"type": "string", "description": "Video title"},
                        "description": {"type": "string", "description": "SEO video description"},
                        "tags": {"type": "array", "items": {"type": "string"}, "description": "List of SEO tags"},
                        "script": {"type": "string", "description": "Video script or outline"},
                        "thumbnail_prompt": {"type": "string", "description": "Thumbnail art direction prompt"},
                        "scheduled_for": {"type": "string", "description": "Optional target date/time"},
                        "video_file": {"type": "string", "description": "Optional path to local MP4 video file"},
                    },
                    "required": ["title", "description"],
                },
                handler=self.youtube.yt_create_video_draft,
            )
        )
        self.register(
            ToolSpec(
                name="yt_channel_info",
                description="Fetch connected YouTube channel statistics (subscribers, views, video count) via YouTube Data API v3.",
                parameters=empty_schema,
                handler=self.youtube.yt_channel_info,
            )
        )
        self.register(
            ToolSpec(
                name="yt_list_videos",
                description="List recent videos from the user's YouTube channel.",
                parameters={
                    "type": "object",
                    "properties": {"max_results": {"type": "integer", "description": "Number of videos (1-25)"}},
                    "required": [],
                },
                handler=self.youtube.yt_list_videos,
            )
        )
        self.register(
            ToolSpec(
                name="yt_search_videos",
                description="Search YouTube videos for topic/competitor research.",
                parameters={
                    "type": "object",
                    "properties": {
                        "query": {"type": "string", "description": "Search query"},
                        "max_results": {"type": "integer", "description": "Max results (1-15)"},
                    },
                    "required": ["query"],
                },
                handler=self.youtube.yt_search_videos,
            )
        )
        self.register(
            ToolSpec(
                name="yt_upload_video",
                description="Upload a local video file to the user's YouTube channel (defaults to private, supports scheduled publish_at RFC 3339 timestamp). ALWAYS requires explicit user confirmation.",
                parameters={
                    "type": "object",
                    "properties": {
                        "video_path": {"type": "string", "description": "Path to local video file"},
                        "title": {"type": "string", "description": "Video title (max 100 chars)"},
                        "description": {"type": "string", "description": "Video description"},
                        "tags": {"type": "array", "items": {"type": "string"}, "description": "List of tags"},
                        "privacy_status": {"type": "string", "enum": ["private", "unlisted", "public"]},
                        "category_id": {"type": "string", "description": "YouTube category ID (default 22)"},
                        "publish_at": {"type": "string", "description": "Optional RFC 3339 UTC timestamp for scheduled publish"},
                    },
                    "required": ["video_path", "title"],
                },
                handler=self.youtube.yt_upload_video,
                requires_confirmation=True,
                risk_level="high",
            )
        )
