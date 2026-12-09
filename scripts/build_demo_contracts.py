"""Build the reviewed demo slice from two local publisher specs and Open-Meteo docs notes."""
import argparse
from hashlib import sha256
import json
from pathlib import Path

from apilens.contracts import Contract, Source, extract, write_contracts

GITHUB_IDS = set("""
repos/get repos/list-for-user repos/list-for-org pulls/list pulls/get pulls/list-files
issues/list-for-repo issues/get issues/create search/repos search/issues-and-pull-requests
search/code repos/get-latest-release repos/list-releases repos/list-commits repos/get-commit
repos/list-tags repos/get-content users/get-by-username users/list-followers-for-user
rate-limit/get repos/list-languages repos/list-contributors actions/list-workflow-runs
actions/list-repo-workflows
""".split())
NWS_TITLES = {
    "alerts_active": "List active US weather alerts",
    "alerts_active_count": "Count active US weather alerts",
    "point": "Resolve US latitude and longitude to forecast grid metadata",
    "gridpoint_forecast": "Get a US forecast for a grid point",
    "gridpoint_forecast_hourly": "Get an hourly US forecast for a grid point",
    "station_observation_latest": "Get the latest observation for a US weather station",
    "station_observation_list": "List observations for a US weather station",
    "obs_stations": "List US weather observation stations",
    "glossary": "Get the National Weather Service glossary",
}
GH_AUTH = {
    "pulls/list": "Conditional", "pulls/list-files": "Conditional",
    "repos/get": "Conditional", "issues/create": "Required", "search/code": "Required",
    "search/repos": "None",
}
# Compact factual annotations reviewed against each linked official docs page.
METEO = [
    {"id": "meteo-city", "operation_id": "geocoding", "service": "Open-Meteo",
     "title": "Geocode a city or postal code", "description": "Find matching cities by name or postal code and return their latitude and longitude.",
     "method": "GET", "path": "/v1/search", "base_url": "https://geocoding-api.open-meteo.com",
     "docs_url": "https://open-meteo.com/en/docs/geocoding-api", "authentication": "Conditional",
     "parameters": [
         {"name": "name", "location": "query", "required": True, "type": "string", "scalar": True,
          "description": "Place name or postal code"},
         {"name": "count", "location": "query", "type": "integer", "scalar": True, "minimum": 1, "maximum": 100,
          "description": "Maximum number of matches"},
         {"name": "countryCode", "location": "query", "type": "string", "scalar": True, "max_length": 2,
          "description": "ISO two-letter country filter"},
     ]},
    {"id": "meteo-forecast", "operation_id": "forecast", "service": "Open-Meteo",
     "title": "Get a weather forecast by coordinates", "description": "Request a local forecast including hourly temperature, rainfall or wind.",
     "method": "GET", "path": "/v1/forecast", "base_url": "https://api.open-meteo.com",
     "docs_url": "https://open-meteo.com/en/docs", "authentication": "Conditional",
     "parameters": [
         {"name": "latitude", "location": "query", "required": True, "type": "number", "scalar": True,
          "minimum": -90, "maximum": 90, "description": "Single-point latitude"},
         {"name": "longitude", "location": "query", "required": True, "type": "number", "scalar": True,
          "minimum": -180, "maximum": 180, "description": "Single-point longitude"},
         {"name": "hourly", "location": "query", "type": "string", "scalar": True,
          "choices": ["temperature_2m", "precipitation", "wind_speed_10m"], "description": "One of the hourly variables supported in this draft"},
         {"name": "forecast_days", "location": "query", "type": "integer", "scalar": True, "minimum": 1,
          "maximum": 16, "description": "Number of forecast days"},
     ]},
]


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--github-json", type=Path, required=True)
    cli.add_argument("--github-revision", required=True)
    cli.add_argument("--nws-json", type=Path, required=True)
    cli.add_argument("--date", required=True)
    cli.add_argument("--out", type=Path, required=True)
    args = cli.parse_args()
    gh_url = f"https://github.com/github/rest-api-description/blob/{args.github_revision}/descriptions/api.github.com/api.github.com.json"
    read = lambda p: (json.loads(p.read_bytes()), sha256(p.read_bytes()).hexdigest())
    gh, gh_hash = read(args.github_json)
    nws, nws_hash = read(args.nws_json)
    make = lambda name, version, url, checksum, kind="openapi": Source(
        provider=name, version=version, url=url, retrieved_on=args.date, sha256=checksum, kind=kind,
    )
    gh_rows = extract(gh, make("GitHub", gh["info"]["version"], gh_url, gh_hash),
                      "https://docs.github.com/en/rest", "ghspec", GITHUB_IDS)
    for row in gh_rows:
        if row.operation_id in GH_AUTH:
            row.authentication = GH_AUTH[row.operation_id]
            if row.authentication != "None":
                row.auth_schemes = ["GitHub token where required; check operation permissions"]
    nws_rows = extract(nws, make("US National Weather Service", nws["info"]["version"], "https://api.weather.gov/openapi.json", nws_hash),
                       "https://www.weather.gov/documentation/services-web-api", "nws", set(NWS_TITLES))
    for row in nws_rows:
        row.title = NWS_TITLES[row.operation_id]
        if not row.description:
            row.description = row.title
    meteo_rows = [
        Contract(source=make("Open-Meteo", "reviewed documentation", values["docs_url"],
                             sha256(json.dumps(values, sort_keys=True).encode()).hexdigest(),
                             "reviewed_docs"), **values)
        for values in METEO
    ]
    output = gh_rows + nws_rows + meteo_rows
    write_contracts(args.out, output)
    print(f"Built {len(output)} operations ({len(gh_rows)} GitHub, {len(nws_rows)} NWS, {len(meteo_rows)} reviewed Open-Meteo).")


if __name__ == "__main__":
    main()
