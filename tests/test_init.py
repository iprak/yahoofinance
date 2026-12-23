"""Tests for Yahoo Finance component."""

from datetime import timedelta
from unittest.mock import AsyncMock, MagicMock, PropertyMock, patch

import aiohttp
import pytest
from pytest_homeassistant.common import MockConfigEntry, async_fire_time_changed

import custom_components.yahoofinance as integration
from custom_components.yahoofinance import (
    _async_setup_coordinators,
    async_setup as async_setup_yahoofinance,
    convert_to_float,
    sensor as sensor_module,
)
from custom_components.yahoofinance.const import (
    CONF_DECIMAL_PLACES,
    CONF_INCLUDE_DIVIDEND_VALUES,
    CONF_INCLUDE_FIFTY_DAY_VALUES,
    CONF_INCLUDE_FIFTY_TWO_WEEK_VALUES,
    CONF_INCLUDE_OVERNIGHT_VALUES,
    CONF_INCLUDE_POST_VALUES,
    CONF_INCLUDE_PRE_VALUES,
    CONF_INCLUDE_TWO_HUNDRED_DAY_VALUES,
    CONF_SHOW_CURRENCY_SYMBOL_AS_UNIT,
    CONF_SHOW_OFF_MARKET_VALUES,
    CONF_SHOW_TRENDING_ICON,
    CONF_SYMBOLS,
    DEFAULT_CONF_DECIMAL_PLACES,
    DEFAULT_CONF_INCLUDE_DIVIDEND_VALUES,
    DEFAULT_CONF_INCLUDE_FIFTY_DAY_VALUES,
    DEFAULT_CONF_INCLUDE_FIFTY_TWO_WEEK_VALUES,
    DEFAULT_CONF_INCLUDE_OVERNIGHT_VALUES,
    DEFAULT_CONF_INCLUDE_POST_VALUES,
    DEFAULT_CONF_INCLUDE_PRE_VALUES,
    DEFAULT_CONF_INCLUDE_TWO_HUNDRED_DAY_VALUES,
    DEFAULT_CONF_SHOW_CURRENCY_SYMBOL_AS_UNIT,
    DEFAULT_CONF_SHOW_OFF_MARKET_VALUES,
    DEFAULT_CONF_SHOW_TRENDING_ICON,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
    MANUAL_SCAN_INTERVAL,
    MINIMUM_SCAN_INTERVAL,
    RELOAD_DEBOUNCE_DELAY,
    SERVICE_REFRESH,
    SUBENTRY_TYPE_SYMBOL,
    YAML_DEPRECATED_ISSUE_ID,
    YAML_INVALID_ISSUE_ID,
)
from custom_components.yahoofinance.dataclasses import SymbolDefinition
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import CONF_SCAN_INTERVAL, SERVICE_RELOAD
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.exceptions import ConfigEntryNotReady
from homeassistant.helpers import entity_registry as er, issue_registry as ir
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util

from . import TEST_CRUMB, TEST_SYMBOL

SAMPLE_CONFIG = {DOMAIN: {CONF_SYMBOLS: [TEST_SYMBOL]}}
YSUC = "custom_components.yahoofinance.YahooSymbolUpdateCoordinator"
YCC = "custom_components.yahoofinance.CrumbCoordinator"
DEFAULT_KEY = int(DEFAULT_SCAN_INTERVAL.total_seconds())
DEFAULT_OPTIONAL_CONFIG = {
    CONF_DECIMAL_PLACES: DEFAULT_CONF_DECIMAL_PLACES,
    CONF_INCLUDE_FIFTY_DAY_VALUES: DEFAULT_CONF_INCLUDE_FIFTY_DAY_VALUES,
    CONF_INCLUDE_OVERNIGHT_VALUES: DEFAULT_CONF_INCLUDE_OVERNIGHT_VALUES,
    CONF_INCLUDE_POST_VALUES: DEFAULT_CONF_INCLUDE_POST_VALUES,
    CONF_INCLUDE_PRE_VALUES: DEFAULT_CONF_INCLUDE_PRE_VALUES,
    CONF_INCLUDE_TWO_HUNDRED_DAY_VALUES: DEFAULT_CONF_INCLUDE_TWO_HUNDRED_DAY_VALUES,
    CONF_SCAN_INTERVAL: DEFAULT_SCAN_INTERVAL,
    CONF_SHOW_TRENDING_ICON: DEFAULT_CONF_SHOW_TRENDING_ICON,
    CONF_SHOW_CURRENCY_SYMBOL_AS_UNIT: DEFAULT_CONF_SHOW_CURRENCY_SYMBOL_AS_UNIT,
    CONF_INCLUDE_FIFTY_TWO_WEEK_VALUES: DEFAULT_CONF_INCLUDE_FIFTY_TWO_WEEK_VALUES,
    CONF_INCLUDE_DIVIDEND_VALUES: DEFAULT_CONF_INCLUDE_DIVIDEND_VALUES,
    CONF_SHOW_OFF_MARKET_VALUES: DEFAULT_CONF_SHOW_OFF_MARKET_VALUES,
}


