import io
from urllib.parse import parse_qs, urlsplit

import pytest
from fastapi.testclient import TestClient

from apilens.app import app
from apilens.providers import guide, providers, recommend


def ids(result):
    return [row["id"] for row in result["cards"]]


def test_city_weather_ranks_city_first_and_compares_plans():
    result = recommend("I need free weather in Bengaluru")
    assert ids(result) == ["weatherapi", "open-meteo", "openweather"]
    assert result["cards"][0]["city_hint"] == "Bengaluru"
    assert "100,000" in result["cards"][0]["limit"]
    assert "10,000" in result["cards"][1]["limit"]
    assert result["cards"][1]["commercial"] == "noncommercial"
    assert result["cards"][0]["pricing"].startswith("https://")


def test_strict_preferences_never_guess():
    assert ids(recommend("Weather with no API key")) == ["open-meteo"]
    assert "open-meteo" not in ids(recommend("Weather for a commercial app"))
    assert not ids(recommend("Weather with no API key for a business"))
    assert ids(recommend("weather without a credit card")) == ["open-meteo"]
    assert ids(recommend("translation without billing")) == ["mymemory"]
    assert recommend("weather for a non-commercial hobby", no_key=True)["status"] == "matched"


def test_forecast_recommendations_do_not_mix_with_current_only():
    rows = recommend("I need a weather forecast in Chennai tomorrow")
    assert set(ids(rows)) == {"weatherapi", "open-meteo"}
    assert rows["use"] == "forecast"
    assert guide("weatherapi", "forecast", city="Chennai")["values"] == {"city": "Chennai"}
    g = guide("open-meteo", "forecast", city="Chennai")
    assert "Bengaluru sample" in g["coordinate_note"]
    assert "name=Chennai" in g["geocoder"]


@pytest.mark.parametrize(("query", "category"), [
    ("USD to INR exchange rates", "currency"),
    ("Translate Kannada to English", "translation"),
    ("Convert an address to coordinates", "geocoding"),
    ("Find a book with its ISBN", "books"),
])
def test_support_multiple_api_types(query, category):
    got = recommend(query)
    assert got["category"] == category and got["cards"]


@pytest.mark.parametrize("query", [
    "live forex rate", "download the ebook full text", "historical weather last year",
    "10 day weather radar", "geocoding autocomplete", "how do I ship a package",
])
def test_out_of_scope(query):
    assert recommend(query)["status"] == "unsupported"


def test_multiple_categories_and_ambiguous_query():
    assert recommend("weather and books")["status"] == "choose_category"
    assert recommend("weather and books", category="books")["category"] == "books"


def test_starters_cover_every_sourced_plan_and_use():
    assert len(providers()) == 11
    for provider in providers().values():
        for use in provider["requests"]:
            g = guide(provider["id"], use)
            assert g["sample_label"] == "Illustrative response, not live."
            assert g["provider"]["docs"].startswith("https://")
            compile(g["python"], "<generated>", "exec")
            if g["credential_env"]:
                assert g["url_example"] is None
                assert g["credential_env"] in g["python"]
                assert any(str(value).startswith("<") for value in g["query"].values())


def test_guide_validates_inputs_and_does_not_accept_keys():
    with pytest.raises(ValueError, match="Fill only"):
        guide("weatherapi","current",{"city":"Bengaluru","key":"secret"})
    with pytest.raises(ValueError, match="between"):
        guide("open-meteo","current",{"latitude":"NaN","longitude":"77"})
    with pytest.raises(ValueError, match="currency"):
        guide("frankfurter","rates",{"base":"USD/../../","quote":"INR"})
    with pytest.raises(ValueError, match="500 UTF-8 bytes"):
        guide("mymemory","translate",{"text":"ನ"*200,"source":"kn","target":"en"})


def test_generated_python_weather_request_encodes_strings(monkeypatch):
    def stub(request, timeout):
        assert request.get_method() == "GET"
        q = parse_qs(urlsplit(request.full_url).query)
        assert q["q"] == ["A&B 'Town'"] and q["key"] == ["fake-for-test"]
        return io.BytesIO(b'{"current":{"temp_c":24}}')

    monkeypatch.setenv("WEATHERAPI_KEY", "fake-for-test")
    monkeypatch.setattr("urllib.request.urlopen", stub)
    g = guide("weatherapi","current",{"city":"A&B 'Town'"})
    assert "fake-for-test" not in g["python"]
    exec(compile(g["python"], "<generated>", "exec"), {})


def test_generated_translation_post_uses_json_and_env(monkeypatch):
    import json
    def stub(request, timeout):
        assert request.get_method() == "POST"
        assert parse_qs(urlsplit(request.full_url).query)["key"] == ["fake-for-test"]
        assert json.loads(request.data)["q"] == "ನಮಸ್ಕಾರ"
        return io.BytesIO(b'{"data":{"translations":[]}}')

    monkeypatch.setenv("GOOGLE_TRANSLATE_API_KEY", "fake-for-test")
    monkeypatch.setattr("urllib.request.urlopen", stub)
    g = guide("google-translate","translate")
    assert g["provider"]["billing"] == "required"
    exec(compile(g["python"], "<generated>", "exec"), {})


def test_api_provider_home_and_advanced_routes(monkeypatch):
    monkeypatch.delenv("APILENS_SEMANTIC", raising=False)
    with TestClient(app) as c:
        assert "Know what’s free" in c.get("/").text
        assert c.get("/workbench").status_code == 200
        assert c.get("/endpoint-search").status_code == 200
        assert c.post("/api/providers/recommend",json={"query":"weather in Chennai","no_key":True}).json()["cards"][0]["id"] == "open-meteo"
        assert c.get("/api/providers/weatherapi/guide?city=Chennai").json()["values"]["city"] == "Chennai"
        assert c.post("/api/providers/open-meteo/guide",json={"values":{"latitude":"99","longitude":"77"}}).status_code == 422
