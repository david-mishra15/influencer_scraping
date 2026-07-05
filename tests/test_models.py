from sqlalchemy import UniqueConstraint

from models.creator import Creator
from models.discovery_queue import DiscoveryQueueItem, QueueStatus


def test_creator_has_duplicate_prevention() -> None:
    columns = {column.name: column for column in Creator.__table__.columns}

    assert columns["username"].unique is True
    assert columns["profile_url"].unique is True
    assert "profile_image_url" in columns


def test_creator_has_expected_indexes() -> None:
    index_names = {index.name for index in Creator.__table__.indexes}

    assert "ix_creators_followers" in index_names
    assert "ix_creators_location" in index_names
    assert "ix_creators_last_scraped" in index_names


def test_queue_item_profile_url_is_unique() -> None:
    columns = {column.name: column for column in DiscoveryQueueItem.__table__.columns}

    assert columns["profile_url"].unique is True
    assert not any(isinstance(constraint, UniqueConstraint) for constraint in DiscoveryQueueItem.__table__.constraints)


def test_queue_status_values_are_stable() -> None:
    assert QueueStatus.PENDING.value == "pending"
    assert QueueStatus.COMPLETED.value == "completed"
