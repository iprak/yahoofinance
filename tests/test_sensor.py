"""Tests for Yahoo Finance component."""

import copy
from unittest.mock import AsyncMock, MagicMock, Mock, PropertyMock, patch

import pytest
from pytest_homeassistant.common import MockConfigEntry

from custom_components.yahoofinance import (
    DEFAULT_SCAN_INTERVAL,
    SymbolDefinition,
    YahooSymbolUpdateCoordinator,
    sensor as sensor_module,
)
from custom_components.yahoofinance.const import (
    ATTR_CURRENCY_SYMBOL,
    ATTR_TRENDING,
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
    DATA_CURRENCY_SYMBOL,
    DATA_DIVIDEND_DATE,
    DATA_LONG_NAME,
    DATA_OVERNIGHT_MARKET_PRICE,
    DATA_OVERNIGHT_MARKET_TIME,
    DATA_POST_MARKET_TIME,
    DATA_PRE_MARKET_PRICE,
    DATA_PRE_MARKET_TIME,
    DATA_REGULAR_MARKET_PREVIOUS_CLOSE,
    DATA_REGULAR_MARKET_PRICE,
    DATA_REGULAR_MARKET_TIME,
    DATA_SHORT_NAME,
    DEFAULT_CONF_DECIMAL_PLACES,
    DEFAULT_CONF_INCLUDE_FIFTY_DAY_VALUES,
    DEFAULT_CONF_INCLUDE_OVERNIGHT_VALUES,
    DEFAULT_CONF_INCLUDE_POST_VALUES,
    DEFAULT_CONF_INCLUDE_PRE_VALUES,
    DEFAULT_CONF_INCLUDE_TWO_HUNDRED_DAY_VALUES,
    DEFAULT_CONF_SHOW_CURRENCY_SYMBOL_AS_UNIT,
    DEFAULT_CONF_SHOW_OFF_MARKET_VALUES,
    DEFAULT_CONF_SHOW_TRENDING_ICON,
    DEFAULT_CURRENCY,
    DEFAULT_CURRENCY_SYMBOL,
    DEFAULT_NUMERIC_DATA_GROUP,
    DOMAIN,
    MANUAL_SCAN_INTERVAL,
    NUMERIC_DATA_GROUPS,
    SUBENTRY_TYPE_SYMBOL,
    YAHOO_QUOTE_URL,
)
from custom_components.yahoofinance.sensor import YahooFinanceSensor, async_setup_entry
from homeassistant.const import CONF_SCAN_INTERVAL
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.device_registry import DeviceEntryType

from . import TEST_SYMBOL

SESSION = async_get_clientsession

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
    CONF_SHOW_OFF_MARKET_VALUES: DEFAULT_CONF_SHOW_OFF_MARKET_VALUES,
    "numeric_values_to_include": ["default"],
}

YSUC = "custom_components.yahoofinance.YahooSymbolUpdateCoordinator"


def build_mock_symbol_data(
    symbol,
    market_price,
    currency="USD",
):
    """Build mock data for a symbol."""
    source_data = {
        DATA_CURRENCY_SYMBOL: currency,
        DATA_LONG_NAME: f"Symbol {symbol} Long",
        DATA_SHORT_NAME: f"Symbol {symbol}",
        DATA_REGULAR_MARKET_PRICE: market_price,
    }
    return YahooSymbolUpdateCoordinator.parse_symbol_data(source_data)


def build_mock_coordinator(
    hass: HomeAssistant, last_update_success, symbol, market_price
):
    """Build a mock data coordinator."""
    return Mock(
        data={symbol: build_mock_symbol_data(symbol, market_price)},
        hass=hass,
        last_update_success=last_update_success,
    )


def build_mock_coordinator_for_conversion(
    hass: HomeAssistant,
    symbol,
    market_price,
    currency,
    target_currency,
    target_market_price,
):
    """Build a mock data coordinator with conversion data."""

    # Mock target_symbol as done in sensor.py
    target_symbol = f"{currency}{target_currency}=X".upper()
    return Mock(
        data={
            symbol: build_mock_symbol_data(symbol, market_price, currency),
            target_symbol: build_mock_symbol_data(
                target_symbol, target_market_price, target_currency
            ),
        },
        hass=hass,
        last_update_success=True,
    )


