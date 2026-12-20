"""Config, reauth, reconfigure and options flows."""

from __future__ import annotations

from unittest.mock import patch

from homeassistant.config_entries import SOURCE_USER
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.repo_radar.api import (
    GitHubAuthError,
    GitHubError,
    GitHubPermissionError,
    GitHubScopeError,
    Response,
)
from custom_components.repo_radar.const import DEFAULT_CATEGORIES, DOMAIN

from .conftest import LOGIN, TOKEN, USER_ID, FakeClient


async def test_user_flow(hass: HomeAssistant, client: FakeClient) -> None:
    """A valid token creates an entry named after the login."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    assert result["type"] is FlowResultType.FORM
    with patch("custom_components.repo_radar.async_setup_entry", return_value=True):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {"token": f" {TOKEN} "}
        )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == LOGIN
    assert result["data"] == {"token": TOKEN}
    assert result["result"].unique_id == str(USER_ID)


@pytest.mark.parametrize(
    ("error", "key"),
    [
        (GitHubAuthError("x"), "invalid_auth"),
        (GitHubPermissionError("x"), "invalid_auth"),
        (GitHubError("x"), "cannot_connect"),
    ],
)
async def test_user_flow_errors(
    hass: HomeAssistant, client: FakeClient, error: Exception, key: str
) -> None:
    """Errors are shown and the user can try again."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    with patch.object(client, "get", side_effect=error):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {"token": "bad"}
        )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": key}


async def test_user_flow_empty_user(hass: HomeAssistant, client: FakeClient) -> None:
    """An answer without a user is a connection problem."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    with patch.object(client, "get", return_value=Response({})):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {"token": "x"}
        )
    assert result["errors"] == {"base": "cannot_connect"}


async def test_already_configured(
    hass: HomeAssistant, client: FakeClient, entry: MockConfigEntry
) -> None:
    """The same account can be added once."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"token": TOKEN}
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"


async def test_reauth(
    hass: HomeAssistant, client: FakeClient, entry: MockConfigEntry
) -> None:
    """A new token of the same account replaces the old one."""
    result = await entry.start_reauth_flow(hass)
    assert result["step_id"] == "reauth_confirm"
    with patch("custom_components.repo_radar.async_setup_entry", return_value=True):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {"token": "ghp_new"}
        )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reauth_successful"
    assert entry.data["token"] == "ghp_new"


async def test_reauth_wrong_account(
    hass: HomeAssistant, client: FakeClient, entry: MockConfigEntry
) -> None:
    """A token of another account is refused."""
    result = await entry.start_reauth_flow(hass)
    with patch.object(
        client, "get", return_value=Response({"id": 999, "login": "someone"})
    ):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {"token": "ghp_other"}
        )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "wrong_account"


async def test_reauth_error(
    hass: HomeAssistant, client: FakeClient, entry: MockConfigEntry
) -> None:
    """A bad token shows the form again."""
    result = await entry.start_reauth_flow(hass)
    with patch.object(client, "get", side_effect=GitHubAuthError("x")):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {"token": "bad"}
        )
    assert result["errors"] == {"base": "invalid_auth"}


async def test_reconfigure(
    hass: HomeAssistant, client: FakeClient, entry: MockConfigEntry
) -> None:
    """The token can be replaced."""
    result = await entry.start_reconfigure_flow(hass)
    assert result["step_id"] == "reconfigure"
    with patch("custom_components.repo_radar.async_setup_entry", return_value=True):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {"token": "ghp_rotated"}
        )
    assert result["reason"] == "reconfigure_successful"
    assert entry.data["token"] == "ghp_rotated"


async def test_options(
    hass: HomeAssistant, client: FakeClient, entry: MockConfigEntry
) -> None:
    """Options are stored with an integer interval."""
    with patch("custom_components.repo_radar.async_setup_entry", return_value=True):
        await hass.config_entries.async_setup(entry.entry_id)
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["type"] is FlowResultType.FORM
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            "categories": ["stars", "notifications"],
            "scan_interval": 15.0,
            "exclude_bots": False,
            "include_forks": True,
            "star_milestones": "5, 50",
        },
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert entry.options["scan_interval"] == 15
    assert entry.options["categories"] == ["stars", "notifications"]


