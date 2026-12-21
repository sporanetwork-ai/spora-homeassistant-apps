"""Spora's server, as the integration talks to it.

What an answer means is decided here, once, for every call – an installed
integration cannot be taught a new meaning later:
  - 401: the key is renewed once and the call tried again. Only a renewal that
    Spora refuses asks the member to link again (SporaAuthError); a 401 after a
    good renewal is a fault on Spora's side (SporaKeyStillRefused), never a
    reason to unlink the home.
  - 426 "update required" (SporaUpdateRequired) and 429 "slow down, try again
    in N" (SporaSlowDown): the uploader stops or waits; nothing is dropped.
  - 400, 413, 422 – Spora's own "this message is wrong" (SporaRefused): that
    message is dropped, never sent again.
  - anything else of 400 or above, and no answer at all: a temporary failure
    (SporaApiError); the message is kept and tried again. A 404 or 403 can come
    from a bad deploy or something in front of Spora: never a reason to drop.
  - fields of an answer the integration does not know are ignored.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

import aiohttp

from .const import REQUEST_TIMEOUT_SECONDS, SLOW_DOWN_MAX_SECONDS, SLOW_DOWN_MIN_SECONDS


class SporaApiError(Exception):
    """A request to Spora failed for now (network, or an answer kept for a retry)."""

    def __init__(self, message: str, status: int | None = None) -> None:
        super().__init__(message)
        self.status = status


class SporaAuthError(SporaApiError):
    """Spora refused the key and its renewal: the home was disconnected, or the member left."""


class SporaKeyStillRefused(SporaApiError):
    """Spora refused a freshly renewed key: a fault on Spora's side, kept for a retry."""


class SporaRefused(SporaApiError):
    """Spora says this message is wrong (400, 413, 422): it is dropped, never sent again."""


class SporaUpdateRequired(SporaApiError):
    """Spora needs a newer integration (426): sending stops until it is updated."""


class SporaSlowDown(SporaApiError):
    """Spora asks to wait (429): every call waits this many seconds, nothing is dropped."""

    def __init__(self, message: str, retry_after: int) -> None:
        super().__init__(message, 429)
        self.retry_after = retry_after


REFUSED_FOR_GOOD = frozenset({400, 413, 422})


def retry_after_seconds(header: str | None) -> int:
    """How long to wait after a 429: what Spora says, between a minute and an hour of our own."""
    try:
        seconds = int(float(header)) if header is not None else SLOW_DOWN_MIN_SECONDS
    except (TypeError, ValueError):
        seconds = SLOW_DOWN_MIN_SECONDS
    return max(SLOW_DOWN_MIN_SECONDS, min(SLOW_DOWN_MAX_SECONDS, seconds))


class SporaApi:
    """Sends to Spora. Read-only for the home: nothing here asks Home Assistant to do anything."""

    def __init__(
        self,
        session: aiohttp.ClientSession,
        base_url: str,
        token: Callable[[], Awaitable[str]],
        renew: Callable[[], Awaitable[None]] | None = None,
    ) -> None:
        self._session = session
        self._base = base_url.rstrip("/")
        self._token = token
        self._renew = renew

    async def _request(self, method: str, path: str, body: dict[str, Any] | None = None) -> dict[str, Any]:
        renewed = False
        while True:
            headers = {"Authorization": f"Bearer {await self._token()}"}
            try:
                async with self._session.request(
                    method,
                    f"{self._base}{path}",
                    json=body,
                    headers=headers,
                    timeout=aiohttp.ClientTimeout(total=REQUEST_TIMEOUT_SECONDS),
                ) as resp:
                    status = resp.status
                    if status == 401:
                        if self._renew is None:
                            raise SporaAuthError("Spora refused the key", 401)
                        if renewed:
                            raise SporaKeyStillRefused("Spora refused the key after a renewal", 401)
                    elif status == 426:
                        raise SporaUpdateRequired("Spora needs a newer integration", 426)
                    elif status == 429:
                        raise SporaSlowDown("Spora asks to wait", retry_after_seconds(resp.headers.get("Retry-After")))
                    elif status in REFUSED_FOR_GOOD:
                        raise SporaRefused(f"Spora refused this message ({status})", status)
                    elif status >= 400:
                        raise SporaApiError(f"Spora answered {status}", status)
                    else:
                        data = await resp.json(content_type=None)
                        return data if isinstance(data, dict) else {}
            except (aiohttp.ClientError, TimeoutError) as err:
                raise SporaApiError(f"could not reach Spora: {err}") from err
            # A 401 the first time: one fresh key, then the same call again. A
            # refused renewal raises SporaAuthError from here.
            await self._renew()
            renewed = True

    async def describe(self, page: dict[str, Any]) -> dict[str, Any]:
        return await self._request("POST", "/ha/v1/describe", page)

    async def selection(self) -> dict[str, Any]:
        return await self._request("GET", "/ha/v1/selection")

    async def states(
        self, states: list[dict[str, Any]], areas: dict[str, dict[str, Any]] | None = None
    ) -> dict[str, Any]:
        """`areas` names the rooms the states refer to: {<room id>: {name, floor}}."""
        body: dict[str, Any] = {"schema": 1, "states": states}
        if areas:
            body["areas"] = areas
        return await self._request("POST", "/ha/v1/states", body)

    async def history(
        self,
        registry_id: str,
        unit: str | None,
        rows: list[dict[str, Any]],
        area: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """`registry_id` is the sensor's fingerprint; `area` the room it is in now: {id, name, floor}."""
        body: dict[str, Any] = {"schema": 1, "id": registry_id, "unit": unit, "rows": rows}
        if area:
            body["area"] = area
        return await self._request("POST", "/ha/v1/history", body)

    async def heartbeat(self, ha_version: str, integration_version: str) -> dict[str, Any]:
        return await self._request(
            "POST", "/ha/v1/heartbeat", {"ha_version": ha_version, "integration_version": integration_version}
        )
