"""Tests for the Yahoo Finance config flow."""

from datetime import timedelta

import probatio
import pytest

from custom_components.yahoofinance.config_flow import (
    CONF_SCAN_INTERVAL_MODE,
    CONF_SYMBOL_SCAN_INTERVAL_MODE,
    _duration_selector_value,
    _format_symbols,
    _global_options_schema,
    _normalize_symbols,
    _scan_interval_seconds,
    _symbol_subentry_schema,
)
from custom_components.yahoofinance.const import (
    CONF_DECIMAL_PLACES,
    CONF_NO_UNIT,
    CONF_SHOW_TRENDING_ICON,
    CONF_SYMBOLS,
    CONF_TARGET_CURRENCY,
    DEFAULT_CONF_DECIMAL_PLACES,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
    SUBENTRY_TYPE_SYMBOL,
    YAML_DEPRECATED_ISSUE_ID,
    YAML_IMPORT_UNIQUE_ID,
)
from custom_components.yahoofinance.symbols import is_valid_symbol
from homeassistant.const import CONF_SCAN_INTERVAL
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import config_validation as cv, issue_registry as ir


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

    assert CONF_SCAN_INTERVAL not in result["data"]

    # Symbols are stored only as symbol subentries.
    assert CONF_SYMBOLS not in result["data"]

    entry = result["result"]
    assert {sub.unique_id: dict(sub.data) for sub in entry.subentries.values()} == {
        "XYZ": {"symbol": "XYZ"},
        "ABC": {"symbol": "ABC"},
    }


async def test_multiple_entries_not_allowed(hass: HomeAssistant) -> None:
    """Test that multiple config entries cannot be created."""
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
    assert second["type"] is FlowResultType.ABORT
    assert second["reason"] == "single_instance_allowed"
    assert len(hass.config_entries.async_entries(DOMAIN)) == 1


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


async def test_symbol_subentry_reconfigure_keeps_the_symbol(
    hass: HomeAssistant,
) -> None:
    """Reconfiguring changes the settings but never the symbol, its identity."""
    created = await hass.config_entries.flow.async_init(
        DOMAIN,
        context={"source": "user"},
    )
    created = await hass.config_entries.flow.async_configure(
        created["flow_id"],
        {CONF_SYMBOLS: "abc"},
    )
    entry = created["result"]
    subentry = next(iter(entry.subentries.values()))

    flow = await hass.config_entries.subentries.async_init(
        (entry.entry_id, SUBENTRY_TYPE_SYMBOL),
        context={"source": "reconfigure", "subentry_id": subentry.subentry_id},
    )
    assert flow["type"] is FlowResultType.FORM
    assert flow["step_id"] == "reconfigure"
    assert flow["description_placeholders"] == {"symbol": "ABC"}
    assert "symbol" not in flow["data_schema"].schema

    flow = await hass.config_entries.subentries.async_configure(
        flow["flow_id"],
        {CONF_NO_UNIT: True, CONF_SYMBOL_SCAN_INTERVAL_MODE: "manual"},
    )

    assert flow["type"] is FlowResultType.ABORT
    assert flow["reason"] == "reconfigure_successful"
    updated = entry.subentries[subentry.subentry_id]
    assert updated.title == "ABC"
    assert updated.unique_id == "ABC"
    assert updated.data == {
        "symbol": "ABC",
        CONF_NO_UNIT: True,
        CONF_SCAN_INTERVAL: "manual",
    }


async def test_yaml_import(hass: HomeAssistant) -> None:
    """Test importing expanded YAML configuration."""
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
    entry = result["result"]
    assert entry.unique_id == YAML_IMPORT_UNIQUE_ID
    # Symbols are stored only as symbol subentries.
    assert CONF_SYMBOLS not in result["data"]
    assert {sub.unique_id: dict(sub.data) for sub in entry.subentries.values()} == {
        "XYZ": {"symbol": "XYZ", "scan_interval": "manual"},
        "ABC": {"symbol": "ABC"},
    }
    assert result["data"][CONF_SCAN_INTERVAL] == 3600
    assert ir.async_get(hass).async_get_issue(DOMAIN, YAML_DEPRECATED_ISSUE_ID)

    duplicate = await hass.config_entries.flow.async_init(
        DOMAIN,
        context={"source": "import"},
        data={CONF_SYMBOLS: ["DEF"]},
    )
    assert duplicate["type"] is FlowResultType.ABORT
    assert duplicate["reason"] == "single_instance_allowed"