def make_mock_coordinator(*, last_update_success: bool = True) -> MagicMock:
    """Create a mock coordinator."""
    coordinator = MagicMock()
    coordinator.async_refresh = AsyncMock(return_value=None)
    coordinator.async_request_refresh = AsyncMock(return_value=None)
    coordinator.async_shutdown = AsyncMock(return_value=None)
    coordinator.data = None
    coordinator.last_update_success = last_update_success
    return coordinator


@pytest.mark.parametrize(
    "domain_config",
    [
        # a is invalid interval
        {CONF_SYMBOLS: ["xyz"], CONF_SCAN_INTERVAL: "a"},
        # less than MINIMUM_SCAN_INTERVAL
        {
            CONF_SYMBOLS: ["xyz"],
            CONF_SCAN_INTERVAL: MINIMUM_SCAN_INTERVAL + timedelta(seconds=-1),
        },
        {CONF_SYMBOLS: ["xyz"], CONF_SCAN_INTERVAL: None},
    ],
)
async def test_invalid_global_scan_interval(
    hass: HomeAssistant, domain_config, enable_custom_integrations: None
) -> None:
    """Invalid YAML is not imported, but does not fail the integration setup."""
    with patch.object(hass.config_entries.flow, "async_init") as mock_flow:
        assert (
            await async_setup_component(hass, DOMAIN, {DOMAIN: domain_config}) is True
        )

    mock_flow.assert_not_called()
    assert ir.async_get(hass).async_get_issue(DOMAIN, YAML_INVALID_ISSUE_ID)


