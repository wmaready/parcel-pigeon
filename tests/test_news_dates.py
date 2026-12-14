"""A deal that a recap mentions months later keeps the date it first broke (Uber/Delivery Hero)."""
import sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "pipeline"))


def test_first_reported_finds_the_earliest_matching_headline():
    import news
    rss = """<rss><channel>
<item><title>Weekly recap: Uber revenue rises and it agrees to buy Delivery Hero - TradingView</title><pubDate>Mon, 14 Dec 2026 09:00:00 GMT</pubDate></item>
<item><title>Uber Agrees to Buy Delivery Hero in $14.8 Billion Deal - Bloomberg</title><pubDate>Thu, 16 Jul 2026 11:13:00 GMT</pubDate></item>
<item><title>DoorDash buys Deliveroo - Reuters</title><pubDate>Tue, 06 May 2025 08:00:00 GMT</pubDate></item>
</channel></rss>"""
    assert news.first_reported("Uber agrees to buy Delivery Hero at $14.8 billion equity value", get=lambda u: rss) == "2026-07-16"
    assert news.first_reported("Uber agrees to buy Delivery Hero", get=lambda u: "<rss></rss>") is None
    assert news.first_reported("Uber agrees to buy Delivery Hero", get=lambda u: (_ for _ in ()).throw(OSError())) is None
    assert news.DEAL_WORDS.search("Uber agrees to buy Delivery Hero")