DEFAULT_KEY = int(DEFAULT_SCAN_INTERVAL.total_seconds())


def coordinators_for(coordinator, key=DEFAULT_KEY) -> dict:
    """Return the per-entry coordinator mapping expected by the sensor."""
    return {key: coordinator}


def build_entry(symbols: list[dict | str], data: dict | None = None) -> MockConfigEntry:
    """Build a config entry with one symbol subentry for each symbol."""
    subentries = []
    for item in symbols:
        symbol_data = {"symbol": item} if isinstance(item, str) else dict(item)
        subentries.append(
            {
                "data": symbol_data,
                "subentry_type": SUBENTRY_TYPE_SYMBOL,
                "title": symbol_data["symbol"],
                "unique_id": symbol_data["symbol"],
                "subentry_id": f"sub_{symbol_data['symbol']}",
            }
        )
    return MockConfigEntry(domain=DOMAIN, data=data or {}, subentries_data=subentries)


def added_sensors(async_add_entities: MagicMock) -> dict[str | None, list]:
    """Return the sensors passed to async_add_entities, by config_subentry_id."""
    added: dict[str | None, list] = {}
    for call in async_add_entities.call_args_list:
        added.setdefault(call.kwargs.get("config_subentry_id"), []).extend(call.args[0])
    return added


async def test_setup_entry(hass: HomeAssistant) -> None:
    """Test sensor platform setup from a config entry."""

    async_add_entities = MagicMock()
    mock_coordinator = build_mock_coordinator(hass, True, TEST_SYMBOL, 12)

    entry = build_entry([TEST_SYMBOL])
    entry.add_to_hass(hass)
    entry.runtime_data = coordinators_for(mock_coordinator)

    await async_setup_entry(hass, entry, async_add_entities)

    assert async_add_entities.called
    added = added_sensors(async_add_entities)
    assert list(added) == [f"sub_{TEST_SYMBOL}"]
    sensors = added[f"sub_{TEST_SYMBOL}"]
    assert [sensor.unique_id for sensor in sensors] == [TEST_SYMBOL]
    assert sensors[0].coordinator is mock_coordinator
    # Sensor setup relies solely on the config entry, not on shared domain data.
    assert DOMAIN not in hass.data


async def test_setup_entry_links_each_sensor_to_its_subentry(
    hass: HomeAssistant,
) -> None:
    """Each symbol's sensor is added for the subentry that defines it."""

    async_add_entities = MagicMock()
    mock_coordinator = build_mock_coordinator(hass, True, "AAA", 1)

    entry = build_entry(["AAA", "BBB"])
    entry.add_to_hass(hass)
    entry.runtime_data = coordinators_for(mock_coordinator)

    await async_setup_entry(hass, entry, async_add_entities)

    added = added_sensors(async_add_entities)
    assert {
        subentry_id: [sensor.unique_id for sensor in sensors]
        for subentry_id, sensors in added.items()
    } == {"sub_AAA": ["AAA"], "sub_BBB": ["BBB"]}


async def test_setup_entry_ignores_symbols_in_entry_data(
    hass: HomeAssistant,
) -> None:
    """Symbols come only from subentries; a `symbols` list in entry data is ignored."""

    async_add_entities = MagicMock()
    mock_coordinator = build_mock_coordinator(hass, True, TEST_SYMBOL, 12)

    entry = MockConfigEntry(domain=DOMAIN, data={"symbols": [TEST_SYMBOL]})
    entry.add_to_hass(hass)
    entry.runtime_data = coordinators_for(mock_coordinator)

    await async_setup_entry(hass, entry, async_add_entities)

    async_add_entities.assert_not_called()


async def test_setup_entry_uses_coordinator_matching_symbol_interval(
    hass: HomeAssistant,
) -> None:
    """Each sensor is bound to the coordinator for its own scan interval."""

    async_add_entities = MagicMock()
    default_coordinator = build_mock_coordinator(hass, True, "AAA", 1)
    custom_coordinator = build_mock_coordinator(hass, True, "BBB", 2)
    manual_coordinator = build_mock_coordinator(hass, True, "CCC", 3)

    entry = build_entry(
        [
            "AAA",
            {"symbol": "BBB", CONF_SCAN_INTERVAL: 300},
            {"symbol": "CCC", CONF_SCAN_INTERVAL: MANUAL_SCAN_INTERVAL},
        ]
    )
    entry.add_to_hass(hass)
    entry.runtime_data = {
        DEFAULT_KEY: default_coordinator,
        300: custom_coordinator,
        MANUAL_SCAN_INTERVAL: manual_coordinator,
    }

    await async_setup_entry(hass, entry, async_add_entities)

    sensors = {
        sensor.unique_id: sensor
        for group in added_sensors(async_add_entities).values()
        for sensor in group
    }
    assert sensors["AAA"].coordinator is default_coordinator
    assert sensors["BBB"].coordinator is custom_coordinator
    assert sensors["CCC"].coordinator is manual_coordinator