async def test_invalid_yaml_does_not_block_existing_entry(
    hass: HomeAssistant, enable_custom_integrations: None
) -> None:
    """A broken leftover YAML section does not stop an existing entry from loading."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={},
        subentries_data=[
            {
                "data": {"symbol": TEST_SYMBOL},
                "subentry_type": SUBENTRY_TYPE_SYMBOL,
                "title": TEST_SYMBOL,
                "unique_id": TEST_SYMBOL,
            }
        ],
    )
    entry.add_to_hass(hass)

    with (
        patch(YSUC, side_effect=lambda *_a, **_k: make_mock_coordinator()),
        patch(f"{YCC}.try_get_crumb_cookies", AsyncMock(return_value=TEST_CRUMB)),
        patch.object(
            hass.config_entries, "async_forward_entry_setups", AsyncMock()
        ),
    ):
        # `symbols` is required by the YAML schema.
        assert await async_setup_component(
            hass, DOMAIN, {DOMAIN: {CONF_SCAN_INTERVAL: "a"}}
        )
        await hass.async_block_till_done()

    assert entry.state is ConfigEntryState.LOADED
    issue_registry = ir.async_get(hass)
    assert issue_registry.async_get_issue(DOMAIN, YAML_DEPRECATED_ISSUE_ID)
    assert issue_registry.async_get_issue(DOMAIN, YAML_INVALID_ISSUE_ID) is None


@pytest.mark.parametrize(
    ("domain_config", "expected_partial_config"),
    [
        (
            # Simple format - no scan_interval defaults to DEFAULT_SCAN_INTERVAL
            {CONF_SYMBOLS: ["xyz"]},
            {
                CONF_SYMBOLS: [
                    SymbolDefinition("XYZ", scan_interval=DEFAULT_SCAN_INTERVAL)
                ]
            },
        ),
        (
            # Expanded format - no scan_interval defaults to DEFAULT_SCAN_INTERVAL
            {CONF_SYMBOLS: [{"symbol": "xyz"}]},
            {
                CONF_SYMBOLS: [
                    SymbolDefinition("XYZ", scan_interval=DEFAULT_SCAN_INTERVAL)
                ]
            },
        ),
        (
            # Mix of Simple and expanded formats - no scan_interval defaults to DEFAULT_SCAN_INTERVAL
            {CONF_SYMBOLS: [{"symbol": "xyz"}, "abc"]},
            {
                CONF_SYMBOLS: [
                    SymbolDefinition("XYZ", scan_interval=DEFAULT_SCAN_INTERVAL),
                    SymbolDefinition("ABC", scan_interval=DEFAULT_SCAN_INTERVAL),
                ]
            },
        ),
        (
            # Simple format - Duplicate removed, scan_interval defaults to DEFAULT_SCAN_INTERVAL
            {CONF_SYMBOLS: ["xyz", "xyz"]},
            {
                CONF_SYMBOLS: [
                    SymbolDefinition("XYZ", scan_interval=DEFAULT_SCAN_INTERVAL)
                ]
            },
        ),
        (
            # Mixed formats - duplicate removed, scan_interval defaults to DEFAULT_SCAN_INTERVAL
            {CONF_SYMBOLS: [{"symbol": "xyz"}, "xyz"]},
            {
                CONF_SYMBOLS: [
                    SymbolDefinition("XYZ", scan_interval=DEFAULT_SCAN_INTERVAL)
                ]
            },
        ),
        (
            # Simple format - custom global scan interval
            {
                CONF_SYMBOLS: ["xyz"],
                CONF_SCAN_INTERVAL: 3600,
                CONF_DECIMAL_PLACES: 3,
            },
            {
                CONF_SYMBOLS: [
                    SymbolDefinition("XYZ", scan_interval=timedelta(seconds=3600))
                ],
                CONF_SCAN_INTERVAL: timedelta(hours=1),
                CONF_DECIMAL_PLACES: 3,
            },
        ),
        (
            # Expanded format - custom global scan interval
            {
                CONF_SYMBOLS: [{"symbol": "xyz"}],
                CONF_SCAN_INTERVAL: 3600,
                CONF_DECIMAL_PLACES: 3,
            },
            {
                CONF_SYMBOLS: [
                    SymbolDefinition("XYZ", scan_interval=timedelta(seconds=3600))
                ],
                CONF_SCAN_INTERVAL: timedelta(hours=1),
                CONF_DECIMAL_PLACES: 3,
            },
        ),
        (
            # Simple format - MANUAL_SCAN_INTERVAL global scan interval
            {
                CONF_SYMBOLS: ["xyz"],
                CONF_SCAN_INTERVAL: MANUAL_SCAN_INTERVAL,
            },
            {
                CONF_SYMBOLS: [
                    SymbolDefinition("XYZ", scan_interval=MANUAL_SCAN_INTERVAL)
                ],
                CONF_SCAN_INTERVAL: MANUAL_SCAN_INTERVAL,
            },
        ),
        (
            # Expanded format - MANUAL_SCAN_INTERVAL global scan interval
            {
                CONF_SYMBOLS: [{"symbol": "xyz"}],
                CONF_SCAN_INTERVAL: MANUAL_SCAN_INTERVAL,
            },
            {
                CONF_SYMBOLS: [
                    SymbolDefinition("XYZ", scan_interval=MANUAL_SCAN_INTERVAL)
                ],
                CONF_SCAN_INTERVAL: MANUAL_SCAN_INTERVAL,
            },
        ),
        (
            # Expanded format - override None scan interval
            {
                CONF_SYMBOLS: [
                    {"symbol": "xyz", "scan_interval": MANUAL_SCAN_INTERVAL}
                ],
                CONF_SCAN_INTERVAL: 3600,
            },
            {
                CONF_SYMBOLS: [
                    SymbolDefinition("XYZ", scan_interval=MANUAL_SCAN_INTERVAL)
                ],
                CONF_SCAN_INTERVAL: timedelta(hours=1),
            },
        ),
    ],
)
async def test_scan_interval(
    hass: HomeAssistant,
    domain_config,
    expected_partial_config,
    enable_custom_integrations: None,
) -> None:
    """Component setup refreshed data coordinator and loads the platform."""

    mock_instance = MagicMock()
    type(mock_instance).async_refresh = AsyncMock(return_value=None)
    type(mock_instance).async_request_refresh = AsyncMock(return_value=None)
    type(mock_instance).data = PropertyMock(return_value=None)
    type(mock_instance).last_update_success = PropertyMock(return_value=False)

    with (
        patch(YSUC, return_value=mock_instance) as mock_coordinator_cls,
        patch(f"{YCC}.try_get_crumb_cookies", AsyncMock(return_value=TEST_CRUMB)),
    ):
        config = {DOMAIN: domain_config}

        assert await async_setup_component(hass, DOMAIN, config) is True
        await hass.async_block_till_done()

        expected_config = DEFAULT_OPTIONAL_CONFIG.copy()
        expected_config.update(expected_partial_config)

        entry = hass.config_entries.async_entries(DOMAIN)[0]
        coordinators = entry.runtime_data
        assert coordinators

        actual_symbols = [
            symbol
            for call in mock_coordinator_cls.call_args_list
            for symbol in call.args[0]
        ]
        expected_symbols = [symbol.symbol for symbol in expected_config[CONF_SYMBOLS]]
        assert sorted(actual_symbols) == sorted(expected_symbols)


async def test_setup_optionally_requests_coordinator_refresh(
    hass: HomeAssistant, enable_custom_integrations: None
) -> None:
    """Component setup requests data coordinator refresh if it failed to load data."""

    mock_instance = MagicMock()
    type(mock_instance).async_refresh = AsyncMock(return_value=None)
    type(mock_instance).async_request_refresh = AsyncMock(return_value=None)
    type(mock_instance).data = PropertyMock(return_value=None)
    type(mock_instance).last_update_success = PropertyMock(return_value=False)

    with (
        patch(YSUC, return_value=mock_instance),
        patch(f"{YCC}.try_get_crumb_cookies", AsyncMock(return_value=TEST_CRUMB)),
    ):
        assert await async_setup_component(hass, DOMAIN, SAMPLE_CONFIG) is True
        await hass.async_block_till_done()

        assert mock_instance.async_refresh.call_count == 1
        assert mock_instance.async_request_refresh.call_count == 1


async def test_setup_coordinators_raises_not_ready_without_crumb(
    hass: HomeAssistant,
) -> None:
    """A missing crumb defers setup to Home Assistant instead of a private timer."""
    entry = MockConfigEntry()

    with (
        patch(YSUC) as mock_coordinator_cls,
        patch(f"{YCC}.try_get_crumb_cookies", AsyncMock(return_value=None)),
        pytest.raises(ConfigEntryNotReady),
    ):
        await _async_setup_coordinators(
            hass,
            entry,
            {CONF_SYMBOLS: [TEST_SYMBOL], CONF_SCAN_INTERVAL: DEFAULT_SCAN_INTERVAL},
        )

    mock_coordinator_cls.assert_not_called()
    assert DOMAIN not in hass.data


@pytest.mark.parametrize("error", [TimeoutError, aiohttp.ClientError])
async def test_setup_coordinators_raises_not_ready_on_crumb_error(
    hass: HomeAssistant, error
) -> None:
    """Network errors while fetching the crumb also result in a retry."""
    entry = MockConfigEntry()

    with (
        patch(YSUC) as mock_coordinator_cls,
        patch(f"{YCC}.try_get_crumb_cookies", AsyncMock(side_effect=error("boom"))),
        pytest.raises(ConfigEntryNotReady),
    ):
        await _async_setup_coordinators(
            hass,
            entry,
            {CONF_SYMBOLS: [TEST_SYMBOL], CONF_SCAN_INTERVAL: DEFAULT_SCAN_INTERVAL},
        )

    mock_coordinator_cls.assert_not_called()


async def test_entry_setup_retries_when_crumb_unavailable(
    hass: HomeAssistant, enable_custom_integrations: None
) -> None:
    """The entry goes to SETUP_RETRY without a private timer and then recovers."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={},
        subentries_data=[
            {
                "data": {"symbol": TEST_SYMBOL},
                "subentry_type": SUBENTRY_TYPE_SYMBOL,
                "title": TEST_SYMBOL,
                "unique_id": TEST_SYMBOL,
                "subentry_id": "symbol_1",
            }
        ],
    )
    entry.add_to_hass(hass)

    with (
        patch(YSUC, side_effect=lambda *_a, **_k: make_mock_coordinator()),
        patch(
            f"{YCC}.try_get_crumb_cookies",
            AsyncMock(side_effect=[None, TEST_CRUMB]),
        ),
        patch.object(
            hass.config_entries, "async_forward_entry_setups", AsyncMock()
        ) as mock_forward,
    ):
        assert await hass.config_entries.async_setup(entry.entry_id) is False
        assert entry.state is ConfigEntryState.SETUP_RETRY
        # Nothing was forwarded and no runtime data was published.
        mock_forward.assert_not_awaited()
        assert not getattr(entry, "runtime_data", None)

        # Home Assistant owns the retry; a (re)load now succeeds.
        await hass.config_entries.async_reload(entry.entry_id)
        await hass.async_block_till_done()

    assert entry.state is ConfigEntryState.LOADED
    mock_forward.assert_awaited_once()
    assert list(entry.runtime_data) == [DEFAULT_KEY]


