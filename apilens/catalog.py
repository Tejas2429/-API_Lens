"""Read and validate the local endpoint catalog."""
import csv
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
CATALOG = ROOT / "data" / "catalog.tsv"
AUTH = ("None", "Conditional", "Required", "Unknown")
METHODS = {"GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS", "TRACE"}


def valid_url(value: str) -> bool:
    parts = urlsplit(value)
    return parts.scheme == "https" and bool(parts.hostname) and not (
        parts.username or parts.password or any(c.isspace() for c in value)
    )


@dataclass(frozen=True)
class Endpoint:
    id: str
    service: str
    category: str
    auth: str
    method: str
    path: str
    title: str
    answer: str
    url: str

    @property
    def text(self) -> str:
        return f"{self.service} {self.title} {self.method} {self.path} {self.answer}"


def load_catalog(path: Path = CATALOG) -> list[Endpoint]:
    with Path(path).open(encoding="utf-8-sig", newline="") as file:
        rows = list(csv.DictReader(file, delimiter="\t"))
    endpoints, seen = [], set()
    for row in rows:
        if set(row) != set(Endpoint.__dataclass_fields__) or not all(row.values()):
            raise ValueError("Catalog row has missing or unexpected fields")
        item = Endpoint(**row)
        if (
            not item.id.strip()
            or item.id in seen
            or item.method not in METHODS
            or item.auth not in AUTH
            or not item.path.startswith("/")
            or not valid_url(item.url)
        ):
            raise ValueError(f"Invalid catalog record: {item.id}")
        seen.add(item.id)
        endpoints.append(item)
    if not endpoints:
        raise ValueError("Catalog has no endpoints")
    return endpoints
