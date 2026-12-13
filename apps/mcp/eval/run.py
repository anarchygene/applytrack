"""Entry point of the evaluation: `uv run python -m eval.run` (spec 002, US4).

Seeds a fresh demo account through the API and, as later sections are added, drives the MCP tools
as an assistant would and writes `EVALUATION.md`.
"""

from __future__ import annotations

import argparse
import asyncio
import os
import sys
from collections.abc import Sequence

import httpx

from eval.api_process import ApiProcess, ApiStartError
from eval.dataset import load_dataset
from eval.seed import seed_demo_account

EMBEDDERS = ("ollama", "none")
DEFAULT_OLLAMA_URL = "http://127.0.0.1:11434"
DEFAULT_EMBEDDING_MODEL = "nomic-embed-text"


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="python -m eval.run", description="Evaluate the ApplyTrack MCP server over invented demo data."
    )
    parser.add_argument(
        "--embedder",
        choices=EMBEDDERS,
        default="none",
        help="'ollama' adds meaning-based search (needs a running Ollama); 'none' is keyword-only",
    )
    parser.add_argument(
        "--api-url",
        help="use an API that is already running; by default the harness starts its own",
    )
    parser.add_argument(
        "--database-url",
        default=os.environ.get("DATABASE_URL"),
        help="database for the API the harness starts (default: $DATABASE_URL)",
    )
    parser.add_argument(
        "--ollama-url",
        default=os.environ.get("OLLAMA_URL") or DEFAULT_OLLAMA_URL,
        help=f"Ollama address for --embedder ollama (default: $OLLAMA_URL or {DEFAULT_OLLAMA_URL})",
    )
    return parser.parse_args(argv)


async def ollama_reachable(url: str, *, timeout_seconds: float = 3.0) -> bool:
    try:
        async with httpx.AsyncClient(timeout=timeout_seconds) as http:
            return (await http.get(f"{url.rstrip('/')}/api/tags")).status_code == 200
    except httpx.HTTPError:
        return False


async def run(args: argparse.Namespace) -> int:
    embedder: str = args.embedder
    if embedder == "ollama" and not await ollama_reachable(args.ollama_url):
        print(
            f"error: --embedder ollama was given but nothing answers at {args.ollama_url}. "
            "Start Ollama and pull the model (ollama pull nomic-embed-text), or pass --ollama-url. "
            "Continuing keyword-only; combined (meaning-based) search is not measured.",
            file=sys.stderr,
        )
        embedder = "none"

    dataset = load_dataset()
    print(f"embedder: {embedder}")

    api: ApiProcess | None = None
    api_url: str | None = args.api_url
    try:
        if api_url is None:
            if not args.database_url:
                print(
                    "error: pass --api-url, or --database-url (or set DATABASE_URL) so the API can start",
                    file=sys.stderr,
                )
                return 2
            api = ApiProcess(
                args.database_url,
                ollama_url=args.ollama_url if embedder == "ollama" else "",
                embedding_model=os.environ.get("EMBEDDING_MODEL", DEFAULT_EMBEDDING_MODEL),
            )
            await api.start()
            api_url = api.url
        demo = await seed_demo_account(api_url, dataset)
        print(f"Seeded {len(demo.application_ids)} applications for a new demo account")
    except (ApiStartError, httpx.HTTPError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    finally:
        if api is not None:
            api.stop()
    return 0


def main() -> None:
    sys.exit(asyncio.run(run(parse_args())))


if __name__ == "__main__":
    main()
