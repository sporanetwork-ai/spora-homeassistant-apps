"""Linking a Spora account: Home Assistant's own sign-in step, with PKCE and no secret."""

from __future__ import annotations

from typing import override

from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_entry_oauth2_flow

from .const import CLIENT_ID, CONF_AUTHORIZE_URL, CONF_TOKEN_URL, DOMAIN


class SporaOAuth2Implementation(config_entry_oauth2_flow.LocalOAuth2ImplementationWithPkce):
    """Spora's linking step."""

    def __init__(self, hass: HomeAssistant, urls: dict[str, str]) -> None:
        super().__init__(hass, DOMAIN, CLIENT_ID, urls[CONF_AUTHORIZE_URL], urls[CONF_TOKEN_URL])

    @property
    @override
    def name(self) -> str:
        return "Spora"