def test_legacy_yaml_platform_setup_is_gone() -> None:
    """The sensor platform is only set up from config entries."""
    assert not hasattr(sensor_module, "async_setup_platform")


def test_sensor_requires_coordinators(hass: HomeAssistant) -> None:
    """Coordinators must be provided, there is no hass.data fallback."""
    mock_coordinator = build_mock_coordinator(hass, True, "XYZ", 12)

    with pytest.raises(TypeError):
        YahooFinanceSensor(  # pylint: disable=no-value-for-parameter
            hass, mock_coordinator, SymbolDefinition("XYZ"), DEFAULT_OPTIONAL_CONFIG
        )


def test_find_symbol_data_searches_all_entry_coordinators(
    hass: HomeAssistant,
) -> None:
    """Conversion data is located in any coordinator owned by the entry."""
    own = build_mock_coordinator(hass, True, "XYZ", 12)
    other = build_mock_coordinator(hass, True, "EURUSD=X", 1.1)
    empty = Mock(data=None, hass=hass, last_update_success=True)

    sensor = YahooFinanceSensor(
        hass,
        own,
        SymbolDefinition("XYZ"),
        DEFAULT_OPTIONAL_CONFIG,
        {DEFAULT_KEY: own, 300: other, MANUAL_SCAN_INTERVAL: empty},
    )

    assert sensor._find_symbol_data("EURUSD=X") is other.data["EURUSD=X"]  # noqa: SLF001
    assert sensor._find_symbol_data("MISSING=X") is None  # noqa: SLF001


def test_find_symbol_data_does_not_use_hass_data() -> None:
    """Lookups are scoped to the entry's coordinators, never hass.data."""
    mock_hass = MagicMock()
    mock_hass.states.async_available.return_value = True
    own = build_mock_coordinator(mock_hass, True, "XYZ", 12)

    sensor = YahooFinanceSensor(
        mock_hass,
        own,
        SymbolDefinition("XYZ"),
        DEFAULT_OPTIONAL_CONFIG,
        coordinators_for(own),
    )
    type(mock_hass).data = PropertyMock(
        side_effect=AssertionError("hass.data must not be accessed")
    )

    assert sensor._find_symbol_data("EURUSD=X") is None  # noqa: SLF001


@pytest.mark.parametrize(
    ("last_update_success", "symbol", "market_price", "expected_market_price"),
    [(True, "XYZ", 12, 12), (False, "^ABC", 0.1221, 0.12), (True, "BOB", 6.156, 6.16)],
)
def test_sensor_creation(
    hass: HomeAssistant,
    last_update_success,
    symbol,
    market_price,
    expected_market_price,
) -> None:
    """Test sensor status based on the expected_market_price."""

    mock_coordinator = build_mock_coordinator(
        hass, last_update_success, symbol, market_price
    )

    sensor = YahooFinanceSensor(
        hass,
        mock_coordinator,
        SymbolDefinition(symbol),
        DEFAULT_OPTIONAL_CONFIG,
        coordinators_for(mock_coordinator),
    )

    # Force sensor update from coordinator
    sensor.update_properties()

    assert sensor.available is last_update_success

    # state represents the rounded market price
    assert sensor.state == expected_market_price
    assert sensor.name is None
    assert sensor.device_info.name == f"Symbol {symbol} Long"

    attributes = sensor.extra_state_attributes
    # Sensor would be trending up because _previous_close is 0.
    assert attributes[ATTR_TRENDING] == "up"

    # All numeric values besides DATA_REGULAR_MARKET_PRICE should be 0
    for value in NUMERIC_DATA_GROUPS[DEFAULT_NUMERIC_DATA_GROUP]:
        key = value[0]
        if (
            (key != DATA_REGULAR_MARKET_PRICE)  # noqa: PLR1714
            and (key != DATA_DIVIDEND_DATE)
            and (key != DATA_REGULAR_MARKET_TIME)
            and (key != DATA_PRE_MARKET_TIME)
            and (key != DATA_POST_MARKET_TIME)
        ):
            assert attributes[key] == 0

    # Since we did not provide any data so currency should be the default value
    assert sensor.unit_of_measurement == DEFAULT_CURRENCY
    assert attributes[ATTR_CURRENCY_SYMBOL] == DEFAULT_CURRENCY_SYMBOL

    assert sensor.should_poll is False


