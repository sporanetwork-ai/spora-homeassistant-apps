"""Set up Spora: link the member's Spora account, pick the home – no key to type."""

from __future__ import annotations

from collections.abc import Mapping
import logging
from typing import Any, override

from homeassistant.config_entries import SOURCE_REAUTH, ConfigFlowResult
from homeassistant.helpers.config_entry_oauth2_flow import AbstractOAuth2FlowHandler
from homeassistant.helpers.service_info.hassio import HassioServiceInfo

from .const import DOMAIN
from .oauth import SporaOAuth2Implementation, spora_app_url, spora_urls

_LOGGER = logging.getLogger(__name__)


class SporaConfigFlow(AbstractOAuth2FlowHandler, domain=DOMAIN):
    """Handle linking Home Assistant to a Spora home."""

    DOMAIN = DOMAIN
    VERSION = 2

    @property
    @override
    def logger(self) -> logging.Logger:
        return _LOGGER

    @override
    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        urls = spora_urls(self.hass)
        if not urls:
            return self.async_abort(reason="not_configured")
        self.flow_impl = SporaOAuth2Implementation(self.hass, urls)
        return await self.async_step_auth(user_input)

    async def async_step_hassio(self, discovery_info: HassioServiceInfo) -> ConfigFlowResult:
        """The Spora installer announced us ("Discovered"): ask before opening Spora's page."""
        await self._async_handle_discovery_without_unique_id()
        # The name on the "Discovered" card: without one Home Assistant shows the domain, "spora".
        self.context["title_placeholders"] = {"name": "Spora"}
        return await self.async_step_hassio_confirm()

    async def async_step_hassio_confirm(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is None:
            return self.async_show_form(step_id="hassio_confirm")
        return await self.async_step_user()

    async def async_step_reauth(self, entry_data: Mapping[str, Any]) -> ConfigFlowResult:
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is None:
            return self.async_show_form(step_id="reauth_confirm")
        return await self.async_step_user()

    @override
    async def async_oauth_create_entry(self, data: dict) -> ConfigFlowResult:
        # The home comes beside the key (`home_id`), never from inside it: the
        # key's format stays Spora's to change without breaking installed
        # integrations.
        home = data["token"].get("home_id")
        if not isinstance(home, str) or not home.strip() or len(home) > 128:
            return self.async_abort(reason="oauth_error")
        home = home.strip()
        # The entry is named after the member's Spora home, so the integration's
        # page reads "<home> → Spora" and says which home this is linked to.
        name = data["token"].get("home_name")
        title = name.strip()[:80] if isinstance(name, str) and name.strip() else "Spora"
        await self.async_set_unique_id(str(home))
        if self.source == SOURCE_REAUTH:
            self._abort_if_unique_id_mismatch(reason="wrong_home")
            return self.async_update_reload_and_abort(self._get_reauth_entry(), data=data, title=title)
        self._abort_if_unique_id_configured()
        # The member's next step is in the Spora app: choosing what Spora follows.
        if app_url := spora_app_url(self.hass):
            return self.async_create_entry(
                title=title, data=data, description="open_app", description_placeholders={"app_url": app_url}
            )
        return self.async_create_entry(title=title, data=data)
