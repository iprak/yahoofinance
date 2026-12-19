"""Tests for the Yahoo Finance config flow."""

from datetime import timedelta
from unittest.mock import patch

import probatio

from custom_components.yahoofinance.config_flow import (
    CONF_SCAN_INTERVAL_MODE,
    CONF_SYMBOL_SCAN_INTERVAL_MODE,
    _format_symbols,
    _global_options_schema,
    _normalize_symbols,
    _symbol_subentry_schema,
)
from custom_components.yahoofinance.const import (
    CONF_DECIMAL_PLACES,
    CONF_NO_UNIT,
    CONF_SYMBOLS,
    CONF_TARGET_CURRENCY,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
    SUBENTRY_TYPE_SYMBOL,
    YAML_IMPORT_UNIQUE_ID,
    YAML_MIGRATION_NOTIFICATION_ID,
    YAML_MIGRATION_NOTIFICATION_MESSAGE,
    YAML_MIGRATION_NOTIFICATION_TITLE,
)
from homeassistant.const import CONF_SCAN_INTERVAL
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import config_validation as cv


async def test_user_flow(hass: HomeAssistant) -> None:
    """Test creating a config entry through the UI."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN,
        context={"source": "user"},
    )

    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "user"

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            CONF_SYMBOLS: "abc, xyz, abc",
        },
    )

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Yahoo Finance"
    assert result["data"][CONF_SYMBOLS] == ["ABC", "XYZ"]
    assert CONF_SCAN_INTERVAL not in result["data"]


async def test_multiple_entries(hass: HomeAssistant) -> None:
    """Test that multiple config entries can be created."""
    first = await hass.config_entries.flow.async_init(
        DOMAIN,
        context={"source": "user"},
    )
    first = await hass.config_entries.flow.async_configure(
        first["flow_id"],
        {
            CONF_SYMBOLS: "abc",
        },
    )
    assert first["type"] is FlowResultType.CREATE_ENTRY

    second = await hass.config_entries.flow.async_init(
        DOMAIN,
        context={"source": "user"},
    )
    assert second["type"] is FlowResultType.FORM
    assert second["step_id"] == "user"

    second = await hass.config_entries.flow.async_configure(
        second["flow_id"],
        {
            CONF_SYMBOLS: "xyz",
        },
    )

    assert second["type"] is FlowResultType.CREATE_ENTRY
    assert second["data"][CONF_SYMBOLS] == ["XYZ"]


async def test_user_flow_creates_symbol_subentries(hass: HomeAssistant) -> None:
    """The user flow creates one subentry for each configured symbol."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN,
        context={"source": "user"},
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {CONF_SYMBOLS: "abc, xyz"},
    )

    entry = result["result"]
    symbol_subentries = [
        subentry
        for subentry in entry.subentries.values()
        if subentry.subentry_type == SUBENTRY_TYPE_SYMBOL
    ]
    assert {subentry.title for subentry in symbol_subentries} == {"ABC", "XYZ"}
    assert {subentry.unique_id for subentry in symbol_subentries} == {"ABC", "XYZ"}


async def test_symbol_subentry_flow_adds_symbol(hass: HomeAssistant) -> None:
    """A symbol subentry can be added through the subentry flow."""
    created = await hass.config_entries.flow.async_init(
        DOMAIN,
        context={"source": "user"},
    )
    created = await hass.config_entries.flow.async_configure(
        created["flow_id"],
        {CONF_SYMBOLS: "abc"},
    )

    flow = await hass.config_entries.subentries.async_init(
        (created["result"].entry_id, SUBENTRY_TYPE_SYMBOL),
        context={"source": "user"},
    )
    assert flow["type"] is FlowResultType.FORM

    flow = await hass.config_entries.subentries.async_configure(
        flow["flow_id"],
        {
            "symbol": "xyz",
            CONF_TARGET_CURRENCY: "eur",
            CONF_NO_UNIT: True,
            CONF_SYMBOL_SCAN_INTERVAL_MODE: "custom",
            CONF_SCAN_INTERVAL: {"seconds": 300},
        },
    )

    assert flow["type"] is FlowResultType.CREATE_ENTRY
    subentry = next(
        subentry
        for subentry in created["result"].subentries.values()
        if subentry.unique_id == "XYZ"
    )
    assert subentry.title == "XYZ"
    assert subentry.data == {
        "symbol": "XYZ",
        CONF_TARGET_CURRENCY: "EUR",
        CONF_NO_UNIT: True,
        CONF_SCAN_INTERVAL: 300,
    }