@pytest.mark.parametrize(
    ("market_price", "decimal_places", "expected_market_price"),
    [
        (12.12645, 2, 12.13),
        (12.12345, 1, 12.1),
        (12.12345, 0, 12),
        (12.12345, -1, 12.12345),
    ],
)
def test_sensor_decimal_placs(
    hass: HomeAssistant, market_price, decimal_places, expected_market_price
) -> None:
    """Tests numeric value rounding."""

    symbol = "XYZ"
    mock_coordinator = build_mock_coordinator(hass, True, symbol, market_price)

    config = copy.deepcopy(DEFAULT_OPTIONAL_CONFIG)
    config[CONF_DECIMAL_PLACES] = decimal_places

    sensor = YahooFinanceSensor(
        hass,
        mock_coordinator,
        SymbolDefinition(symbol),
        config,
        coordinators_for(mock_coordinator),
    )

    sensor.update_properties()

    assert sensor.available is True

    # state represents the rounded market price
    assert sensor.state == expected_market_price


@pytest.mark.parametrize(
    ("last_update_success", "symbol", "market_price"), [(True, "XYZ", 12)]
)
def test_sensor_data_when_coordinator_is_missing_symbol_data(
    hass: HomeAssistant, last_update_success, symbol, market_price
) -> None:
    """Test sensor status when data coordinator does not have data for that symbol."""

    mock_coordinator = build_mock_coordinator(
        hass, last_update_success, symbol, market_price
    )

    # Create a sensor for some other symbol
    symbol_to_test = "ABC"
    sensor = YahooFinanceSensor(
        hass,
        mock_coordinator,
        SymbolDefinition(symbol_to_test),
        DEFAULT_OPTIONAL_CONFIG,
        coordinators_for(mock_coordinator),
    )

    sensor.update_properties()

    # Coordinator does not have data for this symbol
    assert sensor.available is False
    assert sensor.state is None
    # Symbol is used as name when there is no data
    assert sensor.device_info.name == symbol_to_test


def test_sensor_data_when_coordinator_returns_none(hass: HomeAssistant) -> None:
    """Test sensor status when data coordinator does not have any data."""

    symbol = "XYZ"
    mock_coordinator = Mock(
        data=None,
        hass=hass,
        last_update_success=False,
    )

    sensor = YahooFinanceSensor(
        hass,
        mock_coordinator,
        SymbolDefinition(symbol),
        DEFAULT_OPTIONAL_CONFIG,
        coordinators_for(mock_coordinator),
    )

    sensor.update_properties()

    assert sensor.available is False

    assert sensor.state is None
    # Since we do not have data so the name will be the symbol
    assert sensor.device_info.name == symbol


def test_sensor_name_when_short_name_is_symbol(hass: HomeAssistant) -> None:
    """Test sensor status when data coordinator does not have any data."""

    symbol = "0P00008F5Y.L"
    long_name = f"Symbol {symbol} Long"

    source_data = {
        DATA_CURRENCY_SYMBOL: "USD",
        DATA_LONG_NAME: f"Symbol {symbol} Long",
        DATA_SHORT_NAME: symbol.lower(),
        DATA_REGULAR_MARKET_PRICE: 1.00,
    }
    symbol_data = YahooSymbolUpdateCoordinator.parse_symbol_data(source_data)

    mock_coordinator = Mock(
        data={symbol: symbol_data},
        hass=hass,
        last_update_success=False,
    )

    sensor = YahooFinanceSensor(
        hass,
        mock_coordinator,
        SymbolDefinition(symbol),
        DEFAULT_OPTIONAL_CONFIG,
        coordinators_for(mock_coordinator),
    )

    sensor.update_properties()

    assert sensor.available is False
    assert sensor.device_info.name == long_name


