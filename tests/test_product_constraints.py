import pytest
from apilens.discovery import recommend


@pytest.mark.parametrize("phrase", ["no sign up", "without registration", "I don’t have an API key", "skip signup"])
def test_natural_no_key_constraints(phrase):
    result = recommend(f"Free weather in Bengaluru {phrase}")
    assert [card["id"] for card in result["cards"]] == ["open-meteo"]
    assert result["filters"]["no_key"]


@pytest.mark.parametrize("query", ["free live UPI API", "UPI API for real money", "UPI API in production"])
def test_live_upi_is_not_answered_with_sandbox(query):
    result = recommend(query)
    assert result["status"] == "no_match"
    assert result["filters"]["access"] == "production"


def test_sandbox_is_returned_when_no_live_payment_is_requested():
    result = recommend("UPI sandbox without live payments")
    assert result["cards"] and all(c["access"] == "sandbox" for c in result["cards"])


def test_news_feed_is_not_sentiment_analysis():
    assert recommend("Stock news sentiment analysis model")["status"] == "unsupported"
    assert recommend("News feeds to gather data for sentiment analysis")["status"] == "matched"
