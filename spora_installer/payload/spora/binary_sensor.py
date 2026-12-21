"""Spora's status: is the link to Spora working."""

from __future__ import annotations

from typing import Any

from homeassistant.components.binary_sensor import BinarySensorDeviceClass, BinarySensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .entity import SporaStatusEntity


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    async_add_entities([SporaConnection(entry.runtime_data, entry.entry_id, "connection")])


class SporaConnection(SporaStatusEntity, BinarySensorEntity):
    """On when the last exchange with Spora succeeded. At most one heartbeat old."""

    _attr_device_class = BinarySensorDeviceClass.CONNECTIVITY
    # "Last sent" is a detail here, not a value of its own: as a value it wrote a
    # line into Home Assistant's Activity list for every change. It is not stored
    # in Home Assistant's history either.
    _unrecorded_attributes = frozenset({"last_sent", "problem", "refused"})

    @property
    def is_on(self) -> bool | None:
        return self._uploader.connected

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Last sent; what is wrong, as a fixed code (key_refused, update_required,
        slowed_down, description_refused); how many messages Spora refused for good."""
        sent = self._uploader.last_sent
        return {
            "last_sent": sent.isoformat() if sent else None,
            "problem": self._uploader.problem,
            "refused": self._uploader.refused_messages,
        }