async def test_setup_coordinators_groups_symbols_by_interval(
    hass: HomeAssistant,
) -> None:
    """Symbols are grouped by per-symbol interval, falling back to the global one."""

    entry = MockConfigEntry()

    with (
        patch(
            YSUC, side_effect=lambda *_a, **_k: make_mock_coordinator()
        ) as mock_coordinator_cls,
        patch(f"{YCC}.try_get_crumb_cookies", AsyncMock(return_value=TEST_CRUMB)),
    ):
        coordinators = await _async_setup_coordinators(
            hass,
            entry,
            {
                CONF_SYMBOLS: [
                    {"symbol": "AAA", CONF_SCAN_INTERVAL: 300},
                    {"symbol": "BBB", CONF_SCAN_INTERVAL: MANUAL_SCAN_INTERVAL},
                    "CCC",
                ],
                CONF_SCAN_INTERVAL: DEFAULT_SCAN_INTERVAL,
            },
        )

    symbols_by_interval = {
        call.args[2]: call.args[0] for call in mock_coordinator_cls.call_args_list
    }
    assert symbols_by_interval == {
        timedelta(seconds=300): ["AAA"],
        MANUAL_SCAN_INTERVAL: ["BBB"],
        DEFAULT_SCAN_INTERVAL: ["CCC"],
    }

    assert set(coordinators) == {300, MANUAL_SCAN_INTERVAL, DEFAULT_KEY}

    # No legacy shared state is created.
    assert DOMAIN not in hass.data