async def test_sensor_update_calls_coordinator(hass: HomeAssistant) -> None:
    """Test sensor data update."""

    symbol = "XYZ"
    mock_coordinator = build_mock_coordinator(hass, True, symbol, None)
    mock_coordinator.async_request_refresh = AsyncMock(return_value=None)
    sensor = YahooFinanceSensor(
        hass,
        mock_coordinator,
        SymbolDefinition(symbol),
        DEFAULT_OPTIONAL_CONFIG,
        coordinators_for(mock_coordinator),
    )

    await sensor.async_update()
    assert mock_coordinator.async_request_refresh.call_count == 1


def test_device_info_exposes_symbol_details() -> None:
    """Ensure each entity registers a per-symbol device."""

    mock_hass = MagicMock()
    mock_hass.states.async_available.return_value = True

    symbol = "XYZ"
    mock_coordinator = build_mock_coordinator(mock_hass, True, symbol, 12)
    sensor = YahooFinanceSensor(
        mock_hass,
        mock_coordinator,
        SymbolDefinition(symbol),
        DEFAULT_OPTIONAL_CONFIG,
        coordinators_for(mock_coordinator),
    )

    sensor.update_properties()
    info = sensor.device_info

    assert info["entry_type"] is DeviceEntryType.SERVICE
    assert info["identifiers"] == {(DOMAIN, symbol)}
    assert info["configuration_url"] == f"{YAHOO_QUOTE_URL}{symbol}"
    assert info["manufacturer"] == "Yahoo"
    assert info["name"] == "Symbol XYZ Long"


async def test_device_is_renamed_once_names_are_known(hass: HomeAssistant) -> None:
    """A device registered before the first quote gets the company name later."""
    symbol = "XYZ"
    entry = build_entry([symbol])
    entry.add_to_hass(hass)

    device_registry = dr.async_get(hass)
    device = device_registry.async_get_or_create(
        config_entry_id=entry.entry_id,
        identifiers={(DOMAIN, symbol)},
        name=f"Yahoo Finance {symbol}",
        model=symbol,
    )
    device_registry.async_update_device(device.id, name_by_user="My stock")

    mock_coordinator = build_mock_coordinator(hass, True, symbol, 12)
    sensor = YahooFinanceSensor(
        hass,
        mock_coordinator,
        SymbolDefinition(symbol),
        DEFAULT_OPTIONAL_CONFIG,
        coordinators_for(mock_coordinator),
    )
    sensor.hass = hass
    sensor.device_entry = device_registry.async_get(device.id)

    sensor.update_properties()
    sensor._async_update_device()

    updated = device_registry.async_get(device.id)
    assert sensor.device_info.name == "Symbol XYZ Long"
    # The name the user chose is left alone.
    assert updated.name_by_user == "My stock"


@pytest.mark.parametrize(
    ("market_price", "previous_close", "show_trending", "expected_trend"),
    [
        (12, 12, False, "neutral"),
        (12, 12.1, False, "down"),
        (12, 11, False, "up"),
        (12, 12, True, "neutral"),
        (12, 12.1, True, "down"),
        (12, 11, True, "up"),
    ],
)
def test_sensor_trend(
    hass: HomeAssistant, market_price, previous_close, show_trending, expected_trend
) -> None:
    """Test sensor trending status."""

    symbol = "XYZ"
    mock_coordinator = build_mock_coordinator(hass, True, symbol, market_price)
    mock_coordinator.data[symbol][DATA_REGULAR_MARKET_PREVIOUS_CLOSE] = previous_close

    config = copy.deepcopy(DEFAULT_OPTIONAL_CONFIG)
    config[CONF_SHOW_TRENDING_ICON] = show_trending

    sensor = YahooFinanceSensor(
        hass,
        mock_coordinator,
        SymbolDefinition(symbol),
        config,
        coordinators_for(mock_coordinator),
    )

    sensor.update_properties()

    assert sensor.available is True

    # ATTR_TRENDING should always reflect the trending status regarding of CONF_SHOW_TRENDING_ICON
    assert sensor.extra_state_attributes[ATTR_TRENDING] == expected_trend

    if show_trending:
        assert sensor.icon == f"mdi:trending-{expected_trend}"
    else:
        currency = sensor.unit_of_measurement
        lower_currency = currency.lower()
        assert sensor.icon == f"mdi:currency-{lower_currency}"


