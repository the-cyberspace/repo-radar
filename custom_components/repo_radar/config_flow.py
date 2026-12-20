"""Config flow for Repo Radar."""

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
from .api import (
    GitHubAuthError,
    GitHubClient,
    GitHubError,
    GitHubPermissionError,
    GitHubScopeError,
)
from .const import (
    CAT_SECURITY,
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
    SECURITY_SCOPES,
)

TOKEN_URL = "https://github.com/settings/tokens"
TOKEN_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_TOKEN): TextSelector(
            TextSelectorConfig(type=TextSelectorType.PASSWORD)
        )
    }
)


# The smallest GraphQL query that reads what the integration reads: the
# account and its own repositories.
PROBE_QUERY = (
    "query { viewer { login "
    "repositories(first: 1, ownerAffiliations: OWNER) { totalCount } } }"
)
# A classic token without one of these cannot read the notification inbox.
INBOX_SCOPES = frozenset({"notifications", "repo"})


async def validate_token(hass: Any, token: str) -> tuple[dict[str, Any], GitHubClient]:
    """Read /user and probe GraphQL with the token; raise on errors."""
    client = GitHubClient(
        async_get_clientsession(hass), token.strip(), await async_user_agent(hass)
    )
    resp = await client.get("/user")
    user = resp.data or {}
    if not user.get("id") or not user.get("login"):
        raise GitHubError("no user")
    await client.graphql(PROBE_QUERY)
    return user, client


def _missing_inbox_scope(client: GitHubClient) -> bool:
    """Return True for a classic token that cannot read the notification inbox."""
    return client.scopes is not None and not client.scopes & INBOX_SCOPES


def missing_security_scope(client: GitHubClient) -> bool:
    """Return True for a classic token that cannot read security alerts.

    A fine-grained token shows no scopes; whether it may read the alerts only
    shows when the integration asks for them.
    """
    return client.scopes is not None and not client.scopes & SECURITY_SCOPES


def scope_list(client: GitHubClient) -> str:
    """Return the granted scopes for display."""
    return ", ".join(f"`{s}`" for s in sorted(client.scopes or ())) or "–"


class RepoRadarConfigFlow(ConfigFlow, domain=DOMAIN):
    """Set up one GitHub account."""

    VERSION = 1

    def __init__(self) -> None:
        """Initialise the flow."""
        # Step that asked for the token, the token and its user, kept while the
        # missing-scope hint is shown.
        self._pending: tuple[str, str, dict[str, Any]] | None = None
        self._granted = ""
        # Whether a new entry follows security alerts: only when the token can.
        self._security = True

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> RepoRadarOptionsFlow:
        """Return the options flow."""
        return RepoRadarOptionsFlow()

    async def _check(
        self, token: str
    ) -> tuple[dict[str, Any] | None, GitHubClient | None, dict[str, str]]:
        errors: dict[str, str] = {}
        try:
            user, client = await validate_token(self.hass, token)
        except GitHubAuthError:
            errors["base"] = "invalid_auth"
        except GitHubScopeError:
            errors["base"] = "missing_scopes"
        except GitHubPermissionError:
            errors["base"] = "invalid_auth"
        except GitHubError:
            errors["base"] = "cannot_connect"
        else:
            return user, client, errors
        return None, None, errors

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask for a personal access token."""
        errors: dict[str, str] = {}
        if user_input is not None:
            token = user_input[CONF_TOKEN].strip()
            user, client, errors = await self._check(token)
            if user is not None and client is not None:
                await self.async_set_unique_id(str(user["id"]))
                self._abort_if_unique_id_configured()
                self._security = not missing_security_scope(client)
                if _missing_inbox_scope(client):
                    return self._show_scope_hint("user", token, user, client)
                return self._finish("user", token, user)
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

    def _entry(self, step_id: str) -> ConfigEntry:
        return (
            self._get_reauth_entry()
            if step_id == "reauth_confirm"
            else self._get_reconfigure_entry()
        )

    async def _replace_token(
        self, step_id: str, user_input: dict[str, Any] | None
    ) -> ConfigFlowResult:
        entry = self._entry(step_id)
        errors: dict[str, str] = {}
        if user_input is not None:
            token = user_input[CONF_TOKEN].strip()
            user, client, errors = await self._check(token)
            if user is not None and client is not None:
                await self.async_set_unique_id(str(user["id"]))
                self._abort_if_unique_id_mismatch(reason="wrong_account")
                if _missing_inbox_scope(client):
                    return self._show_scope_hint(step_id, token, user, client)
                return self._finish(step_id, token, user)
        return self.async_show_form(
            step_id=step_id,
            data_schema=TOKEN_SCHEMA,
            errors=errors,
            description_placeholders={"token_url": TOKEN_URL, "account": entry.title},
        )

    def _show_scope_hint(
        self, step_id: str, token: str, user: dict[str, Any], client: GitHubClient
    ) -> ConfigFlowResult:
        """Remember the token and explain what it cannot do."""
        self._pending = (step_id, token, user)
        self._granted = scope_list(client)
        return self._scope_menu()

    async def async_step_missing_scopes(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Explain what a classic token without `notifications` cannot do."""
        return self._scope_menu()

    def _scope_menu(self) -> ConfigFlowResult:
        return self.async_show_menu(
            step_id="missing_scopes",
            menu_options=["accept_scopes", "new_token"],
            description_placeholders={
                "scopes": self._granted,
                "token_url": TOKEN_URL,
            },
        )

    async def async_step_accept_scopes(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Use the token without the notification inbox."""
        assert self._pending is not None
        step_id, token, user = self._pending
        return self._finish(step_id, token, user)

    async def async_step_new_token(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Go back and ask for another token."""
        assert self._pending is not None
        step_id = self._pending[0]
        self._pending = None
        if step_id == "user":
            return await self.async_step_user()
        return await self._replace_token(step_id, None)

    def _finish(
        self, step_id: str, token: str, user: dict[str, Any]
    ) -> ConfigFlowResult:
        if step_id == "user":
            # A token that cannot read security alerts starts without the
            # category: no sensor without data and no repair issue. It can be
            # switched on in the options once the token may read the alerts.
            options = (
                {}
                if self._security
                else {
                    CONF_CATEGORIES: [
                        c for c in DEFAULT_CATEGORIES if c != CAT_SECURITY
                    ]
                }
            )
            return self.async_create_entry(
                title=user["login"], data={CONF_TOKEN: token}, options=options
            )
        return self.async_update_reload_and_abort(
            self._entry(step_id), data_updates={CONF_TOKEN: token}
        )


class RepoRadarOptionsFlow(OptionsFlow):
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
