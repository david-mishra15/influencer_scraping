from config.settings import Settings


def test_database_urls_are_built_from_components() -> None:
    settings = Settings(
        postgres_host="db",
        postgres_port=5432,
        postgres_db="creators",
        postgres_user="user",
        postgres_password="secret",
    )

    assert settings.async_database_url == "postgresql+asyncpg://user:secret@db:5432/creators"
    assert settings.sync_database_url == "postgresql+psycopg://user:secret@db:5432/creators"


def test_log_level_is_normalized() -> None:
    settings = Settings(log_level="warning")

    assert settings.log_level == "WARNING"