def test_sensor_trending_state_is_not_populate_if_previous_closing_missing(
    hass: HomeAssistant,
) -> None:
    """The trending state is None if _previous_close is None for some reason."""

    symbol = "XYZ"
    mock_coordinator = build_mock_coordinator(hass, True, symbol, 12)

    # Force update _previous_close to None
    mock_coordinator.data[symbol][DATA_REGULAR_MARKET_PREVIOUS_CLOSE] = None

    config = copy.deepcopy(DEFAULT_OPTIONAL_CONFIG)
    config[CONF_SHOW_TRENDING_ICON] = True

    sensor = YahooFinanceSensor(
        hass,
        mock_coordinator,
        SymbolDefinition(symbol),
        config,
        coordinators_for(mock_coordinator),
    )

    sensor.update_properties()

    assert sensor.available is True

    # ATTR_TRENDING should always reflect the trending status regarding of CONF_SHOW_TRENDING_ICON
    assert (ATTR_TRENDING in sensor.extra_state_attributes) is False

    # icon is based on the currency
    currency = sensor.unit_of_measurement
    lower_currency = currency.lower()
    assert sensor.icon == f"mdi:currency-{lower_currency}"


async def test_data_from_json(
    hass: HomeAssistant, multiple_sample_data, mocked_crumb_coordinator
) -> None:
    """Tests data update from json."""

    symbols, json_data = multiple_sample_data
    coordinator = YahooSymbolUpdateCoordinator(
        symbols, hass, DEFAULT_SCAN_INTERVAL, mocked_crumb_coordinator, SESSION
    )
    coordinator.get_json = AsyncMock(return_value=json_data)

    await coordinator.async_refresh()
    await hass.async_block_till_done()

    sensors = []
    for symbol in symbols:
        sensor = YahooFinanceSensor(
            hass,
            coordinator,
            SymbolDefinition(symbol),
            DEFAULT_OPTIONAL_CONFIG,
            coordinators_for(coordinator),
        )
        sensors.append(sensor)

    for sensor in sensors:
        sensor.update_properties()
        assert sensor.available is True

        attributes = sensor.extra_state_attributes

        assert sensor.state is not None
        assert attributes["regularMarketChange"] is not None

        for group_key, group_items in NUMERIC_DATA_GROUPS.items():
            # Data for DEFAULT_NUMERIC_DATA_GROUP should be present
            if group_key == DEFAULT_NUMERIC_DATA_GROUP:
                for item in group_items:
                    data_key = item[0]
                    assert data_key in attributes
            else:
                # There should not be any optional data present
                for item in group_items:
                    data_key = item[0]
                    assert data_key not in attributes


@pytest.mark.parametrize(
    ("optional_feature"),
    [
        (CONF_INCLUDE_FIFTY_DAY_VALUES),
        (CONF_INCLUDE_OVERNIGHT_VALUES),
        (CONF_INCLUDE_PRE_VALUES),
        (CONF_INCLUDE_POST_VALUES),
        (CONF_INCLUDE_TWO_HUNDRED_DAY_VALUES),
        (CONF_INCLUDE_FIFTY_TWO_WEEK_VALUES),
        (CONF_INCLUDE_DIVIDEND_VALUES),
    ],
)
async def test_optional_data_from_json(
    hass: HomeAssistant,
    multiple_sample_data,
    mocked_crumb_coordinator,
    optional_feature,
) -> None:
    """Tests data update of optional feature sets from json."""

    symbols, json_data = multiple_sample_data
    coordinator = YahooSymbolUpdateCoordinator(
        symbols, hass, DEFAULT_SCAN_INTERVAL, mocked_crumb_coordinator, SESSION
    )
    coordinator.get_json = AsyncMock(return_value=json_data)

    await coordinator.async_refresh()
    await hass.async_block_till_done()

    config = copy.deepcopy(DEFAULT_OPTIONAL_CONFIG)
    config[optional_feature] = True

    sensors = []
    for symbol in symbols:
        sensor = YahooFinanceSensor(
            hass,
            coordinator,
            SymbolDefinition(symbol),
            config,
            coordinators_for(coordinator),
        )
        sensors.append(sensor)

    for sensor in sensors:
        sensor.update_properties()
        attributes = sensor.extra_state_attributes

        for group_key, group_items in NUMERIC_DATA_GROUPS.items():
            # Data for optional feature should be present
            if group_key == optional_feature:
                for item in group_items:
                    data_key = item[0]
                    assert data_key in attributes


