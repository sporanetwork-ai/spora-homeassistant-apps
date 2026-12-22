"""The parts of the Spora integration that need nothing from Home Assistant.

Kept free of Home Assistant imports on purpose: these rules can be tested
anywhere, and the rest of the integration is glue around them.

The integration is thin: it reports what Home Assistant already knows, as it
is. What an entity means to Spora (the proposal, energy roles, duplicates) is
decided on Spora's side, so a change there needs no update here.
"""

from __future__ import annotations

from collections import deque
from datetime import datetime, timezone
import hashlib
from ipaddress import ip_address
import json
from typing import Any, Iterable
from urllib.parse import urlsplit

# The kinds Spora reads. Everything else never leaves Home Assistant.
SENSOR_CLASSES = frozenset({"temperature", "humidity", "power", "energy"})
BINARY_SENSOR_CLASSES = frozenset(
    {"door", "window", "opening", "garage_door", "motion", "occupancy", "presence"}
)
WHOLE_DOMAINS = frozenset({"light", "switch"})

# Device identifiers are sent only for the brands Spora also connects to
# directly, where they are used once to spot a device that would arrive twice.
MATCH_INTEGRATIONS = frozenset({"hue", "sonos", "shelly", "smartthings"})

# Past hourly values are asked for in these units, whatever the sensor shows.
HISTORY_UNITS = {"energy": "kWh", "power": "W", "temperature": "°C"}
HISTORY_UNIT_BY_CLASS = {"energy": "kWh", "power": "W", "temperature": "°C", "humidity": "%"}


def is_v1_kind(domain: str | None, device_class: str | None) -> bool:
    """Whether Spora reads this kind of entity."""
    if domain in WHOLE_DOMAINS:
        return True
    if domain == "sensor":
        return device_class in SENSOR_CLASSES
    if domain == "binary_sensor":
        return device_class in BINARY_SENSOR_CLASSES
    return False


def is_group(attributes: dict[str, Any] | None) -> bool:
    """Whether an entity is a group: its state lists member entities."""
    members = (attributes or {}).get("entity_id")
    return isinstance(members, (list, tuple, set, frozenset)) and len(members) > 0


def device_record(
    *,
    device_id: str,
    integration: str | None,
    name: str | None,
    manufacturer: str | None,
    model: str | None,
    area_id: str | None,
    entry_type: str | None,
    identifiers: Iterable[tuple[str, str]] | None,
) -> dict[str, Any]:
    """One device of the description. Identifiers only for the brands Spora matches."""
    matched = integration in MATCH_INTEGRATIONS
    return {
        "id": device_id,
        "integration": integration,
        "name": name,
        "manufacturer": manufacturer,
        "model": model,
        "area_id": area_id,
        "entry_type": entry_type,
        "identifiers": sorted(
            [str(i[0]), str(i[1])] for i in (identifiers or ()) if i and i[0] == integration
        )
        if matched
        else [],
        "connections": [],
    }


# How a sensor is named towards Spora. The version mark leads every fingerprint,
# so a later recipe can sit beside this one.
FINGERPRINT_VERSION = "f1"


def fingerprint(domain: str, integration: str, unique_id: str) -> str:
    """A sensor's name towards Spora: one-way, and the same for the same sensor on any install.

    Recipe f1: SHA-256 over the JSON array [domain, integration, unique ID]
    (UTF-8, no spaces), first 32 hex characters, after "f1_". It stays the same
    when the entity id changes, so a renamed sensor keeps its readings.
    """
    raw = json.dumps([domain, integration, unique_id], ensure_ascii=False, separators=(",", ":"))
    return f"{FINGERPRINT_VERSION}_{hashlib.sha256(raw.encode('utf-8')).hexdigest()[:32]}"


def description_pages(
    entities: list[dict[str, Any]], devices: dict[str, dict[str, Any]], *, size: int, limit: int
) -> tuple[list[tuple[list[dict[str, Any]], list[dict[str, Any]]]], int]:
    """The description's sensors as pages, each with only its own sensors' devices.

    Sensors go in a fixed order (by entity id), at most `limit` of them, so the
    same ones are shown every time. Returns the pages and how many sensors
    there are in all.
    """
    ordered = sorted(entities, key=lambda e: str(e.get("entity_id") or ""))
    out = []
    for chunk in pages(ordered[:limit], size):
        wanted = {e.get("device_id") for e in chunk if e.get("device_id")}
        out.append((chunk, [devices[d] for d in sorted(wanted) if d in devices]))
    return out, len(ordered)


def pages(items: list[Any], size: int) -> list[list[Any]]:
    """Split a list into pages; an empty list is one empty page."""
    if size <= 0:
        raise ValueError("size must be positive")
    return [items[i : i + size] for i in range(0, len(items), size)] or [[]]


def iso(moment: datetime) -> str:
    """A UTC time as Spora expects it."""
    return moment.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def area_for(entity_area_id: str | None, device_area_id: str | None) -> str | None:
    """The room an entity is in: its own when it has one, else its device's."""
    return entity_area_id or device_area_id or None


