from scraper.profile_parser import InstagramProfileParser, parse_count


def test_parse_count_supports_compact_values() -> None:
    assert parse_count("12.5K") == 12_500
    assert parse_count("1,234") == 1_234


def test_profile_parser_extracts_public_meta_description() -> None:
    html = """
    <html>
      <head>
        <title>Creator Profile</title>
        <meta name="description" content="12K Followers, 400 Following, 75 Posts - Mumbai food creator">
        <meta property="og:image" content="https://cdn.example/image.jpg">
      </head>
    </html>
    """

    profile = InstagramProfileParser().parse(html, "https://instagram.com/creator")

    assert profile.username == "creator"
    assert profile.followers == 12_000
    assert profile.following == 400
    assert profile.posts == 75
    assert profile.bio == "Mumbai food creator"
    assert profile.profile_image_url == "https://cdn.example/image.jpg"