@pytest.mark.parametrize(
    ("symbol", "expected_market_price"),
    [
        ("ADYEN", 1396.4),
        ("Alibaba Group Holding Limited", 121.17),
        ("Apple Inc.", 231.18),
    ],
)
async def test_show_off_market(
    hass: HomeAssistant,
    multiple_sample_data,
    mocked_crumb_coordinator,
    symbol,
    expected_market_price,
) -> None:
    """Tests data update to show pre/post market prices."""

    symbols, json_data = multiple_sample_data
    coordinator = YahooSymbolUpdateCoordinator(
        symbols, hass, DEFAULT_SCAN_INTERVAL, mocked_crumb_coordinator, SESSION
    )
    coordinator.get_json = AsyncMock(return_value=json_data)

    await coordinator.async_refresh()
    await hass.async_block_till_done()

    config = copy.deepcopy(DEFAULT_OPTIONAL_CONFIG)
    config[CONF_SHOW_OFF_MARKET_VALUES] = True

    sensors = []
    for s in symbols:
        sensor = YahooFinanceSensor(
            hass,
            coordinator,
            SymbolDefinition(s),
            config,
            coordinators_for(coordinator),
        )
        sensors.append(sensor)

    for sensor in sensors:
        sensor.update_properties()
        if symbol == sensor.device_info.name:
            assert sensor.state == expected_market_price


@pytest.mark.parametrize(
    ("show_off_market", "pre_time", "expected_price"),
    [
        (True, 0, 328.69),
        (False, 0, 327.68),
        (True, 1797410000, 330.1),
    ],
)
def test_show_off_market_overnight(
    hass: HomeAssistant,
    show_off_market: bool,
    pre_time: int,
    expected_price: float,
) -> None:
    """Tests overnight market price selection and attributes."""
    symbol = "AAPL"
    source_data = {
        DATA_CURRENCY_SYMBOL: "USD",
        DATA_LONG_NAME: "Apple Inc.",
        DATA_SHORT_NAME: "Apple Inc.",
        DATA_REGULAR_MARKET_PRICE: 327.68,
        DATA_REGULAR_MARKET_TIME: 1797368401,
        DATA_OVERNIGHT_MARKET_PRICE: 328.69,
        DATA_OVERNIGHT_MARKET_TIME: 1797405006,
        "overnightMarketChange": 1.01,
        "overnightMarketChangePercent": 0.3082,
        DATA_PRE_MARKET_PRICE: 330.1,
        DATA_PRE_MARKET_TIME: pre_time,
    }
    parsed = YahooSymbolUpdateCoordinator.parse_symbol_data(source_data)
    mock_coordinator = Mock(
        data={symbol: parsed},
        hass=hass,
        last_update_success=True,
    )

    config = copy.deepcopy(DEFAULT_OPTIONAL_CONFIG)
    config[CONF_INCLUDE_OVERNIGHT_VALUES] = True
    config[CONF_SHOW_OFF_MARKET_VALUES] = show_off_market

    sensor = YahooFinanceSensor(
        hass,
        mock_coordinator,
        SymbolDefinition(symbol),
        config,
        coordinators_for(mock_coordinator),
    )
    sensor.update_properties()

    assert sensor.state == expected_price
    attrs = sensor.extra_state_attributes
    assert attrs["overnightMarketPrice"] == 328.69
    assert attrs["overnightMarketChange"] == 1.01
    assert attrs["overnightMarketChangePercent"] == 0.31
    assert isinstance(attrs["overnightMarketTime"], str)


@pytest.mark.parametrize(
    ("value", "conversion", "expected"),
    [(123.5, 1, 123.5), (None, 1, None), (123.5, None, 123.5)],
)
def test_safe_convert(value, conversion, expected) -> None:
    """Test value conversion."""
    assert YahooFinanceSensor.safe_convert(value, conversion) == expected