async def test_yaml_import(hass: HomeAssistant) -> None:
    """Test importing expanded YAML configuration."""
    with patch(
        "custom_components.yahoofinance.config_flow.persistent_notification.async_create"
    ) as mock_notify:
        result = await hass.config_entries.flow.async_init(
            DOMAIN,
            context={"source": "import"},
            data={
                CONF_SYMBOLS: [
                    {"symbol": "xyz", "scan_interval": "manual"},
                    "abc",
                ],
                CONF_SCAN_INTERVAL: timedelta(hours=1),
            },
        )

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["result"].unique_id == YAML_IMPORT_UNIQUE_ID
    assert result["data"][CONF_SYMBOLS] == [
        {"symbol": "XYZ", "scan_interval": "manual"},
        "ABC",
    ]
    assert result["data"][CONF_SCAN_INTERVAL] == 3600
    mock_notify.assert_called_once_with(
        hass,
        YAML_MIGRATION_NOTIFICATION_MESSAGE,
        title=YAML_MIGRATION_NOTIFICATION_TITLE,
        notification_id=YAML_MIGRATION_NOTIFICATION_ID,
    )

    duplicate = await hass.config_entries.flow.async_init(
        DOMAIN,
        context={"source": "import"},
        data={CONF_SYMBOLS: ["DEF"]},
    )
    assert duplicate["type"] is FlowResultType.ABORT
    assert duplicate["reason"] == "already_configured"


def test_interval_schemas_are_serializable() -> None:
    """The global and symbol subentry schemas serialize duration selectors."""
    serialized = probatio.to_field_list(
        _global_options_schema({}),
        custom_serializer=cv.custom_serializer,
    )

    scan_interval = next(
        field for field in serialized if field["name"] == CONF_SCAN_INTERVAL
    )
    assert scan_interval["selector"]["duration"] == {
        "enable_day": False,
        "enable_second": False,
        "allow_negative": False,
    }
    assert scan_interval["default"] == {
        "seconds": DEFAULT_SCAN_INTERVAL.total_seconds()
    }

    symbol_serialized = probatio.to_field_list(
        _symbol_subentry_schema(),
        custom_serializer=cv.custom_serializer,
    )
    symbol_interval = next(
        field for field in symbol_serialized if field["name"] == CONF_SCAN_INTERVAL
    )
    assert symbol_interval["selector"]["duration"] == {
        "enable_day": False,
        "enable_second": False,
        "allow_negative": False,
    }


async def test_options_flow_removes_symbol_settings_with_symbol(
    hass: HomeAssistant,
) -> None:
    """Removed symbols and their per-symbol settings are removed together."""
    created = await hass.config_entries.flow.async_init(
        DOMAIN,
        context={"source": "user"},
    )
    created = await hass.config_entries.flow.async_configure(
        created["flow_id"],
        {CONF_SYMBOLS: "abc, xyz"},
    )
    entry = created["result"]

    flow = await hass.config_entries.options.async_init(entry.entry_id)
    assert flow["menu_options"] == ["symbols", "global_settings", "finish"]
    flow = await hass.config_entries.options.async_configure(
        flow["flow_id"], {"next_step_id": "symbols"}
    )
    flow = await hass.config_entries.options.async_configure(
        flow["flow_id"], {CONF_SYMBOLS: "xyz, def"}
    )
    flow = await hass.config_entries.options.async_configure(
        flow["flow_id"], {"next_step_id": "finish"}
    )

    assert flow["data"][CONF_SYMBOLS] == ["XYZ", "DEF"]


