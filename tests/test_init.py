"""Setup errors, diagnostics, removal and translations."""

from __future__ import annotations

import asyncio
from datetime import timedelta
import json
from pathlib import Path
import re
from typing import Any
from unittest.mock import patch

from freezegun.api import FrozenDateTimeFactory
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
import pytest
from pytest_homeassistant.common import MockConfigEntry, async_fire_time_changed
from pytest_homeassistant.components.diagnostics import (
    get_diagnostics_for_config_entry,
)
from pytest_homeassistant.typing import ClientSessionGenerator

from custom_components.repo_radar.api import (
    GitHubAuthError,
    GitHubError,
    GitHubRateLimitError,
)
from custom_components.repo_radar.const import START_RETRY
from custom_components.repo_radar.coordinator import parse_milestones, summary

from .conftest import TOKEN, FakeClient, Scenario

COMP = Path(__file__).parent.parent / "custom_components" / "repo_radar"


async def test_auth_error_starts_reauth(
    hass: HomeAssistant, entry: MockConfigEntry, client: FakeClient
) -> None:
    """A rejected token sets up a reauth flow."""
    with patch.object(client, "get", side_effect=GitHubAuthError("x")):
        await hass.config_entries.async_setup(entry.entry_id)
    assert entry.state is ConfigEntryState.SETUP_ERROR
    assert any(
        f["context"]["source"] == "reauth"
        for f in hass.config_entries.flow.async_progress()
    )


async def test_rate_limit_and_errors_retry(
    hass: HomeAssistant, entry: MockConfigEntry, client: FakeClient
) -> None:
    """A rate limit during the token check makes the setup retry."""
    with patch.object(client, "get", side_effect=GitHubRateLimitError(120)):
        await hass.config_entries.async_setup(entry.entry_id)
    assert entry.state is ConfigEntryState.SETUP_RETRY


async def test_connection_error_retry(
    hass: HomeAssistant, entry: MockConfigEntry, client: FakeClient
) -> None:
    """A connection error during the token check makes the setup retry."""
    with patch.object(client, "get", side_effect=GitHubError("boom")):
        await hass.config_entries.async_setup(entry.entry_id)
    assert entry.state is ConfigEntryState.SETUP_RETRY


async def test_first_poll_in_background(
    hass: HomeAssistant,
    entry: MockConfigEntry,
    client: FakeClient,
    hass_client: ClientSessionGenerator,
    freezer: FrozenDateTimeFactory,
) -> None:
    """A failing first poll does not hold up the setup and is retried later."""
    with patch.object(client, "graphql", side_effect=GitHubError("boom")):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done(wait_background_tasks=True)
        assert entry.state is ConfigEntryState.LOADED
        assert hass.states.get("event.octo_owner_stars") is None
        diag = await get_diagnostics_for_config_entry(hass, hass_client, entry)
        assert diag["started"] is False
        assert TOKEN not in json.dumps(diag)
        # Still failing after START_RETRY seconds: the next try waits longer.
        freezer.tick(timedelta(seconds=START_RETRY + 1))
        async_fire_time_changed(hass)
        await hass.async_block_till_done(wait_background_tasks=True)
        assert hass.states.get("event.octo_owner_stars") is None
    freezer.tick(timedelta(seconds=START_RETRY + 1))
    async_fire_time_changed(hass)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert hass.states.get("event.octo_owner_stars") is None
    freezer.tick(timedelta(seconds=START_RETRY))
    async_fire_time_changed(hass)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert hass.states.get("event.octo_owner_stars") is not None
    assert entry.runtime_data.platforms_loaded
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_first_poll_waits_for_rate_limit(
    hass: HomeAssistant,
    entry: MockConfigEntry,
    client: FakeClient,
    freezer: FrozenDateTimeFactory,
) -> None:
    """A rate limit in the first poll waits as long as GitHub asks."""
    with patch.object(client, "graphql", side_effect=GitHubRateLimitError(300)):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done(wait_background_tasks=True)
    freezer.tick(timedelta(seconds=START_RETRY + 1))
    async_fire_time_changed(hass)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert hass.states.get("event.octo_owner_stars") is None
    freezer.tick(timedelta(seconds=300))
    async_fire_time_changed(hass)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert hass.states.get("event.octo_owner_stars") is not None


