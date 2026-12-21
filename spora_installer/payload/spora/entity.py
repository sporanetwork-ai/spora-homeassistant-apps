"""What Spora's status entities share: one "Spora" service entry, updated by the uploader."""

from __future__ import annotations

from homeassistant.const import EntityCategory
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity import Entity

from .const import DOMAIN, VERSION
from .uploader import SporaUploader


class SporaStatusEntity(Entity):
    """A read-only value about the link to Spora.

    It shows what the uploader already knows from its normal exchanges. Reading
    it never asks Spora anything, and it is never described to Spora.

    The values exist from the moment the entry is set up, so Home Assistant ends
    a linking with its "Name and assign" form (added a moment later, the dialog
    would start as a plain "Success" and change by itself).
    """

    _attr_has_entity_name = True
    _attr_should_poll = False
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, uploader: SporaUploader, entry_id: str, key: str) -> None:
        self._uploader = uploader
        self._attr_translation_key = key
        self._attr_unique_id = f"{entry_id}_{key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry_id)},
            name="Spora",
            manufacturer="Spora",
            entry_type=DeviceEntryType.SERVICE,
            sw_version=VERSION,
            # Home Assistant shows this as "Visit" on the Spora page.
            configuration_url=uploader.app_url,
        )

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(self._uploader.async_add_status_listener(self.async_write_ha_state))
