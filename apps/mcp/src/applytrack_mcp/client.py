"""Thin async client for the ApplyTrack public API (FR-015, FR-016).

Every failure becomes an `ApplyTrackError` whose message is written for the assistant to read.
"""

from __future__ import annotations

import contextvars
from types import TracebackType
from typing import Any, Self, TypeVar
from urllib.parse import urlsplit

import httpx
from pydantic import BaseModel, ValidationError

from applytrack_mcp.config import Settings
from applytrack_mcp.models import Problem

REQUEST_ID: contextvars.ContextVar[str | None] = contextvars.ContextVar("request_id", default=None)
"""Set per MCP call; sent to the API as `x-request-id` so both logs share one id."""

M = TypeVar("M", bound=BaseModel)


class ApplyTrackError(Exception):
    """A failure the assistant should see, with a stable machine-readable `code`."""

    def __init__(self, message: str, *, code: str, status: int | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.code = code
        self.status = status


class ApplyTrackApi:
    def __init__(self, settings: Settings, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self._settings = settings
        self._host = urlsplit(settings.api_url).netloc
        self._http = httpx.AsyncClient(
            base_url=settings.api_url,
            headers={
                "authorization": f"Bearer {settings.token}",
                "accept": "application/json",
                "user-agent": "applytrack-mcp/0.1",
            },
            timeout=httpx.Timeout(settings.timeout_seconds),
            # An assistant's calls are often more than httpx's default 5 s apart; keep the connection
            # for 60 s (below the API's 72 s keep-alive) so each call does not reconnect.
            limits=httpx.Limits(keepalive_expiry=60),
            transport=transport,
        )

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        await self.aclose()

    async def aclose(self) -> None:
        await self._http.aclose()

    async def get(self, path: str, model: type[M], params: dict[str, Any] | None = None) -> M:
        """GETs `path` and validates the JSON body against a generated model."""
        data = await self._get_json(path, params)
        try:
            return model.model_validate(data)
        except ValidationError as exc:
            raise self._unexpected(200) from exc

    async def get_list(self, path: str, item: type[M], params: dict[str, Any] | None = None) -> list[M]:
        """GETs `path` whose JSON body is an array of `item`."""
        data = await self._get_json(path, params)
        if not isinstance(data, list):
            raise self._unexpected(200)
        try:
            return [item.model_validate(entry) for entry in data]
        except ValidationError as exc:
            raise self._unexpected(200) from exc

    async def _get_json(self, path: str, params: dict[str, Any] | None) -> Any:
        headers: dict[str, str] = {}
        request_id = REQUEST_ID.get()
        if request_id:
            headers["x-request-id"] = request_id
        clean = {k: v for k, v in (params or {}).items() if v is not None}
        try:
            response = await self._http.get(path, params=clean, headers=headers)
        except (httpx.ConnectError, httpx.ConnectTimeout) as exc:
            # Windows reports a closed local port as a connect timeout, so treat both the same.
            raise ApplyTrackError(
                f"ApplyTrack is unreachable at {self._host}. Check that the API is running and "
                "APPLYTRACK_API_URL is correct.",
                code="unreachable",
            ) from exc
        except httpx.TimeoutException as exc:
            raise ApplyTrackError(
                f"ApplyTrack at {self._host} did not respond within "
                f"{self._settings.timeout_seconds:g} s. Try again shortly.",
                code="timeout",
            ) from exc
        except httpx.TransportError as exc:
            raise ApplyTrackError(
                f"The connection to ApplyTrack at {self._host} failed. Try again shortly.",
                code="unreachable",
            ) from exc

        if response.is_success:
            try:
                return response.json()
            except ValueError as exc:
                raise self._unexpected(response.status_code) from exc
        raise self._error_for(response)

    def _unexpected(self, status: int) -> ApplyTrackError:
        return ApplyTrackError(
            "ApplyTrack returned a response this MCP server does not understand. The API and the "
            "MCP server may be different versions.",
            code="unexpected_response",
            status=status,
        )

    def _error_for(self, response: httpx.Response) -> ApplyTrackError:
        status = response.status_code
        problem: Problem | None = None
        try:
            problem = Problem.model_validate(response.json())
        except ValueError:
            problem = None
        code = problem.code.value if problem else f"http_{status}"
        detail = problem.detail if problem else response.reason_phrase
        request_id = (problem.request_id if problem else None) or response.headers.get("x-request-id")

        if status == 401:
            message = (
                "The ApplyTrack access token is invalid, expired or revoked. Create a new token in "
                "ApplyTrack and update APPLYTRACK_TOKEN."
            )
        elif code == "insufficient_scope":
            message = "This ApplyTrack access token is read-only. Use a write token to make changes."
        elif code == "session_required":
            message = "This action can only be done in the ApplyTrack web app, not with an access token."
        elif status == 404:
            message = detail or "Not found."
        elif status == 400 and problem and problem.errors:
            fields = "; ".join(f"{e.path}: {e.message}" for e in problem.errors)
            message = f"{detail}: {fields}"
        elif status == 429:
            wait = problem.retry_after_seconds if problem else None
            when = f"in {wait} seconds" if wait else "shortly"
            message = f"ApplyTrack is rate limiting requests; try again {when}."
        elif status >= 500:
            message = f"ApplyTrack had an internal error (request id {request_id}). Try again later."
        else:
            message = detail or f"ApplyTrack refused the request (HTTP {status})."
        return ApplyTrackError(message, code=code, status=status)
