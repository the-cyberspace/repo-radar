"""Repair flow for Repo Radar: the token cannot read security alerts.

The flow offers the two real answers: give the integration a token that may
read the alerts, or stop following security alerts for this account. Both
remove the cause of the issue, so it does not come back.
"""

from __future__ import annotations

from typing import Any

from homeassistant.components.repairs import RepairsFlow, RepairsFlowResult
from homeassistant.core import HomeAssistant
from homeassistant.helpers.selector import (
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)
import probatio as vol

from .api import GitHubAuthError, GitHubError, GitHubScopeError
from .config_flow import TOKEN_URL, missing_security_scope, scope_list, validate_token
from .const import CAT_SECURITY, CONF_CATEGORIES, CONF_TOKEN, DEFAULT_CATEGORIES
from .coordinator import RepoRadarConfigEntry

TOKEN_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_TOKEN): TextSelector(
            TextSelectorConfig(type=TextSelectorType.PASSWORD)
        )
    }
)


class SecurityScopeRepairFlow(RepairsFlow):
    """Choose between a token with access and not following security alerts."""

    def __init__(self, entry: RepoRadarConfigEntry) -> None:
        """Remember the entry of the issue."""
        self._entry = entry

    @property
    def _placeholders(self) -> dict[str, str]:
        return {"account": self._entry.title, "token_url": TOKEN_URL}

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> RepairsFlowResult:
        """Explain the two choices."""
        return self.async_show_menu(
            step_id="init",
            menu_options=["new_token", "stop_following"],
            description_placeholders=self._placeholders,
        )

    async def async_step_new_token(
        self, user_input: dict[str, Any] | None = None
    ) -> RepairsFlowResult:
        """Use a token (or the same token with more scopes) that can read alerts."""
        errors: dict[str, str] = {}
        placeholders = {**self._placeholders, "scopes": "–"}
        if user_input is not None:
            token = user_input[CONF_TOKEN].strip()
            try:
                user, client = await validate_token(self.hass, token)
            except GitHubAuthError:
                errors["base"] = "invalid_auth"
            except GitHubScopeError:
                errors["base"] = "missing_scopes"
            except GitHubError:
                errors["base"] = "cannot_connect"
            else:
                if str(user["id"]) != self._entry.unique_id:
                    errors["base"] = "wrong_account"
                elif missing_security_scope(client):
                    errors["base"] = "no_security_scope"
                    placeholders["scopes"] = scope_list(client)
                else:
                    return await self._async_use_token(token)
        return self.async_show_form(
            step_id="new_token",
            data_schema=TOKEN_SCHEMA,
            errors=errors,
            description_placeholders=placeholders,
        )

    async def _async_use_token(self, token: str) -> RepairsFlowResult:
        # The stored "no access" answer belongs to the old token: forget it so
        # the next full poll asks GitHub again and the sensor is created.
        coordinator = getattr(self._entry, "runtime_data", None)
        if coordinator is not None:
            await coordinator.async_forget_security_access()
        if token != self._entry.data.get(CONF_TOKEN):
            # The update listener reloads the entry.
            self.hass.config_entries.async_update_entry(
                self._entry, data={**self._entry.data, CONF_TOKEN: token}
            )
        else:
            self.hass.config_entries.async_schedule_reload(self._entry.entry_id)
        return self.async_create_entry(data={})

    async def async_step_stop_following(
        self, user_input: dict[str, Any] | None = None
    ) -> RepairsFlowResult:
        """Switch the category off: no sensor, no requests, no issue."""
        categories = self._entry.options.get(CONF_CATEGORIES, DEFAULT_CATEGORIES)
        self.hass.config_entries.async_update_entry(
            self._entry,
            options={
                **self._entry.options,
                CONF_CATEGORIES: [c for c in categories if c != CAT_SECURITY],
            },
        )
        return self.async_create_entry(data={})


async def async_create_fix_flow(
    hass: HomeAssistant,
    issue_id: str,
    data: dict[str, str | int | float | None] | None,
) -> RepairsFlow:
    """Create the fix flow of an issue."""
    entry_id = str((data or {}).get("entry_id") or "")
    entry = hass.config_entries.async_get_entry(entry_id)
    if entry is None:
        raise ValueError(f"Unknown config entry for issue {issue_id}")
    return SecurityScopeRepairFlow(entry)
