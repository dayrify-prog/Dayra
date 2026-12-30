"""One ad shape for every platform. None means we do not have it."""
from dataclasses import dataclass, field


class Blocked(Exception):
    """The source refused or rate-limited us. Stop; never work around it."""


@dataclass
class Ad:
    platform: str
    ad_id: str
    source_url: str
    advertiser: str | None = None
    advertiser_id: str | None = None
    format: str | None = None            # text | image | video | carousel
    copy: str | None = None
    headline: str | None = None
    cta: str | None = None
    landing_url: str | None = None
    first_shown: str | None = None       # ISO date, as published by the source
    last_shown: str | None = None
    is_active: bool | None = None
    variations: int | None = None
    likes: int | None = None
    ctr_rank: str | None = None
    budget_level: str | None = None
    video_url: str | None = None         # page or embed where the video plays
    text_from: str | None = None         # source | image (read from the picture) | person
    shown_days: int | None = None        # days the ad was really shown, when the source sends it
    added_by: str = "collector"          # collector | person
    media_urls: list = field(default_factory=list)   # files to download
    screenshot: bytes | None = None      # the ad as the source rendered it
    partial: bool = False                # True when the rendering is only a list preview
    raw: dict = field(default_factory=dict)
