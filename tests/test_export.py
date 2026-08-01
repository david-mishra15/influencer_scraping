from models.creator import GrowthTrend
from services.export import CsvExportService


class CreatorStub:
    title = "Tech India"
    channel_url = "https://www.youtube.com/channel/UC123"
    subscriber_count = 12000
    video_count = 90
    view_count = 500000
    keyword = "tech"
    description = "Tech reviews. Contact: hello@techindia.example"
    contact_email = "hello@techindia.example"
    website_url = "https://techindia.example"
    instagram_url = "https://www.instagram.com/techindia/"
    facebook_url = None
    linkedin_url = None
    twitter_url = None
    telegram_url = None
    published_at = "2024-01-01T00:00:00Z"
    thumbnail = "https://img.example/thumb.jpg"
    lead_score = 72
    engagement_rate = 4.35
    avg_views = 52000
    growth_trend = GrowthTrend.GROWING
    last_upload_date = "2026-07-10T00:00:00Z"
    uploads_last_90_days = 12


def test_csv_export_uses_youtube_columns() -> None:
    content = CsvExportService().export([CreatorStub()])

    assert content.splitlines()[0] == (
        "Title,Channel URL,Subscribers,Videos,Views,Keyword,Description,Contact Email,"
        "Website,Instagram,Facebook,LinkedIn,Twitter,Telegram,Published Date,Thumbnail,"
        "Lead Score,Engagement Rate,Average Views,Growth Trend,Recent Upload,Upload Frequency"
    )
    assert "Tech India,https://www.youtube.com/channel/UC123,12000,90,500000,tech" in content
    assert "hello@techindia.example" in content
    assert "https://techindia.example" in content
    assert "72,4.35,52000,growing" in content
