"""Explicit recipes, not model-generated plans or an execution engine."""
from .contracts import Contract

FLOW_DEFS = [
    {
        "id": "city-to-forecast",
        "title": "City name → hourly forecast",
        "summary": "Resolve a place first, then request weather for its coordinates.",
        "provider": "Open-Meteo",
        "steps": (
            ("meteo-city", "Search the city name; choose the match with the correct country and region.",
             "User input → query.name"),
            ("meteo-forecast", "Use that match’s latitude and longitude. Select an hourly variable and review usage terms.",
             "Selected results item .latitude → query.latitude; .longitude → query.longitude"),
        ),
    },
    {
        "id": "repo-to-pr-files",
        "title": "Repository → changed pull request files",
        "summary": "Identify a pull request before asking GitHub for its changed files.",
        "provider": "GitHub",
        "steps": (
            ("ghspec-pulls-list", "Supply repository owner and name. Choose a pull request from the returned list.",
             "User input → path.owner and path.repo"),
            ("ghspec-pulls-list-files", "Keep the same owner and repository; copy the chosen pull request number. Check pagination.",
             "Selected list item .number → path.pull_number; carry over path.owner and path.repo"),
        ),
    },
    {
        "id": "us-point-to-forecast",
        "title": "US coordinates → local grid forecast",
        "summary": "Look up the forecast grid for US coordinates, then use its forecast operation.",
        "provider": "US National Weather Service",
        "steps": (
            ("nws-point", "Provide US latitude and longitude. Include the documented identifying User-Agent.",
             "User input → path.latitude and path.longitude"),
            ("nws-gridpoint-forecast", "Use the grid ID and grid coordinates from the point response.",
             "properties.gridId → path.wfo; properties.gridX → path.x; properties.gridY → path.y"),
        ),
    },
]


def list_flows(contracts: dict[str, Contract]):
    result = []
    for flow in FLOW_DEFS:
        if any(key not in contracts for key, _, _ in flow["steps"]):
            continue
        if (any(contracts[key].method != "GET" for key, _, _ in flow["steps"])
                or any(contracts[key].service != flow["provider"] for key, _, _ in flow["steps"])):
            continue
        result.append({
            **{k: v for k, v in flow.items() if k != "steps"},
            "steps": [
                {"operation": key, "instruction": instruction, "handoff": handoff,
                 "docs_url": contracts[key].docs_url, "method": contracts[key].method,
                 "path": contracts[key].path}
                for key, instruction, handoff in flow["steps"]
            ],
        })
    return result