async def _setup_entry_with_mock_coordinators(
    hass: HomeAssistant, symbols: tuple[str, ...] = ("AAA", "BBB")
) -> MockConfigEntry:
    """Set up a config entry with one subentry per symbol and mock coordinators."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={},
        subentries_data=[
            {
                "data": {"symbol": symbol},
                "subentry_type": SUBENTRY_TYPE_SYMBOL,
                "title": symbol,
                "unique_id": symbol,
                "subentry_id": f"sub_{symbol}",
            }
            for symbol in symbols
        ],
    )
    entry.add_to_hass(hass)

    with (
        patch(YSUC, side_effect=lambda *_a, **_k: make_mock_coordinator()),
        patch(f"{YCC}.try_get_crumb_cookies", AsyncMock(return_value=TEST_CRUMB)),
    ):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
    return entry


async def test_burst_of_configuration_changes_reloads_once(
    hass: HomeAssistant, enable_custom_integrations: None
) -> None:
    """Several subentry and option changes in a row cause a single, delayed reload."""
    entry = await _setup_entry_with_mock_coordinators(hass)

    with patch.object(hass.config_entries, "async_schedule_reload") as mock_reload:
        hass.config_entries.async_update_entry(entry, options={"decimal_places": 3})
        hass.config_entries.async_update_entry(entry, options={"decimal_places": 4})
        hass.config_entries.async_update_subentry(
            entry, entry.subentries["sub_AAA"], title="AAA renamed"
        )
        hass.config_entries.async_remove_subentry(entry, "sub_BBB")
        await hass.async_block_till_done()

        # Nothing is reloaded while changes may still be arriving.
        mock_reload.assert_not_called()

        async_fire_time_changed(
            hass, dt_util.utcnow() + timedelta(seconds=RELOAD_DEBOUNCE_DELAY + 1)
        )
        await hass.async_block_till_done()

        mock_reload.assert_called_once_with(entry.entry_id)

    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_pending_reload_is_cancelled_when_entry_unloads(
    hass: HomeAssistant, enable_custom_integrations: None
) -> None:
    """A scheduled reload does not fire after the entry was unloaded."""
    entry = await _setup_entry_with_mock_coordinators(hass)

    with patch.object(hass.config_entries, "async_schedule_reload") as mock_reload:
        hass.config_entries.async_update_entry(entry, options={"decimal_places": 3})
        await hass.async_block_till_done()

        assert await hass.config_entries.async_unload(entry.entry_id)
        await hass.async_block_till_done()

        async_fire_time_changed(
            hass, dt_util.utcnow() + timedelta(seconds=RELOAD_DEBOUNCE_DELAY + 1)
        )
        await hass.async_block_till_done()

        mock_reload.assert_not_called()


async def test_setup_coordinators_reuses_open_websession(hass: HomeAssistant) -> None:
    """Reloads and retries share one web session instead of leaking new ones."""
    config = {CONF_SYMBOLS: [TEST_SYMBOL], CONF_SCAN_INTERVAL: DEFAULT_SCAN_INTERVAL}
    session = MagicMock(spec=aiohttp.ClientSession)
    session.closed = False

    previous_instance = integration.CrumbCoordinator._instance
    integration.CrumbCoordinator._instance = None

    entry = MockConfigEntry(domain=DOMAIN)
    entry.add_to_hass(hass)

    try:
        with (
            patch(
                "custom_components.yahoofinance.async_create_clientsession",
                return_value=session,
            ) as mock_create_session,
            patch(YSUC, side_effect=lambda *_a, **_k: make_mock_coordinator()),
            patch(f"{YCC}.try_get_crumb_cookies", AsyncMock(return_value=TEST_CRUMB)),
        ):
            await _async_setup_coordinators(hass, entry, dict(config))
            await _async_setup_coordinators(hass, entry, dict(config))
            mock_create_session.assert_called_once()

            # A closed session is replaced.
            session.closed = True
            await _async_setup_coordinators(hass, entry, dict(config))
            assert mock_create_session.call_count == 2
    finally:
        integration.CrumbCoordinator._instance = previous_instance


async def test_existing_yaml_import_is_not_repeated(
    hass: HomeAssistant,
) -> None:
    """Existing YAML-imported entries are not imported again at startup."""
    imported = await hass.config_entries.flow.async_init(
        DOMAIN,
        context={"source": "import"},
        data={CONF_SYMBOLS: [TEST_SYMBOL]},
    )
    assert imported["type"] is FlowResultType.CREATE_ENTRY

    issue_registry = ir.async_get(hass)
    issue_registry.async_delete(DOMAIN, YAML_DEPRECATED_ISSUE_ID)

    with patch.object(hass.config_entries.flow, "async_init") as mock_flow:
        assert await async_setup_yahoofinance(hass, SAMPLE_CONFIG) is True

    mock_flow.assert_not_called()
    # The YAML section has no effect any more, so the repair issue is raised again.
    assert issue_registry.async_get_issue(DOMAIN, YAML_DEPRECATED_ISSUE_ID)


async def test_yaml_is_not_imported_over_a_ui_entry(hass: HomeAssistant) -> None:
    """With an entry set up from the UI, the YAML section is ignored."""
    MockConfigEntry(domain=DOMAIN, source="user", data={}).add_to_hass(hass)

    with patch.object(hass.config_entries.flow, "async_init") as mock_flow:
        assert await async_setup_yahoofinance(hass, SAMPLE_CONFIG) is True

    mock_flow.assert_not_called()
    assert ir.async_get(hass).async_get_issue(DOMAIN, YAML_DEPRECATED_ISSUE_ID)


async def test_refresh_symbols_service(
    hass: HomeAssistant,
    enable_custom_integrations: None,
) -> None:
    """Test refresh_symbols service callback."""

    with (
        patch(f"{YCC}.try_get_crumb_cookies", AsyncMock(return_value=TEST_CRUMB)),
        patch(
            f"{YSUC}._async_update_data", AsyncMock(return_value=None)
        ) as mock_async_request_refresh,
    ):
        assert await async_setup_component(hass, DOMAIN, SAMPLE_CONFIG) is True
        await hass.async_block_till_done()
        assert mock_async_request_refresh.call_count == 1

        await hass.services.async_call(
            DOMAIN,
            SERVICE_REFRESH,
            {},
            blocking=True,
        )
        await hass.async_block_till_done()
        assert mock_async_request_refresh.call_count == 2

        entry = hass.config_entries.async_entries(DOMAIN)[0]
        coordinators = entry.runtime_data
        coord = list(coordinators.values())[0]
        await coord.async_shutdown()


async def test_refresh_symbols_service_refreshes_entries_sharing_an_interval(
    hass: HomeAssistant,
    enable_custom_integrations: None,
) -> None:
    """Coordinators from different entries must not shadow each other."""
    assert await async_setup_component(hass, DOMAIN, {}) is True

    coord_a = make_mock_coordinator()
    coord_b = make_mock_coordinator()
    coord_c = make_mock_coordinator()

    entry_a = MockConfigEntry(domain=DOMAIN)
    entry_b = MockConfigEntry(domain=DOMAIN)
    entry_a.add_to_hass(hass)
    entry_b.add_to_hass(hass)
    entry_a.mock_state(hass, ConfigEntryState.LOADED)
    entry_b.mock_state(hass, ConfigEntryState.LOADED)
    # Both entries use the same (default) interval key.
    entry_a.runtime_data = {DEFAULT_KEY: coord_a, 300: coord_c}
    entry_b.runtime_data = {DEFAULT_KEY: coord_b}

    await hass.services.async_call(DOMAIN, SERVICE_REFRESH, {}, blocking=True)

    coord_a.async_refresh.assert_awaited_once()
    coord_b.async_refresh.assert_awaited_once()
    coord_c.async_refresh.assert_awaited_once()


async def test_refresh_symbols_service_skips_entries_that_are_not_loaded(
    hass: HomeAssistant,
    enable_custom_integrations: None,
) -> None:
    """Only loaded entries are refreshed; the others have no runtime data."""
    assert await async_setup_component(hass, DOMAIN, {}) is True

    coordinator = make_mock_coordinator()
    loaded = MockConfigEntry(domain=DOMAIN)
    not_loaded = MockConfigEntry(domain=DOMAIN)
    loaded.add_to_hass(hass)
    not_loaded.add_to_hass(hass)
    loaded.mock_state(hass, ConfigEntryState.LOADED)
    loaded.runtime_data = {DEFAULT_KEY: coordinator}

    await hass.services.async_call(DOMAIN, SERVICE_REFRESH, {}, blocking=True)

    coordinator.async_refresh.assert_awaited_once()


async def test_refresh_symbols_service_without_entries(
    hass: HomeAssistant,
    enable_custom_integrations: None,
) -> None:
    """The service is a no-op when nothing is configured."""
    assert await async_setup_component(hass, DOMAIN, {}) is True

    await hass.services.async_call(DOMAIN, SERVICE_REFRESH, {}, blocking=True)

    assert DOMAIN not in hass.data


async def test_reload_service_reloads_every_entry(
    hass: HomeAssistant,
    enable_custom_integrations: None,
) -> None:
    """The reload service reloads config entries instead of re-reading YAML."""
    assert await async_setup_component(hass, DOMAIN, {}) is True

    entries = [MockConfigEntry(domain=DOMAIN) for _ in range(2)]
    for entry in entries:
        entry.add_to_hass(hass)

    with patch.object(
        hass.config_entries, "async_reload", AsyncMock(return_value=True)
    ) as mock_reload:
        await hass.services.async_call(DOMAIN, SERVICE_RELOAD, {}, blocking=True)

    assert sorted(call.args[0] for call in mock_reload.await_args_list) == sorted(
        entry.entry_id for entry in entries
    )
    # The legacy YAML platform is not started by reload.
    assert DOMAIN not in hass.data


async def test_reload_service_without_entries(
    hass: HomeAssistant,
    enable_custom_integrations: None,
) -> None:
    """Reload with nothing configured neither fails nor creates legacy state."""
    assert await async_setup_component(hass, DOMAIN, {}) is True

    with patch.object(
        hass.config_entries, "async_reload", AsyncMock(return_value=True)
    ) as mock_reload:
        await hass.services.async_call(DOMAIN, SERVICE_RELOAD, {}, blocking=True)

    mock_reload.assert_not_awaited()
    assert DOMAIN not in hass.data


def test_legacy_yaml_platform_entry_points_are_gone() -> None:
    """Guard against re-introducing the legacy YAML discovery platform."""
    assert not hasattr(sensor_module, "async_setup_platform")
    assert not hasattr(integration, "_async_process_yaml")
    assert not hasattr(integration, "_remove_all_existing_symbols")


@pytest.mark.parametrize(
    ("sym1", "sym2", "expected"),
    [
        (SymbolDefinition("ABC"), SymbolDefinition("ABC"), True),  # Same symbol
        (SymbolDefinition("ABC"), SymbolDefinition("DEF"), False),  # Different symbol
        # Same target_currency
        (
            SymbolDefinition("ABC", target_currency="USD"),
            SymbolDefinition("ABC", target_currency="USD"),
            True,
        ),
        # Different target_currency
        (
            SymbolDefinition("ABC", target_currency="USD"),
            SymbolDefinition("ABC", target_currency="EUR"),
            False,
        ),
        # Same scan_interval
        (
            SymbolDefinition("ABC", scan_interval=timedelta(seconds=20)),
            SymbolDefinition("ABC", scan_interval=timedelta(seconds=20)),
            True,
        ),
        # Different scan_interval
        (
            SymbolDefinition("ABC", scan_interval=timedelta(seconds=20)),
            SymbolDefinition("ABC", scan_interval=timedelta(seconds=10)),
            False,
        ),
    ],
)
def test_symbol_definition_comparison(
    sym1: SymbolDefinition, sym2: SymbolDefinition, expected: bool
) -> None:
    """Test SymbolDefinition instance comparison."""

    if expected:
        assert sym1 == sym2
        assert hash(sym1) == hash(sym2)
        assert str(sym1) == str(sym2)
    else:
        assert sym1 != sym2
        assert hash(sym1) != hash(sym2)
        assert str(sym1) != str(sym2)


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (None, None),
        (1642118400, 1642118400),
        ("1646870400", 1646870400),
        ("164687040 0", None),
    ],
)
def test_convert_to_float(value, expected) -> None:
    """Tests float conversion."""
    assert convert_to_float(value) == expected


async def test_include_overnight_values_passed_to_coordinator(
    hass: HomeAssistant, enable_custom_integrations: None
) -> None:
    """Coordinator receives include_overnight_values from config."""

    mock_instance = MagicMock()
    type(mock_instance).async_refresh = AsyncMock(return_value=None)
    type(mock_instance).async_request_refresh = AsyncMock(return_value=None)
    type(mock_instance).data = PropertyMock(return_value=None)
    type(mock_instance).last_update_success = PropertyMock(return_value=True)

    with (
        patch(YSUC, return_value=mock_instance) as mock_coordinator_cls,
        patch(f"{YCC}.try_get_crumb_cookies", AsyncMock(return_value=TEST_CRUMB)),
    ):
        config = {
            DOMAIN: {
                CONF_SYMBOLS: [TEST_SYMBOL],
                CONF_INCLUDE_OVERNIGHT_VALUES: True,
            }
        }
        assert await async_setup_component(hass, DOMAIN, config) is True
        await hass.async_block_till_done()

        assert mock_coordinator_cls.call_args.kwargs["include_overnight_values"] is True


async def test_removing_symbol_subentry_removes_its_entity(
    hass: HomeAssistant, enable_custom_integrations: None
) -> None:
    """Entities are linked to their subentry, so removing it cleans the registry."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={},
        subentries_data=[
            {
                "data": {"symbol": symbol},
                "subentry_type": SUBENTRY_TYPE_SYMBOL,
                "title": symbol,
                "unique_id": symbol,
                "subentry_id": f"sub_{symbol}",
            }
            for symbol in ("AAA", "BBB")
        ],
    )
    entry.add_to_hass(hass)
    registry = er.async_get(hass)

    with (
        patch(YSUC, side_effect=lambda *_a, **_k: make_mock_coordinator()),
        patch(f"{YCC}.try_get_crumb_cookies", AsyncMock(return_value=TEST_CRUMB)),
    ):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()

        for symbol in ("AAA", "BBB"):
            entity_id = registry.async_get_entity_id("sensor", DOMAIN, symbol)
            assert entity_id is not None
            assert registry.async_get(entity_id).config_subentry_id == f"sub_{symbol}"

        hass.config_entries.async_remove_subentry(entry, "sub_BBB")
        await hass.async_block_till_done()

        assert registry.async_get_entity_id("sensor", DOMAIN, "BBB") is None
        assert registry.async_get_entity_id("sensor", DOMAIN, "AAA") is not None

        assert await hass.config_entries.async_unload(entry.entry_id)
        await hass.async_block_till_done()
