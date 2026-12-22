"""Spora — tells Spora about this home. It only reads; it never controls anything."""

from __future__ import annotations

import asyncio
import logging
from typing import Any

from aiohttp import ClientError
import voluptuous as vol

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed, ConfigEntryError, HomeAssistantError
from homeassistant.helpers import config_entry_oauth2_flow, issue_registry as ir
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.typing import ConfigType

from .api import SporaApi, SporaApiError, SporaAuthError
from .const import CLIENT_ID, CONF_APP_URL, CONF_CONNECTOR_URL, CONF_TOKEN_URL, DOMAIN, ISSUE_NO_SENSORS, URL_KEYS
from .logic import revoke_url_for, usable_url
from .oauth import SporaOAuth2Implementation, spora_app_url, spora_urls
from .uploader import SporaUploader

_LOGGER = logging.getLogger(__name__)

type SporaConfigEntry = ConfigEntry[SporaUploader]

# Spora's own status inside Home Assistant (entity.py). Read-only, and built
# from what the uploader already knows: they never make a call to Spora.
PLATFORMS: list[Platform] = [Platform.BINARY_SENSOR, Platform.SENSOR]


# The section is optional and checked by `read_urls`, never refused as a whole:
# a mistake in it must stop Spora, not send a test home to the real addresses.
CONFIG_SCHEMA = vol.Schema({vol.Optional(DOMAIN): object}, extra=vol.ALLOW_EXTRA)


def read_urls(section: Any) -> dict[str, str] | None:
    """Where Spora is, from the section in configuration.yaml; None when it cannot be used."""
    urls = {key: section.get(key) for key in URL_KEYS} if isinstance(section, dict) else {}
    if not urls or not all(usable_url(v) for v in urls.values()):
        _LOGGER.error(
            "The spora section in configuration.yaml needs %s, with https outside the local network", ", ".join(URL_KEYS)
        )
        return None
    return {key: value.rstrip("/") for key, value in urls.items()}


def read_app_url(section: Any) -> str | None:
    """The Spora app's address, when the section names one."""
    value = section.get(CONF_APP_URL) if isinstance(section, dict) else None
    return value.rstrip("/") if usable_url(value) else None


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Other addresses than Spora's own, when configuration.yaml names them."""
    if section := config.get(DOMAIN):
        data = hass.data.setdefault(DOMAIN, {})
        data["urls"] = read_urls(section)
        data["app_url"] = read_app_url(section)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: SporaConfigEntry) -> bool:
    """Start telling Spora about this home.

    Returns True: Home Assistant up to 2026.10 requires a boolean here, and
    newer versions still accept one from a custom integration.
    """
    urls = spora_urls(hass)
    if not urls:
        raise ConfigEntryError("The spora section in configuration.yaml cannot be used")
    config_entry_oauth2_flow.async_register_implementation(hass, DOMAIN, SporaOAuth2Implementation(hass, urls))
    implementation = await config_entry_oauth2_flow.async_get_config_entry_implementation(hass, entry)
    session = config_entry_oauth2_flow.OAuth2Session(hass, entry, implementation)

    async def token() -> str:
        try:
            await session.async_ensure_token_valid()
        except ConfigEntryAuthFailed as err:
            # Spora refused the renewal (disconnected, or the member left the
            # home); Home Assistant has already asked to link again.
            raise SporaAuthError("Spora refused the key", 401) from err
        except (HomeAssistantError, ClientError, TimeoutError) as err:
            raise SporaApiError(f"could not renew the key: {err}") from err
        return session.token["access_token"]

    async def renew() -> None:
        """A fresh key now, although the current one has not run out: Spora refused it.

        Home Assistant's session renews only by the clock, so the renewal is
        asked of the implementation directly and stored the way the session
        stores it. Only a refused renewal asks the member to link again.
        """
        try:
            new_token = await implementation.async_refresh_token(session.token)
        except ConfigEntryAuthFailed as err:
            raise SporaAuthError("Spora refused the key", 401) from err
        except (HomeAssistantError, ClientError, TimeoutError) as err:
            raise SporaApiError(f"could not renew the key: {err}") from err
        if not new_token.get("access_token") or not new_token.get("expires_at"):
            raise SporaApiError("the renewed key is not usable")
        hass.config_entries.async_update_entry(entry, data={**entry.data, "token": new_token})

    api = SporaApi(async_get_clientsession(hass), urls[CONF_CONNECTOR_URL], token, renew)
    uploader = SporaUploader(hass, entry, api)
    uploader.app_url = spora_app_url(hass)
    entry.runtime_data = uploader
    entry.async_on_unload(uploader.async_stop)
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    await uploader.async_start()
    return True


async def async_unload_entry(hass: HomeAssistant, entry: SporaConfigEntry) -> bool:
    """Stop. Listeners are removed through `async_on_unload`."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


HAND_BACK_TIMEOUT_SECONDS = 10


async def async_remove_entry(hass: HomeAssistant, entry: SporaConfigEntry) -> None:
    """Spora was removed from Home Assistant: hand the key back, take the notice along.

    Handing the key back tells Spora the home is no longer linked, so the Spora
    app shows Home Assistant as disconnected rather than "offline" for ever. It
    is a courtesy: when Spora cannot be reached, the removal still goes through.
    """
    ir.async_delete_issue(hass, DOMAIN, ISSUE_NO_SENSORS)
    urls = spora_urls(hass) or {}
    refresh_token = (entry.data.get("token") or {}).get("refresh_token")
    url = revoke_url_for(urls.get(CONF_TOKEN_URL, ""))
    if not url or not refresh_token:
        return
    try:
        async with asyncio.timeout(HAND_BACK_TIMEOUT_SECONDS):
            response = await async_get_clientsession(hass).post(
                url, data={"client_id": CLIENT_ID, "token": refresh_token, "token_type_hint": "refresh_token"}
            )
            response.release()
        _LOGGER.info("Spora was told this home is no longer linked (%s)", response.status)
    except Exception as err:  # noqa: BLE001 - a courtesy: nothing may stop the removal
        _LOGGER.warning("Could not tell Spora that Spora was removed here: %s", err)


async def async_migrate_entry(hass: HomeAssistant, entry: SporaConfigEntry) -> bool:
    """Entries from before linking (a typed key) cannot be carried over: link again."""
    return entry.version >= 2
