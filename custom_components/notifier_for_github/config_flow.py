"""Config flow for Notifier for GitHub."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlow,
)
from homeassistant.core import callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    BooleanSelector,
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)
import probatio as vol

from . import async_user_agent
from .api import GitHubAuthError, GitHubClient, GitHubError, GitHubPermissionError
from .const import (
    CATEGORIES,
    CONF_CATEGORIES,
    CONF_EXCLUDE_BOTS,
    CONF_INCLUDE_FORKS,
    CONF_SCAN_INTERVAL,
    CONF_STAR_MILESTONES,
    CONF_TOKEN,
    DEFAULT_CATEGORIES,
    DEFAULT_SCAN_INTERVAL,
    DEFAULT_STAR_MILESTONES,
    DOMAIN,
    MAX_SCAN_INTERVAL,
    MIN_SCAN_INTERVAL,
)

TOKEN_URL = "https://github.com/settings/tokens"
TOKEN_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_TOKEN): TextSelector(
            TextSelectorConfig(type=TextSelectorType.PASSWORD)
        )
    }
)


async def _validate(hass: Any, token: str) -> tuple[dict[str, Any], GitHubClient]:
    """Read /user with the token; raise on errors."""
    client = GitHubClient(
        async_get_clientsession(hass), token.strip(), await async_user_agent(hass)
    )
    resp = await client.get("/user")
    user = resp.data or {}
    if not user.get("id") or not user.get("login"):
        raise GitHubError("no user")
    return user, client


class NotifierConfigFlow(ConfigFlow, domain=DOMAIN):
    """Set up one GitHub account."""

    VERSION = 1

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> NotifierOptionsFlow:
        """Return the options flow."""
        return NotifierOptionsFlow()

    async def _check(self, token: str) -> tuple[dict[str, Any] | None, dict[str, str]]:
        errors: dict[str, str] = {}
        try:
            user, _ = await _validate(self.hass, token)
        except GitHubAuthError:
            errors["base"] = "invalid_auth"
        except GitHubPermissionError:
            errors["base"] = "invalid_auth"
        except GitHubError:
            errors["base"] = "cannot_connect"
        else:
            return user, errors
        return None, errors

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask for a personal access token."""
        errors: dict[str, str] = {}
        if user_input is not None:
            user, errors = await self._check(user_input[CONF_TOKEN])
            if user is not None:
                await self.async_set_unique_id(str(user["id"]))
                self._abort_if_unique_id_configured()
                return self.async_create_entry(
                    title=user["login"],
                    data={CONF_TOKEN: user_input[CONF_TOKEN].strip()},
                )
        return self.async_show_form(
            step_id="user",
            data_schema=TOKEN_SCHEMA,
            errors=errors,
            description_placeholders={"token_url": TOKEN_URL},
        )

    async def async_step_reauth(
        self, entry_data: Mapping[str, Any]
    ) -> ConfigFlowResult:
        """Start re-authentication when the token stopped working."""
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask for a new token for the same account."""
        return await self._replace_token("reauth_confirm", user_input)

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Replace the token (for example before it expires)."""
        return await self._replace_token("reconfigure", user_input)

    async def _replace_token(
        self, step_id: str, user_input: dict[str, Any] | None
    ) -> ConfigFlowResult:
        entry = (
            self._get_reauth_entry()
            if step_id == "reauth_confirm"
            else self._get_reconfigure_entry()
        )
        errors: dict[str, str] = {}
        if user_input is not None:
            user, errors = await self._check(user_input[CONF_TOKEN])
            if user is not None:
                await self.async_set_unique_id(str(user["id"]))
                self._abort_if_unique_id_mismatch(reason="wrong_account")
                return self.async_update_reload_and_abort(
                    entry, data_updates={CONF_TOKEN: user_input[CONF_TOKEN].strip()}
                )
        return self.async_show_form(
            step_id=step_id,
            data_schema=TOKEN_SCHEMA,
            errors=errors,
            description_placeholders={"token_url": TOKEN_URL, "account": entry.title},
        )


class NotifierOptionsFlow(OptionsFlow):
    """Choose what to watch and how often."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Show the options."""
        if user_input is not None:
            user_input[CONF_SCAN_INTERVAL] = int(user_input[CONF_SCAN_INTERVAL])
            return self.async_create_entry(data=user_input)
        opts = self.config_entry.options
        schema = vol.Schema(
            {
                vol.Required(
                    CONF_CATEGORIES,
                    default=list(opts.get(CONF_CATEGORIES, DEFAULT_CATEGORIES)),
                ): SelectSelector(
                    SelectSelectorConfig(
                        options=CATEGORIES,
                        multiple=True,
                        mode=SelectSelectorMode.LIST,
                        translation_key=CONF_CATEGORIES,
                    )
                ),
                vol.Required(
                    CONF_SCAN_INTERVAL,
                    default=opts.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL),
                ): NumberSelector(
                    NumberSelectorConfig(
                        min=MIN_SCAN_INTERVAL,
                        max=MAX_SCAN_INTERVAL,
                        step=1,
                        mode=NumberSelectorMode.BOX,
                        unit_of_measurement="min",
                    )
                ),
                vol.Required(
                    CONF_EXCLUDE_BOTS, default=opts.get(CONF_EXCLUDE_BOTS, True)
                ): BooleanSelector(),
                vol.Required(
                    CONF_INCLUDE_FORKS, default=opts.get(CONF_INCLUDE_FORKS, False)
                ): BooleanSelector(),
                vol.Required(
                    CONF_STAR_MILESTONES,
                    default=opts.get(CONF_STAR_MILESTONES, DEFAULT_STAR_MILESTONES),
                ): TextSelector(),
            }
        )
        return self.async_show_form(step_id="init", data_schema=schema)