async def test_yaml_import_stores_only_changed_settings(hass: HomeAssistant) -> None:
    """Defaults filled in by the YAML schema and unused keys are not stored."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN,
        context={"source": "import"},
        data={
            CONF_SYMBOLS: ["abc"],
            CONF_SCAN_INTERVAL: DEFAULT_SCAN_INTERVAL,
            CONF_DECIMAL_PLACES: DEFAULT_CONF_DECIMAL_PLACES,
            CONF_SHOW_TRENDING_ICON: True,
            CONF_TARGET_CURRENCY: "EUR",
        },
    )

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"] == {CONF_SHOW_TRENDING_ICON: True}


@pytest.mark.parametrize(
    ("value", "valid"), [(-2, False), (-1, True), (0, True), (4, True)]
)
def test_decimal_places_range(value: int, valid: bool) -> None:
    """Decimal places accept -1 (no rounding) and up."""
    schema = _global_options_schema({})
    if valid:
        assert schema({CONF_DECIMAL_PLACES: value})[CONF_DECIMAL_PLACES] == value
    else:
        with pytest.raises(probatio.Invalid):
            schema({CONF_DECIMAL_PLACES: value})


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
        "enable_second": True,
        "allow_negative": False,
    }
    assert scan_interval["default"] == {"hours": 6, "minutes": 0, "seconds": 0}

    symbol_serialized = probatio.to_field_list(
        _symbol_subentry_schema(),
        custom_serializer=cv.custom_serializer,
    )
    symbol_interval = next(
        field for field in symbol_serialized if field["name"] == CONF_SCAN_INTERVAL
    )
    assert symbol_interval["selector"]["duration"] == {
        "enable_day": False,
        "enable_second": True,
        "allow_negative": False,
    }


async def test_options_flow_shows_only_global_settings(hass: HomeAssistant) -> None:
    """The options flow is a single settings form; symbols are not part of it."""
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

    assert flow["type"] is FlowResultType.FORM
    assert flow["step_id"] == "init"
    assert CONF_SYMBOLS not in flow["data_schema"].schema


async def test_options_flow_edits_global_settings(hass: HomeAssistant) -> None:
    """Global options are saved without touching the symbols."""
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
        flow["flow_id"],
        {
            CONF_SCAN_INTERVAL_MODE: "interval",
            CONF_SCAN_INTERVAL: {"minutes": 10},
            CONF_DECIMAL_PLACES: 3,
        },
    )

    assert flow["type"] is FlowResultType.CREATE_ENTRY
    assert CONF_SYMBOLS not in flow["data"]
    assert flow["data"][CONF_SCAN_INTERVAL] == 600
    assert flow["data"][CONF_DECIMAL_PLACES] == 3
    assert [sub.unique_id for sub in entry.subentries.values()] == ["ABC"]


async def test_options_flow_preserves_symbol_subentry_settings(
    hass: HomeAssistant,
) -> None:
    """Saving options keeps settings configured on individual symbols."""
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
    flow = await hass.config_entries.options.async_configure(flow["flow_id"], {})
    assert flow["type"] is FlowResultType.CREATE_ENTRY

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


def test_normalize_symbols_keeps_settings_and_removes_duplicates() -> None:
    """Symbols are upper-cased and de-duplicated; YAML dicts keep their settings."""
    yaml_symbols = [
        "def",
        {
            "symbol": "abc",
            "target_currency": "EUR",
            "scan_interval": "manual",
            "no_unit": True,
        },
        "DEF",
    ]

    normalized = _normalize_symbols(yaml_symbols)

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
    assert _normalize_symbols("def, abc, def") == ["DEF", "ABC"]


@pytest.mark.parametrize(
    ("interval", "expected"),
    [
        (21600, {"hours": 6, "minutes": 0, "seconds": 0}),
        (21600.0, {"hours": 6, "minutes": 0, "seconds": 0}),
        (timedelta(hours=1, minutes=30), {"hours": 1, "minutes": 30, "seconds": 0}),
        (45, {"hours": 0, "minutes": 0, "seconds": 45}),
        (90, {"hours": 0, "minutes": 1, "seconds": 30}),
        ({"minutes": 10}, {"hours": 0, "minutes": 10, "seconds": 0}),
        (90061, {"hours": 25, "minutes": 1, "seconds": 1}),
    ],
)
def test_duration_selector_value_is_split_into_fields(interval, expected) -> None:
    """The default is split into the fields the duration selector displays."""
    assert _duration_selector_value(interval) == expected


@pytest.mark.parametrize("seconds", [30, 45, 90, 600, 21600, 90061])
def test_duration_selector_value_round_trips(seconds: int) -> None:
    """A stored interval survives being shown in and submitted from the selector."""
    assert _scan_interval_seconds(_duration_selector_value(seconds)) == seconds


def test_scan_interval_minimum_is_reachable_from_the_selector() -> None:
    """The 30 second minimum can be entered, anything below it is rejected."""
    assert _scan_interval_seconds({"seconds": 30}) == 30
    with pytest.raises(probatio.Invalid):
        _scan_interval_seconds({"seconds": 29})


def test_global_schema_shows_imported_sub_minute_interval() -> None:
    """An interval imported from YAML that is below a minute is representable."""
    serialized = probatio.to_field_list(
        _global_options_schema({CONF_SCAN_INTERVAL: 45}),
        custom_serializer=cv.custom_serializer,
    )
    scan_interval = next(
        field for field in serialized if field["name"] == CONF_SCAN_INTERVAL
    )
    assert scan_interval["default"] == {"hours": 0, "minutes": 0, "seconds": 45}


async def test_options_flow_accepts_second_granularity(hass: HomeAssistant) -> None:
    """Global settings accept an interval that is not a whole number of minutes."""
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
        flow["flow_id"],
        {
            CONF_SCAN_INTERVAL_MODE: "interval",
            CONF_SCAN_INTERVAL: {"seconds": 45},
        },
    )

    assert flow["type"] is FlowResultType.CREATE_ENTRY
    assert flow["data"][CONF_SCAN_INTERVAL] == 45


async def test_options_flow_rejects_interval_below_minimum(
    hass: HomeAssistant,
) -> None:
    """An interval below the minimum is reported as an error on the field."""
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
        flow["flow_id"],
        {
            CONF_SCAN_INTERVAL_MODE: "interval",
            CONF_SCAN_INTERVAL: {"seconds": 10},
        },
    )

    assert flow["type"] is FlowResultType.FORM
    assert flow["step_id"] == "init"
    assert flow["errors"] == {CONF_SCAN_INTERVAL: "invalid_scan_interval"}


@pytest.mark.parametrize(
    ("symbol", "valid"),
    [
        ("AAPL", True),
        ("^GSPC", True),
        ("EURUSD=X", True),
        ("BRK-B", True),
        ("RBOT.L", True),
        ("", False),
        ("AAPL MSFT", False),
        ("AAPL,MSFT", False),
        ("AAPL&X=1", False),
        ("A/B", False),
        ("A%20B", False),
    ],
)
def test_is_valid_symbol(symbol: str, valid: bool) -> None:
    """Symbols are joined into the quote URL unescaped, so separators are rejected."""
    assert is_valid_symbol(symbol) is valid


async def test_user_flow_splits_symbols_on_whitespace(hass: HomeAssistant) -> None:
    """Symbols can be separated by commas, whitespace or both."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN,
        context={"source": "user"},
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {CONF_SYMBOLS: "aapl msft,ibm"},
    )

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert {sub.unique_id for sub in result["result"].subentries.values()} == {
        "AAPL",
        "MSFT",
        "IBM",
    }


