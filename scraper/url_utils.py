from urllib.parse import urlparse, urlunparse

REJECTED_INSTAGRAM_PATH_PREFIXES = ("/p/", "/reel/", "/tv/", "/stories/")
INSTAGRAM_HOSTS = {"instagram.com", "www.instagram.com", "m.instagram.com"}


def normalize_instagram_profile_url(raw_url: str) -> str | None:
    """Return a canonical Instagram profile URL or None when the URL is not a profile."""
    value = raw_url.strip()
    if not value:
        return None

    if value.startswith("//"):
        value = f"https:{value}"
    if not value.startswith(("http://", "https://")):
        value = f"https://{value}"

    parsed = urlparse(value)
    host = parsed.netloc.lower()
    if host not in INSTAGRAM_HOSTS:
        return None

    path = parsed.path.strip("/")
    if not path:
        return None

    normalized_path = f"/{path}/"
    if normalized_path.startswith(REJECTED_INSTAGRAM_PATH_PREFIXES):
        return None

    first_segment = path.split("/", maxsplit=1)[0]
    if first_segment in {"explore", "accounts", "about", "developer", "directory"}:
        return None

    return urlunparse(("https", "www.instagram.com", f"/{first_segment}/", "", "", ""))
