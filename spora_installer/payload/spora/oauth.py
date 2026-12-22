"""Linking a Spora account: Home Assistant's own sign-in step, with PKCE and no secret."""

from __future__ import annotations

from typing import override

from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed, HomeAssistantError
from homeassistant.helpers import config_entry_oauth2_flow

from .const import CLIENT_ID, CONF_AUTHORIZE_URL, CONF_TOKEN_URL, DOMAIN, SPORA_APP_URL, SPORA_URLS


def spora_urls(hass: HomeAssistant) -> dict[str, str] | None:
    """Where Spora is: its own addresses, or those configuration.yaml names; None when those cannot be used.

    Home Assistant may start the linking step before `async_setup` ran (no
    section, nothing linked yet): then nothing is stored, and Spora's own apply.
    """
    data = hass.data.get(DOMAIN, {})
    return data["urls"] if "urls" in data else SPORA_URLS


def spora_app_url(hass: HomeAssistant) -> str | None:
    """The Spora app; none when configuration.yaml names other addresses but no app."""
    data = hass.data.get(DOMAIN, {})
    return data["app_url"] if "app_url" in data else SPORA_APP_URL


# What Spora's key address answers when it refuses a renewal for good: 400
# (the link is gone: disconnected, or the member left the home) and 401.
LINK_AGAIN_STATUSES = (400, 401)


class SporaRenewalLater(HomeAssistantError):
    """The key was not renewed, and not because Spora refused it: tried again later."""


class SporaOAuth2Implementation(config_entry_oauth2_flow.LocalOAuth2ImplementationWithPkce):
    """Spora's linking step."""

    def __init__(self, hass: HomeAssistant, urls: dict[str, str]) -> None:
        super().__init__(hass, DOMAIN, CLIENT_ID, urls[CONF_AUTHORIZE_URL], urls[CONF_TOKEN_URL])

    @override
    async def async_refresh_token(self, token: dict) -> dict:
        """Renew the key; only Spora's own refusal asks the member to link again.

        Home Assistant asks to link again for any 4xx answer. A 403 or 404 can
        come from what sits in front of Spora (an address being moved, a
        network's filter), never from Spora's refusal: one of those must not
        unlink every home. It is tried again like an answer that never came.
        """
        try:
            return await super().async_refresh_token(token)
        except ConfigEntryAuthFailed as err:
            status = getattr(err, "status", None)
            if status in LINK_AGAIN_STATUSES:
                raise
            raise SporaRenewalLater(f"Spora's key address answered {status}") from err

    @property
    @override
    def name(self) -> str:
        return "Spora"