async def test_user_flow_graphql_scope_error(
    hass: HomeAssistant, client: FakeClient
) -> None:
    """GitHub refusing the GraphQL probe for a missing scope is explained."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    with patch.object(client, "graphql", side_effect=GitHubScopeError("x")):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {"token": "x"}
        )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "missing_scopes"}


@pytest.mark.parametrize(
    "scopes",
    [frozenset({"notifications"}), frozenset({"repo"}), None],
)
async def test_user_flow_enough_scopes(
    hass: HomeAssistant, client: FakeClient, scopes: frozenset[str] | None
) -> None:
    """Tokens that can read the inbox, and fine-grained tokens, need no hint."""
    client.scopes = scopes
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    with patch("custom_components.repo_radar.async_setup_entry", return_value=True):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {"token": TOKEN}
        )
    assert result["type"] is FlowResultType.CREATE_ENTRY


async def test_user_flow_missing_scope_accept(
    hass: HomeAssistant, client: FakeClient
) -> None:
    """A classic token without `notifications` shows a hint; continuing works."""
    client.scopes = frozenset({"read:user"})
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"token": TOKEN}
    )
    assert result["type"] is FlowResultType.MENU
    assert result["step_id"] == "missing_scopes"
    assert result["menu_options"] == ["accept_scopes", "new_token"]
    assert result["description_placeholders"]["scopes"] == "`read:user`"
    with patch("custom_components.repo_radar.async_setup_entry", return_value=True):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {"next_step_id": "accept_scopes"}
        )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"] == {"token": TOKEN}


async def test_user_flow_missing_scope_new_token(
    hass: HomeAssistant, client: FakeClient
) -> None:
    """The hint lets the user enter another token."""
    client.scopes = frozenset()
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"token": TOKEN}
    )
    assert result["description_placeholders"]["scopes"] == "–"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"next_step_id": "new_token"}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "user"


async def test_reconfigure_missing_scope(
    hass: HomeAssistant, client: FakeClient, entry: MockConfigEntry
) -> None:
    """Reconfigure shows the hint too; going back and continuing both work."""
    client.scopes = frozenset()
    result = await entry.start_reconfigure_flow(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"token": "ghp_narrow"}
    )
    assert result["step_id"] == "missing_scopes"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"next_step_id": "new_token"}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "reconfigure"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"token": "ghp_narrow"}
    )
    with patch("custom_components.repo_radar.async_setup_entry", return_value=True):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {"next_step_id": "accept_scopes"}
        )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    assert entry.data["token"] == "ghp_narrow"


@pytest.mark.parametrize(
    ("scopes", "security"),
    [
        (frozenset({"notifications"}), False),
        (frozenset({"notifications", "security_events"}), True),
        (frozenset({"notifications", "public_repo"}), True),
        (frozenset({"notifications", "repo"}), True),
        (None, True),
    ],
)
async def test_user_flow_security_choice(
    hass: HomeAssistant,
    client: FakeClient,
    scopes: frozenset[str] | None,
    security: bool,
) -> None:
    """A new entry follows security alerts only when the token can read them."""
    client.scopes = scopes
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    with patch("custom_components.repo_radar.async_setup_entry", return_value=True):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {"token": TOKEN}
        )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    options = result["result"].options
    if security:
        assert options == {}
    else:
        assert options == {
            "categories": [c for c in DEFAULT_CATEGORIES if c != "security"]
        }


async def test_missing_inbox_and_security_scope(
    hass: HomeAssistant, client: FakeClient
) -> None:
    """Continuing after the inbox hint also leaves security alerts off."""
    client.scopes = frozenset()
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"token": TOKEN}
    )
    with patch("custom_components.repo_radar.async_setup_entry", return_value=True):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {"next_step_id": "accept_scopes"}
        )
    assert "security" not in result["result"].options["categories"]


async def test_reconfigure_keeps_categories(
    hass: HomeAssistant, client: FakeClient, entry: MockConfigEntry
) -> None:
    """Replacing the token never changes the chosen categories."""
    client.scopes = frozenset({"notifications"})
    before = list(entry.options["categories"])
    result = await entry.start_reconfigure_flow(hass)
    with patch("custom_components.repo_radar.async_setup_entry", return_value=True):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {"token": "ghp_rotated"}
        )
    assert result["reason"] == "reconfigure_successful"
    assert entry.options["categories"] == before
