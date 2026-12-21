"""Describe the home to Spora: what Home Assistant already knows, as it is.

Each read of something Home Assistant does not promise to keep stable (the
energy setup above all) is fenced: if it fails, the rest is still sent and
`missing_parts` says what is not there.

A sensor is known to Spora by its fingerprint (logic.fingerprint), which stays
the same after a rename, a reinstall or a restore; its entity id and its
device's id are sent too, as the README says.
"""

from __future__ import annotations

import copy
import logging
from typing import Any
import uuid

from homeassistant.const import __version__ as HA_VERSION
from homeassistant.core import HomeAssistant
from homeassistant.helpers import (
    area_registry as ar,
    device_registry as dr,
    entity_registry as er,
    floor_registry as fr,
)
from homeassistant.loader import async_get_integration

from .const import DESCRIBE_MAX_SENSORS, DESCRIBE_PAGE_SIZE, DOMAIN, VERSION
from .logic import description_pages, device_record, fingerprint, is_group, is_v1_kind

_LOGGER = logging.getLogger(__name__)


async def _energy_setup(hass: HomeAssistant) -> tuple[dict[str, Any] | None, str | None]:
    """The member's energy setup, raw, or why it could not be read."""
    try:
        from homeassistant.components.energy.data import async_get_manager  # noqa: PLC0415

        manager = await async_get_manager(hass)
        data = manager.data
        return (copy.deepcopy(dict(data)) if data is not None else None), None
    except Exception as err:  # noqa: BLE001 - never let this stop the description
        _LOGGER.warning("Could not read the energy setup: %s", err)
        return None, type(err).__name__


async def _type_labels(hass: HomeAssistant, domains: set[str]) -> dict[str, tuple[str | None, bool | None]]:
    """Home Assistant's own label for each integration (helper, device, hub…) and
    whether it ships with Home Assistant. (None, None) when it cannot be read."""
    out: dict[str, tuple[str | None, bool | None]] = {}
    for domain in sorted(domains):
        try:
            integration = await async_get_integration(hass, domain)
            out[domain] = (str(integration.integration_type), bool(integration.is_built_in))
        except Exception as err:  # noqa: BLE001 - a label is a bonus, never a blocker
            _LOGGER.debug("Could not read the type of %s: %s", domain, err)
            out[domain] = (None, None)
    return out


def _integration_of(hass: HomeAssistant, device: Any) -> str | None:
    entry_id = getattr(device, "config_entry_id", None)
    if entry_id is None:
        return None
    entry = hass.config_entries.async_get_entry(entry_id)
    return entry.domain if entry else None


async def async_build_description(hass: HomeAssistant) -> list[dict[str, Any]]:
    """The home's description, as the pages to send."""
    ent_reg = er.async_get(hass)
    dev_reg = dr.async_get(hass)
    missing: list[str] = []

    entities: list[dict[str, Any]] = []
    device_ids: set[str] = set()
    for entry in ent_reg.entities.values():
        if entry.platform == DOMAIN:
            continue  # Spora's own status entities say nothing about the home
        device_class = entry.device_class or entry.original_device_class
        if not is_v1_kind(entry.domain, device_class):
            continue
        if not entry.unique_id:
            continue  # without a unique ID there is no lasting name for it
        state = hass.states.get(entry.entity_id)
        attributes = state.attributes if state else {}
        state_class = (entry.capabilities or {}).get("state_class")
        if entry.device_id:
            device_ids.add(entry.device_id)
        entities.append(
            {
                "id": fingerprint(entry.domain, entry.platform, str(entry.unique_id)),
                "entity_id": entry.entity_id,
                "domain": entry.domain,
                "integration": entry.platform,
                "name": (state.name if state else None) or entry.name or entry.original_name or entry.entity_id,
                "device_id": entry.device_id,
                "area_id": entry.area_id,
                "device_class": device_class,
                "unit": entry.unit_of_measurement or attributes.get("unit_of_measurement"),
                "state_class": str(state_class) if state_class else None,
                "entity_category": str(entry.entity_category) if entry.entity_category else None,
                "hidden": entry.hidden_by is not None,
                "disabled": entry.disabled_by is not None,
                "group": is_group(attributes),
                "has_statistics": state_class is not None,
            }
        )

    labels = await _type_labels(hass, {e["integration"] for e in entities if e["integration"]})
    for entity in entities:
        entity["integration_type"], entity["built_in"] = labels.get(entity["integration"], (None, None))

    devices: dict[str, dict[str, Any]] = {}
    for device_id in sorted(device_ids):
        device = dev_reg.async_get(device_id)
        if device is None:
            continue
        entry_type = getattr(device, "entry_type", None)
        devices[device.id] = (
            device_record(
                device_id=device.id,
                integration=_integration_of(hass, device),
                name=device.name_by_user or device.name,
                manufacturer=getattr(device, "manufacturer", None),
                model=getattr(device, "model", None),
                area_id=device.area_id,
                entry_type=str(entry_type) if entry_type else None,
                identifiers=device.identifiers,
            )
        )

    try:
        areas = [
            {"id": a.id, "name": a.name, "floor_id": a.floor_id}
            for a in ar.async_get(hass).async_list_areas()
        ]
        floors = [
            {"id": f.floor_id, "name": f.name, "level": f.level}
            for f in fr.async_get(hass).async_list_floors()
        ]
    except Exception as err:  # noqa: BLE001
        _LOGGER.warning("Could not read rooms and floors: %s", err)
        areas, floors = [], []
        missing.append("rooms")

    energy, energy_error = await _energy_setup(hass)
    if energy_error:
        missing.append("energy")

    run = uuid.uuid4().hex
    chunks, total = description_pages(entities, devices, size=DESCRIBE_PAGE_SIZE, limit=DESCRIBE_MAX_SENSORS)
    if total > DESCRIBE_MAX_SENSORS:
        _LOGGER.warning("This home has %d sensors Spora can read; it is told about the first %d", total, DESCRIBE_MAX_SENSORS)
    return [
        {
            "schema": 1,
            "run": run,
            "page": index + 1,
            "pages": len(chunks),
            "ha": {
                "version": HA_VERSION,
                "integration": VERSION,
                "time_zone": hass.config.time_zone,
                "unit_temperature": hass.config.units.temperature_unit,
            },
            "energy": energy,
            "energy_error": energy_error,
            "missing_parts": missing,
            "total": total,
            "areas": areas,
            "floors": floors,
            "devices": page_devices,
            "entities": chunk,
        }
        for index, (chunk, page_devices) in enumerate(chunks)
    ]