async def test_options_flow_edits_global_settings(hass: HomeAssistant) -> None:
    """Global options can be changed without replacing the symbol list."""
    created = await hass.config_entries.flow.async_init(
        DOMAIN,
        context={"source": "user"},
    )
    created = await hass.config_entries.flow.async_configure(
        created["flow_id"],
        {CONF_SYMBOLS: "abc"},
    )
    entry = created["result"]

    flow = await hass.config_entries.options.async_init(entry.entry_id)
    flow = await hass.config_entries.options.async_configure(
        flow["flow_id"], {"next_step_id": "global_settings"}
    )
    flow = await hass.config_entries.options.async_configure(
        flow["flow_id"],
        {
            CONF_SCAN_INTERVAL_MODE: "interval",
            CONF_SCAN_INTERVAL: {"minutes": 10},
            CONF_DECIMAL_PLACES: 3,
        },
    )
    flow = await hass.config_entries.options.async_configure(
        flow["flow_id"], {"next_step_id": "finish"}
    )

    assert flow["type"] is FlowResultType.CREATE_ENTRY
    assert flow["data"][CONF_SYMBOLS] == ["ABC"]
    assert flow["data"][CONF_SCAN_INTERVAL] == 600
    assert flow["data"][CONF_DECIMAL_PLACES] == 3


async def test_options_flow_preserves_symbol_subentry_settings(
    hass: HomeAssistant,
) -> None:
    """Finishing options keeps settings configured on individual symbols."""
    created = await hass.config_entries.flow.async_init(
        DOMAIN,
        context={"source": "user"},
    )
    created = await hass.config_entries.flow.async_configure(
        created["flow_id"],
        {CONF_SYMBOLS: "abc"},
    )
    entry = created["result"]

    subentry_flow = await hass.config_entries.subentries.async_init(
        (entry.entry_id, SUBENTRY_TYPE_SYMBOL),
        context={"source": "user"},
    )
    await hass.config_entries.subentries.async_configure(
        subentry_flow["flow_id"],
        {
            "symbol": "xyz",
            CONF_TARGET_CURRENCY: "eur",
            CONF_NO_UNIT: True,
            CONF_SYMBOL_SCAN_INTERVAL_MODE: "custom",
            CONF_SCAN_INTERVAL: {"seconds": 300},
        },
    )

    flow = await hass.config_entries.options.async_init(entry.entry_id)
    flow = await hass.config_entries.options.async_configure(
        flow["flow_id"], {"next_step_id": "finish"}
    )

    subentries = {
        subentry.unique_id: subentry
        for subentry in entry.subentries.values()
        if subentry.subentry_type == SUBENTRY_TYPE_SYMBOL
    }
    assert subentries["ABC"].data == {"symbol": "ABC"}
    assert subentries["XYZ"].data == {
        "symbol": "XYZ",
        CONF_TARGET_CURRENCY: "EUR",
        CONF_NO_UNIT: True,
        CONF_SCAN_INTERVAL: 300,
    }


def test_normalize_symbols_preserves_existing_settings() -> None:
    """Test editing symbols keeps per-symbol settings and removes duplicates."""
    existing = [
        {
            "symbol": "ABC",
            "target_currency": "EUR",
            "scan_interval": "manual",
            "no_unit": True,
        },
        "XYZ",
    ]

    normalized = _normalize_symbols("def, abc, def", existing)

    assert normalized == [
        "DEF",
        {
            "symbol": "ABC",
            "target_currency": "EUR",
            "scan_interval": "manual",
            "no_unit": True,
        },
    ]
    assert _format_symbols(normalized) == "DEF, ABC"