def test_conversion(hass: HomeAssistant) -> None:
    """Numeric values get multiplied based on conversion currency."""

    symbol = "XYZ"
    mock_coordinator = build_mock_coordinator_for_conversion(
        hass, symbol, 12, "USD", "CHF", 1.5
    )

    # Force update _previous_close to None
    mock_coordinator.data[symbol][DATA_REGULAR_MARKET_PREVIOUS_CLOSE] = None

    sensor = YahooFinanceSensor(
        hass,
        mock_coordinator,
        SymbolDefinition(symbol, target_currency="CHF"),
        DEFAULT_OPTIONAL_CONFIG,
        coordinators_for(mock_coordinator),
    )

    sensor.update_properties()

    assert sensor.available is True
    assert sensor.state == (12 * 1.5)


def test_conversion_GBp(hass: HomeAssistant) -> None:
    """Numeric values get multiplied based on conversion currency."""

    symbol = "XYZ"
    mock_coordinator = build_mock_coordinator_for_conversion(
        hass, symbol, 200, "GBp", "CHF", 1.5
    )

    # Force update _previous_close to None
    mock_coordinator.data[symbol][DATA_REGULAR_MARKET_PREVIOUS_CLOSE] = None

    sensor = YahooFinanceSensor(
        hass,
        mock_coordinator,
        SymbolDefinition(symbol, target_currency="CHF"),
        DEFAULT_OPTIONAL_CONFIG,
        coordinators_for(mock_coordinator),
    )

    sensor.update_properties()

    assert sensor.available is True
    assert sensor.state == (200 * 0.01 * 1.5)


def test_conversion_requests_additional_data_from_coordinator(
    hass: HomeAssistant,
) -> None:
    """Numeric values get multiplied based on conversion currency."""

    symbol = "XYZ"
    mock_coordinator = build_mock_coordinator(hass, True, symbol, 12)

    # Force update _previous_close to None
    mock_coordinator.data[symbol][DATA_REGULAR_MARKET_PREVIOUS_CLOSE] = None

    sensor = YahooFinanceSensor(
        hass,
        mock_coordinator,
        SymbolDefinition(symbol, target_currency="EUR"),
        DEFAULT_OPTIONAL_CONFIG,
        coordinators_for(mock_coordinator),
    )

    with patch.object(mock_coordinator, "add_symbol") as mock_add_symbol:
        sensor.update_properties()

        # available remains False till the conversion symbol gets loaded
        assert sensor.available is False

        assert mock_add_symbol.call_count == 1


def test_conversion_not_attempted_if_target_currency_same(hass: HomeAssistant) -> None:
    """No conversion is attempted if target curency is the same as symbol currency."""

    symbol = "XYZ"
    mock_coordinator = build_mock_coordinator(hass, True, symbol, 12)

    # Force update _previous_close to None
    mock_coordinator.data[symbol][DATA_REGULAR_MARKET_PREVIOUS_CLOSE] = None

    sensor = YahooFinanceSensor(
        hass,
        mock_coordinator,
        SymbolDefinition(symbol, target_currency="USD"),
        DEFAULT_OPTIONAL_CONFIG,
        coordinators_for(mock_coordinator),
    )

    with patch.object(mock_coordinator, "add_symbol") as mock_add_symbol:
        sensor.update_properties()

        assert sensor.available is True

        # The mock data has currency USD and target is USD too.
        assert mock_add_symbol.call_count == 0


@pytest.mark.parametrize(
    ("epoch_date", "return_format", "expected_datetime"),
    [
        (None, "date", None),
        (1642118400, "date", "2022-01-14"),
        (1646870400, "date", "2022-03-10"),
        ("1646870400", "date", "2022-03-10"),
        ("164687040 0", "date", None),
        (1642118453, "datetime", "2022-01-14T00:00:53+00:00"),
        (1646878750, "datetime", "2022-03-10T02:19:10+00:00"),
        ("1646878750", "datetime", "2022-03-10T02:19:10+00:00"),
        ("164687040 0", "datetime", None),
        (0, "date", 0),
        (0, "datetime", 0),
    ],
)
def test_convert_timestamp_to_datetime(
    epoch_date, return_format, expected_datetime
) -> None:
    """Test converting Epoch times to datetime and return date or datetime based on return format."""
    assert (
        YahooFinanceSensor.convert_timestamp_to_datetime(epoch_date, return_format)
        == expected_datetime
    )
