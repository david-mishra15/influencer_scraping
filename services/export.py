import csv
import io

from models.creator import Creator


class CreatorLeadExportService:
    """CSV exports for the lead-management CLI (``scripts/export_creators.py``).

    Kept separate from ``CsvExportService`` below, whose fixed column set is
    the pre-existing ``/export/csv`` API contract and must not change.
    """

    full_columns = [
        "channel_id",
        "title",
        "channel_url",
        "description",
        "subscriber_count",
        "primary_email",
        "all_emails",
        "website_url",
        "instagram_url",
        "facebook_url",
        "linkedin_url",
        "twitter_url",
        "keyword",
        "created_at",
        "manual_review_status",
        "outreach_status",
        "lead_score",
        "engagement_rate",
        "avg_views",
        "growth_trend",
        "last_upload_date",
        "uploads_last_90_days",
    ]

    manual_review_columns = [
        "channel_id",
        "title",
        "channel_url",
        "description",
        "website_url",
        "instagram_url",
        "primary_email",
        "manual_review_status",
    ]

    # V2 columns are exposed as an additional column set rather than appended
    # to ``full_columns``, so every existing export keeps its exact header row
    # and downstream spreadsheets/importers do not break.
    v2_columns = [
        *full_columns,
        "lead_score_version",
        "discovery_source",
        "health_score",
        "subscriber_view_ratio",
        "is_suspected_fake_subscribers",
        "authority_score",
        "freshness_score",
        "median_views",
        "view_consistency",
        "upload_frequency_per_month",
        "avg_upload_gap_days",
        "max_upload_gap_days",
        "interaction_rate",
        "posting_consistency",
        "uploads_last_30_days",
        "uploads_last_365_days",
        "channel_age_years",
        "avg_views_lifetime",
        "view_stability",
        "primary_topic",
        "secondary_topic",
        "topic_confidence",
        "all_topics",
        "topic_match_score",
    ]

    def export_full(self, creators: list[Creator]) -> str:
        return self._write(creators, self.full_columns)

    def export_v2(self, creators: list[Creator]) -> str:
        """Full export plus every V2 discovery-intelligence column."""
        return self._write(creators, self.v2_columns)

    def export_manual_review(self, creators: list[Creator]) -> str:
        return self._write(creators, self.manual_review_columns)

    def _write(self, creators: list[Creator], columns: list[str]) -> str:
        output = io.StringIO()
        writer = csv.DictWriter(output, fieldnames=columns)
        writer.writeheader()
        for creator in creators:
            row = {}
            for column in columns:
                value = getattr(creator, column)
                row[column] = value.value if hasattr(value, "value") else value
            writer.writerow(row)
        return output.getvalue()


class CsvExportService:
    columns = [
        "Title",
        "Channel URL",
        "Subscribers",
        "Videos",
        "Views",
        "Keyword",
        "Description",
        "Contact Email",
        "Website",
        "Instagram",
        "Facebook",
        "LinkedIn",
        "Twitter",
        "Telegram",
        "Published Date",
        "Thumbnail",
        "Lead Score",
        "Engagement Rate",
        "Average Views",
        "Growth Trend",
        "Recent Upload",
        "Upload Frequency",
    ]

    def export(self, creators: list[Creator]) -> str:
        output = io.StringIO()
        writer = csv.DictWriter(output, fieldnames=self.columns)
        writer.writeheader()
        for creator in creators:
            writer.writerow(
                {
                    "Title": creator.title,
                    "Channel URL": creator.channel_url,
                    "Subscribers": creator.subscriber_count,
                    "Videos": creator.video_count,
                    "Views": creator.view_count,
                    "Keyword": creator.keyword,
                    "Description": creator.description,
                    "Contact Email": creator.contact_email,
                    "Website": creator.website_url,
                    "Instagram": creator.instagram_url,
                    "Facebook": creator.facebook_url,
                    "LinkedIn": creator.linkedin_url,
                    "Twitter": creator.twitter_url,
                    "Telegram": creator.telegram_url,
                    "Published Date": creator.published_at,
                    "Thumbnail": creator.thumbnail,
                    "Lead Score": creator.lead_score,
                    "Engagement Rate": creator.engagement_rate,
                    "Average Views": creator.avg_views,
                    "Growth Trend": creator.growth_trend.value if creator.growth_trend else None,
                    "Recent Upload": creator.last_upload_date,
                    "Upload Frequency": creator.uploads_last_90_days,
                }
            )
        return output.getvalue()
