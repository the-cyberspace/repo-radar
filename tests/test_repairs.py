"""Repair issue and fix flow for a token without access to security alerts."""

from __future__ import annotations

from datetime import timedelta
from typing import Any
from unittest.mock import patch

from freezegun.api import FrozenDateTimeFactory
from homeassistant.components.repairs import repairs_flow_manager
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import entity_registry as er, issue_registry as ir
from homeassistant.setup import async_setup_component
import pytest
from pytest_homeassistant.common import (
    MockConfigEntry,
    async_fire_time_changed,
)

from custom_components.repo_radar.api import GitHubAuthError, GitHubError
from custom_components.repo_radar.const import DOMAIN
from custom_components.repo_radar.repairs import async_create_fix_flow

from .conftest import TOKEN, FakeClient, Scenario

SENSOR_UID = "1234567_security_alerts"
DENIED = {"dependabot", "code-scanning", "secret-scanning"}


async def setup_denied(
    hass: HomeAssistant,
    entry: MockConfigEntry,
    scenario: Scenario,
    freezer: FrozenDateTimeFactory,
) -> str:
    """Set up with a token that cannot read security alerts; return the issue id."""
    assert await async_setup_component(hass, "repairs", {})
    hass.config_entries.async_update_entry(
        entry, options={"categories": ["stars", "security"]}
    )
    scenario.denied.update(DENIED)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    freezer.tick(timedelta(seconds=30))
    async_fire_time_changed(hass)
    await hass.async_block_till_done(wait_background_tasks=True)
    issue_id = f"missing_security_scope_{entry.entry_id}"
    issue = ir.async_get(hass).async_get_issue(DOMAIN, issue_id)
    assert issue is not None
    assert issue.is_fixable
    assert issue.data == {"entry_id": entry.entry_id}
    return issue_id


async def start_fix(hass: HomeAssistant, issue_id: str) -> dict[str, Any]:
    """Start the fix flow as the frontend does."""
    manager = repairs_flow_manager(hass)
    assert manager is not None
    result = await manager.async_init(DOMAIN, context={"issue_id": issue_id})
    assert result["type"] is FlowResultType.MENU
    assert result["step_id"] == "init"
    assert result["menu_options"] == ["new_token", "stop_following"]
    assert result["description_placeholders"]["account"] == entry_title(hass)
    return result


def entry_title(hass: HomeAssistant) -> str:
    """Return the title of the only entry."""
    return hass.config_entries.async_entries(DOMAIN)[0].title