def state_item(
    registry_id: str, state: str, unit: str | None, changed: datetime, area_id: str | None = None
) -> dict[str, Any]:
    """One state change, as sent in a batch. `a` is the room it was in at that moment."""
    item: dict[str, Any] = {"id": registry_id, "s": state, "t": iso(changed)}
    if unit:
        item["u"] = unit
    if area_id:
        item["a"] = area_id
    return item


def area_ids(items: Iterable[dict[str, Any]]) -> list[str]:
    """The rooms a batch names, each once, in the order they first appear."""
    seen: dict[str, None] = {}
    for item in items:
        area_id = item.get("a")
        if isinstance(area_id, str) and area_id:
            seen.setdefault(area_id, None)
    return list(seen)


def history_rows(stat_rows: Iterable[dict[str, Any]], before: datetime) -> list[dict[str, Any]]:
    """Hourly statistics rows → what Spora stores, for full hours before `before`."""
    out: list[dict[str, Any]] = []
    limit = before.timestamp()
    for row in stat_rows or ():
        start = row.get("start")
        if start is None or float(start) >= limit:
            continue
        item: dict[str, Any] = {"start": iso(datetime.fromtimestamp(float(start), tz=timezone.utc))}
        if row.get("mean") is not None:
            item["mean"] = row["mean"]
        if row.get("change") is not None:
            item["change"] = row["change"]
        if len(item) > 1:
            out.append(item)
    return out


def diff_selection(old: dict[str, str], new: dict[str, str]) -> tuple[dict[str, str], set[str]]:
    """What changed between two selections (entity_id → registry id).

    Returns the newly selected ones and the entity ids no longer selected.
    """
    added = {eid: rid for eid, rid in new.items() if eid not in old}
    removed = set(old) - set(new)
    return added, removed


# An on/off sensor keeps this many changes of a minute, then only its final state
# (Spora keeps the same number on its side).
ONOFF_PER_MINUTE = 6


class StateQueue:
    """State changes waiting to be sent. When full, the oldest are dropped.

    Not every change is sent: a newer value of the same sensor in the same minute
    replaces the waiting one for measured values and energy totals; an on/off
    sensor keeps its first 6 changes of a minute, then only its final state. A
    value already on its way (handed out by `peek`, not yet `done`) is never
    replaced.
    """

    def __init__(self, maxlen: int) -> None:
        self._items: deque[dict[str, Any]] = deque(maxlen=maxlen)
        self.dropped = 0
        self.replaced = 0
        self._on_its_way = 0

    def __len__(self) -> int:
        return len(self._items)

    def add(self, item: dict[str, Any], *, onoff: bool = False) -> None:
        minute = str(item.get("t") or "")[:16]
        same = []  # indexes of this sensor's waiting items in this minute, oldest first
        for i in range(len(self._items) - 1, self._on_its_way - 1, -1):
            other = self._items[i]
            if other.get("id") == item.get("id") and str(other.get("t") or "")[:16] == minute:
                same.append(i)
        same.reverse()
        if minute and same and (not onoff or len(same) > ONOFF_PER_MINUTE):
            self._items[same[-1]] = item  # the minute's last value, or the on/off final state
            self.replaced += 1
            return
        if len(self._items) == self._items.maxlen:
            self.dropped += 1
            self._on_its_way = max(0, self._on_its_way - 1)
        self._items.append(item)

    def peek(self, count: int) -> list[dict[str, Any]]:
        """The oldest `count` items, left in the queue until `done` (or `release`) is called."""
        taken = [self._items[i] for i in range(min(count, len(self._items)))]
        self._on_its_way = len(taken)
        return taken

    def done(self, count: int) -> None:
        """Forget the oldest `count` items (they were sent)."""
        for _ in range(min(count, len(self._items))):
            self._items.popleft()
        self._on_its_way = 0

    def release(self) -> None:
        """The send failed: the items handed out wait again, and may be replaced."""
        self._on_its_way = 0


def usable_url(url: object) -> bool:
    """Whether Spora may be reached at this address: https, or plain http inside the local network.

    The member's key travels to it, so over the internet only encrypted.
    """
    if not isinstance(url, str):
        return False
    try:
        parts = urlsplit(url)
        host = parts.hostname
    except ValueError:
        return False
    if not host:
        return False
    if parts.scheme == "https":
        return True
    if parts.scheme != "http":
        return False
    try:
        address = ip_address(host)
    except ValueError:
        return host == "localhost" or host.endswith(".local")
    return address.is_private or address.is_loopback or address.is_link_local


def revoke_url_for(token_url: str) -> str | None:
    """Where the key is handed back: the token address with `revoke` for `token`."""
    if not isinstance(token_url, str) or not token_url.endswith("/token"):
        return None
    return token_url[: -len("token")] + "revoke"


# "Last sent" (a detail of the Connection value) moves at most this often, so
# Home Assistant does not store a new state for every batch.
LAST_SENT_STEP_SECONDS = 300


def reported_last_sent(previous: datetime | None, sent: datetime | None) -> datetime | None:
    """The "last sent" time to show: the new one only when the shown one is a step old."""
    if sent is None:
        return previous
    if previous is None or (sent - previous).total_seconds() >= LAST_SENT_STEP_SECONDS:
        return sent
    return previous
