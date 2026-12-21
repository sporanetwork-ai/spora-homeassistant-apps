"""Spora's status: how many sensors are followed, and what is waiting to be sent."""

from __future__ import annotations

from typing import Any

from homeassistant.components.sensor import SensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import DOMAIN
from .entity import SporaStatusEntity


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    uploader = entry.runtime_data
    # "Last sent" is a detail of Connection; an entity of that name, if any, goes.
    registry = er.async_get(hass)
    if old := registry.async_get_entity_id("sensor", DOMAIN, f"{entry.entry_id}_last_sent"):
        registry.async_remove(old)
    async_add_entities(
        [
            SporaFollowed(uploader, entry.entry_id, "followed"),
            SporaWaiting(uploader, entry.entry_id, "waiting"),
        ]
    )


class SporaFollowed(SporaStatusEntity, SensorEntity):
    """How many of this home's sensors Spora follows.

    Its unit (in the translations) makes it a plain number for Home Assistant,
    which keeps numbers out of the Activity list.
    """

    # The list is for reading in Home Assistant; it is not kept in its history.
    _unrecorded_attributes = frozenset({"entities", "more"})

    @property
    def native_value(self) -> int:
        return self._uploader.followed

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Which entities Spora follows (the first ones; how many more)."""
        shown = self._uploader.followed_entities
        return {"entities": shown, "more": max(0, self._uploader.followed - len(shown))}


class SporaWaiting(SporaStatusEntity, SensorEntity):
    """Readings kept here while Spora cannot be reached. A plain number, like Followed."""

    @property
    def native_value(self) -> int:
        return self._uploader.waiting