async def test_auth_error_in_first_poll(
    hass: HomeAssistant, entry: MockConfigEntry, client: FakeClient
) -> None:
    """A token rejected after the check starts reauth and stops the start."""
    with patch.object(client, "graphql", side_effect=GitHubAuthError("x")):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done(wait_background_tasks=True)
    assert any(
        f["context"]["source"] == "reauth"
        for f in hass.config_entries.flow.async_progress()
    )
    assert not entry.runtime_data.platforms_loaded
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_unload_cancels_running_start(
    hass: HomeAssistant, entry: MockConfigEntry, client: FakeClient
) -> None:
    """Unloading during the first poll stops it before the platforms load."""
    gate = asyncio.Event()
    original = client.graphql

    async def slow(*args: Any, **kwargs: Any) -> dict[str, Any]:
        await gate.wait()
        return await original(*args, **kwargs)

    with patch.object(client, "graphql", slow):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
        coordinator = entry.runtime_data
        start = coordinator.start
        assert start is not None and not start.done()
        assert await hass.config_entries.async_unload(entry.entry_id)
    assert start.cancelled()
    assert not coordinator.platforms_loaded


async def test_fine_grained_without_notifications(
    hass: HomeAssistant, entry: MockConfigEntry, client: FakeClient, scenario: Scenario
) -> None:
    """Without access to the inbox there is no notifications entity."""
    client.scopes = None
    scenario.denied.add("/notifications")
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert hass.states.get("event.octo_owner_notifications") is None
    assert hass.states.get("sensor.octo_owner_unread_notifications") is None
    assert hass.states.get("event.octo_owner_stars") is not None


async def test_diagnostics(
    hass: HomeAssistant,
    entry: MockConfigEntry,
    client: FakeClient,
    hass_client: ClientSessionGenerator,
) -> None:
    """The token and other people's logins are not in diagnostics."""
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    diag = await get_diagnostics_for_config_entry(hass, hass_client, entry)
    text = json.dumps(diag)
    assert TOKEN not in text
    assert "alice" not in text and "bob" not in text
    assert diag["entry"]["data"]["token"] == "**REDACTED**"
    assert diag["token_kind"] == "classic"
    assert "octo-owner" not in text


async def test_unload_and_remove(
    hass: HomeAssistant,
    entry: MockConfigEntry,
    client: FakeClient,
    hass_storage: dict[str, Any],
) -> None:
    """Unloading works and removing the entry deletes the stored state."""
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    key = f"repo_radar.{entry.entry_id}"
    assert key in hass_storage
    assert await hass.config_entries.async_remove(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert key not in hass_storage


def test_helpers() -> None:
    """Milestone parsing and summaries."""
    assert parse_milestones("100, 10;10 x 0") == (10, 100)
    assert summary("New star", {"repo": "o/r", "actor": "a"}) == "New star: o/r (a)"
    assert summary("Milestone", {}) == "Milestone"


def flatten(data: Any, prefix: str = "") -> dict[str, str]:
    """Flatten nested dicts to dotted keys."""
    out: dict[str, str] = {}
    for key, value in data.items():
        path = f"{prefix}.{key}" if prefix else key
        if isinstance(value, dict):
            out.update(flatten(value, path))
        else:
            out[path] = value
    return out


@pytest.mark.parametrize("language", ["de", "nl"])
def test_translations(language: str) -> None:
    """Same keys, same placeholders; every entity has an icon."""
    strings = json.loads((COMP / "strings.json").read_text())
    en = json.loads((COMP / "translations" / "en.json").read_text())
    other = json.loads((COMP / "translations" / f"{language}.json").read_text())
    assert strings == en
    flat_en, flat_other = flatten(en), flatten(other)
    assert flat_en.keys() == flat_other.keys()
    for key, text in flat_en.items():
        assert set(re.findall(r"{\w+}", text)) == set(
            re.findall(r"{\w+}", flat_other[key])
        ), key
    icons = json.loads((COMP / "icons.json").read_text())["entity"]
    for platform, entities in strings["entity"].items():
        assert set(entities) == set(icons[platform]), platform


def test_event_types_translated() -> None:
    """Every event type of every category has a name."""
    from custom_components.repo_radar.const import EVENT_TYPES  # noqa: PLC0415

    events = json.loads((COMP / "strings.json").read_text())["entity"]["event"]
    for category, kinds in EVENT_TYPES.items():
        assert set(events[category]["state_attributes"]["event_type"]["state"]) == set(
            kinds
        ), category
