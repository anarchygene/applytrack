"""Runs the ApplyTrack API as a child process, so the harness can also stop and restart it."""

from __future__ import annotations

import asyncio
import os
import shutil
import socket
import subprocess
from pathlib import Path
from types import TracebackType
from typing import Self

import httpx

API_DIR = Path(__file__).resolve().parents[2] / "api"


class ApiStartError(Exception):
    """The API process did not become ready."""


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port: int = sock.getsockname()[1]
        return port


class ApiProcess:
    def __init__(self, database_url: str, *, ollama_url: str = "", embedding_model: str = "") -> None:
        self._env = {
            **os.environ,
            "NODE_ENV": "test",  # relaxes the production-only settings; no outside services are called
            "HOST": "127.0.0.1",
            "LOG_LEVEL": "warn",
            "DATABASE_URL": database_url,
            "MIGRATE_ON_START": "true",
            "ANTHROPIC_API_KEY": "",
            "OLLAMA_URL": ollama_url,
            "EMBEDDING_MODEL": embedding_model,
            "WEB_DIST_DIR": "",
        }
        self._port = free_port()  # kept across restarts so an MCP client's URL stays valid
        self._process: subprocess.Popen[bytes] | None = None

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self._port}"

    async def start(self, timeout_seconds: float = 60) -> None:
        node = shutil.which("node")
        if node is None:
            raise ApiStartError("Node.js is required to start the ApplyTrack API")
        self._process = await asyncio.to_thread(
            subprocess.Popen,
            [node, "--import", "tsx", "src/server.ts"],
            cwd=API_DIR,
            env={**self._env, "PORT": str(self._port)},
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
        )
        loop = asyncio.get_running_loop()
        deadline = loop.time() + timeout_seconds
        async with httpx.AsyncClient(timeout=1) as http:
            while True:
                if self._process.poll() is not None:
                    stderr = self._process.stderr.read().decode() if self._process.stderr else ""
                    raise ApiStartError(
                        f"The ApplyTrack API exited during startup. Is the database running?\n{stderr}"
                    )
                try:
                    if (await http.get(f"{self.url}/ready")).status_code == 200:
                        return
                except httpx.TransportError:
                    pass
                if loop.time() > deadline:
                    self.stop()
                    raise ApiStartError(
                        f"The ApplyTrack API did not become ready within {timeout_seconds:g} s"
                    )
                await asyncio.sleep(0.25)

    def stop(self) -> None:
        process, self._process = self._process, None
        if process is None:
            return
        process.terminate()
        try:
            process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()

    async def __aenter__(self) -> Self:
        await self.start()
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self.stop()