async def test_user_flow_rejects_invalid_symbol(hass: HomeAssistant) -> None:
    """A symbol with URL-reserved characters is reported on the symbols field."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN,
        context={"source": "user"},
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {CONF_SYMBOLS: "aapl&x=1"},
    )

    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {CONF_SYMBOLS: "invalid_symbol"}


@pytest.mark.parametrize(
    ("user_input", "errors"),
    [
        ({"symbol": "a/b"}, {"symbol": "invalid_symbol"}),
        (
            {"symbol": "xyz", CONF_TARGET_CURRENCY: "euro"},
            {CONF_TARGET_CURRENCY: "invalid_currency"},
        ),
        (
            {"symbol": "xyz", CONF_TARGET_CURRENCY: "e1r"},
            {CONF_TARGET_CURRENCY: "invalid_currency"},
        ),
    ],
)
async def test_symbol_subentry_flow_rejects_invalid_input(
    hass: HomeAssistant, user_input: dict, errors: dict
) -> None:
    """Invalid symbols and currency codes are reported on their own field."""
    created = await hass.config_entries.flow.async_init(
        DOMAIN,
        context={"source": "user"},
    )
    created = await hass.config_entries.flow.async_configure(
        created["flow_id"],
        {CONF_SYMBOLS: "abc"},
    )
    entry = created["result"]

    flow = await hass.config_entries.subentries.async_init(
        (entry.entry_id, SUBENTRY_TYPE_SYMBOL),
        context={"source": "user"},
    )
    flow = await hass.config_entries.subentries.async_configure(
        flow["flow_id"], user_input
    )

    assert flow["type"] is FlowResultType.FORM
    assert flow["errors"] == errors
    assert [sub.unique_id for sub in entry.subentries.values()] == ["ABC"]
