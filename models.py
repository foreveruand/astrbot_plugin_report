"""
Data models for astrbot_plugin_report.
Pydantic v2 models for handling webhook messages.
"""

from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

ID = str | int


def resolve_data_type(raw_body: dict) -> str:
    """
    Determine if the raw body is a Report or Vertex type.

    Returns:
        "report" if it contains 'content' field
        "vertex" if it contains 'event' field with 'client'/'torrent'
        "unknown" otherwise
    """
    if "content" in raw_body:
        return "report"
    elif "event" in raw_body and ("client" in raw_body or "torrent" in raw_body):
        return "vertex"
    return "unknown"


class Report(BaseModel):
    """Simple report message model."""

    model_config = ConfigDict(populate_by_name=True)

    token: str | None = Field(None, exclude=True)
    title: str | None = None
    content: str
    send_from: ID | None = None
    send_to: list[ID] | None = None
    send_to_group: list[ID] | None = None

    @model_validator(mode="before")
    @classmethod
    def _aliases(cls, v: dict) -> dict:
        """Handle field aliases: from -> send_from, to -> send_to, to_group -> send_to_group."""
        if v.get("send_from") is None:
            v["send_from"] = v.get("from")
        if v.get("send_to") is None:
            v["send_to"] = v.get("to")
        if v.get("send_to_group") is None:
            v["send_to_group"] = v.get("to_group")
        return v

    @field_validator("send_to", "send_to_group", mode="before")
    @classmethod
    def _validate_list(cls, v: Any) -> list[ID] | None:
        """Convert single value to list."""
        if v is None or isinstance(v, list):
            return v
        return [v]


class Vertex(BaseModel):
    """Vertex event model for RSS/torrent notifications."""

    model_config = ConfigDict(populate_by_name=True)

    rss: dict[str, Any] | None = None
    client: dict[str, Any] = Field(default_factory=dict)
    torrent: dict[str, Any] = Field(default_factory=dict)
    rule: dict[str, Any] | None = None
    note: str | None = None
    event: str = ""
    deleteFile: bool | None = None
    send_from: ID | None = None
    send_to: list[ID] | None = None
    send_to_group: list[ID] | None = None

    @model_validator(mode="before")
    @classmethod
    def _aliases(cls, v: dict) -> dict:
        """Handle field aliases: from -> send_from, to -> send_to, to_group -> send_to_group."""
        if v.get("send_from") is None:
            v["send_from"] = v.get("from")
        if v.get("send_to") is None:
            v["send_to"] = v.get("to")
        if v.get("send_to_group") is None:
            v["send_to_group"] = v.get("to_group")
        return v

    @field_validator("send_to", "send_to_group", mode="before")
    @classmethod
    def _validate_list(cls, v: Any) -> list[ID] | None:
        """Convert single value to list."""
        if v is None or isinstance(v, list):
            return v
        return [v]

    @property
    def title(self) -> str:
        """Generate title based on event type."""
        event_map = {
            "rss.torrent.reject": "RSS种子被拒绝",
            "rss.torrent.accept": "🧮 RSS种子已添加",
            "rss.torrent.add": "🧮 RSS种子已添加",
            "client.torrent.delete": "🗑️ 种子删除",
            "client.torrent.complete": "种子下载完成",
        }
        return event_map.get(self.event, f"Vertex: {self.event}")

    @property
    def content(self) -> str:
        """Generate content based on event type."""
        if self.event == "client.torrent.delete":
            return self._build_delete_content()
        elif self.event.startswith("rss.torrent"):
            return self._build_rss_content()
        else:
            return self._build_generic_content()

    def _build_delete_content(self) -> str:
        """Build delete event message content."""
        from datetime import datetime
        from urllib.parse import urlparse

        torrent = self.torrent
        client = self.client
        rule = self.rule or {}

        # Basic info
        name = torrent.get("name", "N/A")
        size_bytes = torrent.get("size", 0)
        size_gb = size_bytes / (1024**3)

        # Extract tracker domain
        tracker = torrent.get("tracker", "")
        if tracker:
            parsed = urlparse(tracker)
            tracker_domain = parsed.netloc or tracker
        else:
            tracker_domain = "N/A"

        # Time info
        added_time = torrent.get("addedTime", 0)
        completed_time = torrent.get("completedTime", 0)
        now = datetime.now()

        added_dt = datetime.fromtimestamp(added_time) if added_time else None
        completed_dt = (
            datetime.fromtimestamp(completed_time) if completed_time else None
        )

        # Calculate seeding duration
        if completed_time:
            seeding_duration = int(now.timestamp()) - completed_time
            seeding_days = seeding_duration // 86400
            seeding_hours = (seeding_duration % 86400) // 3600
        else:
            seeding_days = 0
            seeding_hours = 0

        # Share ratio
        ratio = torrent.get("ratio", 0)

        # Upload/download stats
        uploaded = torrent.get("uploaded", 0)
        downloaded = torrent.get("downloaded", 0)
        uploaded_gb = uploaded / (1024**3)
        downloaded_gb = downloaded / (1024**3)

        # Client info
        client_alias = client.get("alias", "N/A")

        # Rule info
        rule_alias = rule.get("alias", "N/A")
        delete_file = self.deleteFile

        # Build Markdown content
        content = f"""**种子名称：** `{name}`

**基本信息**
- 📦 大小：`{size_gb:.2f} GB`
- 🌐 Tracker：`{tracker_domain}`
- 📊 分享率：`{ratio:.3f}`

**时间信息**
- ⏰ 添加时间：`{added_dt.strftime("%Y-%m-%d %H:%M:%S") if added_dt else "N/A"}`
- ✅ 完成时间：`{completed_dt.strftime("%Y-%m-%d %H:%M:%S") if completed_dt else "N/A"}`
- 🕐 做种时长：`{seeding_days}天 {seeding_hours}小时`

**传输统计**
- ⬆️ 上传量：`{uploaded_gb:.2f} GB`
- ⬇️ 下载量：`{downloaded_gb:.2f} GB`

**删除信息**
- 🖥️ 客户端：`{client_alias}`
- 📋 规则：`{rule_alias}`
- 🗂️ 删除文件：`{"是" if delete_file else "否"}`
"""
        return content

    def _build_rss_content(self) -> str:
        """Build RSS event message content."""
        if not self.rss or not self.torrent:
            return "RSS 事件信息不完整"

        torrent = self.torrent
        rss = self.rss

        torrent_name = torrent.get("name", "N/A")
        torrent_size = int(torrent.get("size", 0)) / (1024**2)
        torrent_link = torrent.get("link", "N/A")
        rss_alias = rss.get("alias", "N/A")

        content_parts = [
            f"**RSS：** {rss_alias}",
            f"**种子：** `{torrent_name}`",
            f"**大小：** {torrent_size:.2f} MB",
        ]

        if self.note:
            content_parts.append(f"**备注：** {self.note}")

        content_parts.append(f"\n**链接：** {torrent_link}")

        return "\n".join(content_parts)

    def _build_generic_content(self) -> str:
        """Build generic event message content."""
        import json

        return f"**事件：** {self.event}\n\n```json\n{json.dumps(self.torrent, indent=2, ensure_ascii=False)}\n```"
