"""Loads the invented demo applications and benchmark queries from `eval/data/` (FR-025)."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

DATA_DIR = Path(__file__).resolve().parent / "data"


@dataclass(frozen=True)
class DemoApplication:
    key: str
    """Stable name used by `queries.json`; the API assigns its own id when the application is created."""
    body: dict[str, Any]
    """The `POST /v1/applications` request body."""


@dataclass(frozen=True)
class BenchmarkQuery:
    query: str
    kind: Literal["keyword", "semantic"]
    expected: tuple[str, ...]
    """Keys of the applications a good search returns."""


@dataclass(frozen=True)
class Dataset:
    applications: tuple[DemoApplication, ...]
    queries: tuple[BenchmarkQuery, ...]


def load_dataset(data_dir: Path = DATA_DIR) -> Dataset:
    raw_applications = json.loads((data_dir / "applications.json").read_text(encoding="utf-8"))
    raw_queries = json.loads((data_dir / "queries.json").read_text(encoding="utf-8"))
    applications = tuple(
        DemoApplication(key=item["key"], body={k: v for k, v in item.items() if k != "key"})
        for item in raw_applications["applications"]
    )
    queries = tuple(
        BenchmarkQuery(query=item["query"], kind=item["kind"], expected=tuple(item["expected"]))
        for item in raw_queries["queries"]
    )
    return Dataset(applications=applications, queries=queries)