async def test_stop_following(
    hass: HomeAssistant,
    entry: MockConfigEntry,
    client: FakeClient,
    scenario: Scenario,
    freezer: FrozenDateTimeFactory,
) -> None:
    """Choosing not to follow switches the category off; the issue stays away."""
    issue_id = await setup_denied(hass, entry, scenario, freezer)
    result = await start_fix(hass, issue_id)
    manager = repairs_flow_manager(hass)
    assert manager is not None
    result = await manager.async_configure(
        result["flow_id"], {"next_step_id": "stop_following"}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done(wait_background_tasks=True)
    assert entry.options["categories"] == ["stars"]
    assert entry.state is ConfigEntryState.LOADED
    issues = ir.async_get(hass)
    registry = er.async_get(hass)
    assert issues.async_get_issue(DOMAIN, issue_id) is None
    assert registry.async_get_entity_id("sensor", DOMAIN, SENSOR_UID) is None
    assert registry.async_get_entity_id("event", DOMAIN, "1234567_security") is None

    # Polls and a reload (restart) do not bring it back, and no alerts are asked.
    scenario.calls.clear()
    await entry.runtime_data.async_refresh()
    await hass.async_block_till_done(wait_background_tasks=True)
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    freezer.tick(timedelta(seconds=30))
    async_fire_time_changed(hass)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert issues.async_get_issue(DOMAIN, issue_id) is None
    assert registry.async_get_entity_id("sensor", DOMAIN, SENSOR_UID) is None
    assert not [c for c in scenario.calls if "/alerts" in c]


async def test_new_token_with_access(
    hass: HomeAssistant,
    entry: MockConfigEntry,
    client: FakeClient,
    scenario: Scenario,
    freezer: FrozenDateTimeFactory,
) -> None:
    """A token that can read alerts fixes the issue and brings the sensor back."""
    issue_id = await setup_denied(hass, entry, scenario, freezer)
    result = await start_fix(hass, issue_id)
    manager = repairs_flow_manager(hass)
    assert manager is not None
    result = await manager.async_configure(
        result["flow_id"], {"next_step_id": "new_token"}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "new_token"

    # Still only `notifications`: explained, nothing changes.
    client.scopes = frozenset({"notifications"})
    result = await manager.async_configure(result["flow_id"], {"token": "ghp_narrow"})
    assert result["errors"] == {"base": "no_security_scope"}
    assert result["description_placeholders"]["scopes"] == "`notifications`"
    assert entry.data["token"] == TOKEN

    # A token with `security_events`: stored, the answer is asked again.
    client.scopes = frozenset({"notifications", "security_events"})
    scenario.denied.clear()
    result = await manager.async_configure(result["flow_id"], {"token": " ghp_wide "})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done(wait_background_tasks=True)
    assert entry.data["token"] == "ghp_wide"
    assert entry.options["categories"] == ["stars", "security"]
    issues = ir.async_get(hass)
    registry = er.async_get(hass)
    assert issues.async_get_issue(DOMAIN, issue_id) is None
    # The light poll after the reload no longer knows "no access": no issue.
    assert entry.runtime_data.collector.security_available is None
    freezer.tick(timedelta(seconds=30))
    async_fire_time_changed(hass)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert entry.runtime_data.collector.security_available is True
    assert issues.async_get_issue(DOMAIN, issue_id) is None
    eid = registry.async_get_entity_id("sensor", DOMAIN, SENSOR_UID)
    assert eid is not None
    assert hass.states.get(eid).state == "0"


async def test_same_token_after_adding_scope(
    hass: HomeAssistant,
    entry: MockConfigEntry,
    client: FakeClient,
    scenario: Scenario,
    freezer: FrozenDateTimeFactory,
) -> None:
    """The same classic token after adding the scope on GitHub reloads the entry."""
    issue_id = await setup_denied(hass, entry, scenario, freezer)
    result = await start_fix(hass, issue_id)
    manager = repairs_flow_manager(hass)
    assert manager is not None
    result = await manager.async_configure(
        result["flow_id"], {"next_step_id": "new_token"}
    )
    scenario.denied.clear()
    with patch.object(
        hass.config_entries, "async_schedule_reload", wraps=None
    ) as reload:
        result = await manager.async_configure(result["flow_id"], {"token": TOKEN})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    reload.assert_called_once_with(entry.entry_id)
    assert entry.runtime_data.collector.security_available is None
    assert entry.runtime_data.collector.state["security_at"] == 0


@pytest.mark.parametrize(
    ("error", "key"),
    [
        (GitHubAuthError("x"), "invalid_auth"),
        (GitHubError("x"), "cannot_connect"),
    ],
)
async def test_new_token_errors(
    hass: HomeAssistant,
    entry: MockConfigEntry,
    client: FakeClient,
    scenario: Scenario,
    freezer: FrozenDateTimeFactory,
    error: Exception,
    key: str,
) -> None:
    """Errors are shown in the form."""
    issue_id = await setup_denied(hass, entry, scenario, freezer)
    result = await start_fix(hass, issue_id)
    manager = repairs_flow_manager(hass)
    assert manager is not None
    result = await manager.async_configure(
        result["flow_id"], {"next_step_id": "new_token"}
    )
    with patch.object(client, "get", side_effect=error):
        result = await manager.async_configure(result["flow_id"], {"token": "x"})
    assert result["errors"] == {"base": key}


async def test_new_token_other_account(
    hass: HomeAssistant,
    entry: MockConfigEntry,
    client: FakeClient,
    scenario: Scenario,
    freezer: FrozenDateTimeFactory,
) -> None:
    """A token of another account is refused."""
    issue_id = await setup_denied(hass, entry, scenario, freezer)
    result = await start_fix(hass, issue_id)
    manager = repairs_flow_manager(hass)
    assert manager is not None
    result = await manager.async_configure(
        result["flow_id"], {"next_step_id": "new_token"}
    )
    hass.config_entries.async_update_entry(entry, unique_id="999")
    result = await manager.async_configure(result["flow_id"], {"token": "ghp_other"})
    assert result["errors"] == {"base": "wrong_account"}


async def test_fix_flow_unknown_entry(hass: HomeAssistant) -> None:
    """An issue without a known entry cannot be fixed."""
    with pytest.raises(ValueError, match="Unknown config entry"):
        await async_create_fix_flow(hass, "x", {"entry_id": "gone"})
