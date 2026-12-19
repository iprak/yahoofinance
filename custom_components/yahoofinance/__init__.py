"""The Yahoo finance component.

https://github.com/iprak/yahoofinance
"""

from collections.abc import Awaitable, Callable
import contextlib
from datetime import timedelta
import inspect

import probatio

from homeassistant import config_entries
from homeassistant.components import persistent_notification
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_SCAN_INTERVAL, SERVICE_RELOAD, Platform
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import discovery, entity_registry as er
from homeassistant.helpers.aiohttp_client import async_create_clientsession
import homeassistant.helpers.config_validation as cv
from homeassistant.helpers.event import async_call_later
from homeassistant.helpers.reload import async_integration_yaml_config
from homeassistant.helpers.typing import ConfigType

from .const import (
    CONF_DECIMAL_PLACES,
    CONF_INCLUDE_DIVIDEND_VALUES,
    CONF_INCLUDE_FIFTY_DAY_VALUES,
    CONF_INCLUDE_FIFTY_TWO_WEEK_VALUES,
    CONF_INCLUDE_OVERNIGHT_VALUES,
    CONF_INCLUDE_POST_VALUES,
    CONF_INCLUDE_PRE_VALUES,
    CONF_INCLUDE_TWO_HUNDRED_DAY_VALUES,
    CONF_NO_UNIT,
    CONF_SHOW_CURRENCY_SYMBOL_AS_UNIT,
    CONF_SHOW_OFF_MARKET_VALUES,
    CONF_SHOW_TRENDING_ICON,
    CONF_SYMBOLS,
    CONF_TARGET_CURRENCY,
    DEFAULT_CONF_DECIMAL_PLACES,
    DEFAULT_CONF_INCLUDE_DIVIDEND_VALUES,
    DEFAULT_CONF_INCLUDE_FIFTY_DAY_VALUES,
    DEFAULT_CONF_INCLUDE_FIFTY_TWO_WEEK_VALUES,
    DEFAULT_CONF_INCLUDE_OVERNIGHT_VALUES,
    DEFAULT_CONF_INCLUDE_POST_VALUES,
    DEFAULT_CONF_INCLUDE_PRE_VALUES,
    DEFAULT_CONF_INCLUDE_TWO_HUNDRED_DAY_VALUES,
    DEFAULT_CONF_NO_UNIT,
    DEFAULT_CONF_SHOW_CURRENCY_SYMBOL_AS_UNIT,
    DEFAULT_CONF_SHOW_OFF_MARKET_VALUES,
    DEFAULT_CONF_SHOW_TRENDING_ICON,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
    HASS_DATA_CONFIG,
    HASS_DATA_COORDINATORS,
    LOGGER,
    MANUAL_SCAN_INTERVAL,
    MAX_LINE_SIZE,
    MINIMUM_SCAN_INTERVAL,
    SERVICE_REFRESH,
    SUBENTRY_TYPE_SYMBOL,
    YAML_MIGRATION_NOTIFICATION_ID,
    YAML_MIGRATION_NOTIFICATION_MESSAGE,
    YAML_MIGRATION_NOTIFICATION_TITLE,
)
from .coordinator import CrumbCoordinator, YahooSymbolUpdateCoordinator
from .dataclasses import SymbolDefinition, scan_interval_key

BASIC_SYMBOL_SCHEMA = probatio.All(cv.string, probatio.Upper)


def minimum_scan_interval(value: timedelta) -> timedelta:
    """Validate scan_interval is the minimum value."""
    if value < MINIMUM_SCAN_INTERVAL:
        raise probatio.Invalid(
            f"Scan interval should be at least {MINIMUM_SCAN_INTERVAL.total_seconds()} seconds"
        )
    return value


MANUAL_SCAN_INTERVAL_SCHEMA = probatio.All(probatio.Lower, MANUAL_SCAN_INTERVAL)
CUSTOM_SCAN_INTERVAL_SCHEMA = probatio.All(cv.time_period, minimum_scan_interval)
SCAN_INTERVAL_SCHEMA = probatio.Any(
    MANUAL_SCAN_INTERVAL_SCHEMA, CUSTOM_SCAN_INTERVAL_SCHEMA
)

COMPLEX_SYMBOL_SCHEMA = probatio.All(
    dict,
    probatio.Schema(
        {
            probatio.Required("symbol"): BASIC_SYMBOL_SCHEMA,
            probatio.Optional(CONF_TARGET_CURRENCY): BASIC_SYMBOL_SCHEMA,
            probatio.Optional(CONF_SCAN_INTERVAL): SCAN_INTERVAL_SCHEMA,
            probatio.Optional(CONF_NO_UNIT, default=DEFAULT_CONF_NO_UNIT): cv.boolean,
        }
    ),
)

CONFIG_SCHEMA = probatio.Schema(
    {
        DOMAIN: probatio.Schema(
            {
                probatio.Required(CONF_SYMBOLS): probatio.All(
                    probatio.EnsureList(),
                    [probatio.Any(BASIC_SYMBOL_SCHEMA, COMPLEX_SYMBOL_SCHEMA)],
                ),
                probatio.Optional(
                    CONF_SCAN_INTERVAL, default=DEFAULT_SCAN_INTERVAL
                ): SCAN_INTERVAL_SCHEMA,
                probatio.Optional(CONF_TARGET_CURRENCY): probatio.All(
                    cv.string, probatio.Upper
                ),
                probatio.Optional(
                    CONF_SHOW_TRENDING_ICON, default=DEFAULT_CONF_SHOW_TRENDING_ICON
                ): cv.boolean,
                probatio.Optional(
                    CONF_SHOW_CURRENCY_SYMBOL_AS_UNIT,
                    default=DEFAULT_CONF_SHOW_CURRENCY_SYMBOL_AS_UNIT,
                ): cv.boolean,
                probatio.Optional(
                    CONF_DECIMAL_PLACES, default=DEFAULT_CONF_DECIMAL_PLACES
                ): probatio.Coerce(int),
                probatio.Optional(
                    CONF_INCLUDE_FIFTY_DAY_VALUES,
                    default=DEFAULT_CONF_INCLUDE_FIFTY_DAY_VALUES,
                ): cv.boolean,
                probatio.Optional(
                    CONF_INCLUDE_OVERNIGHT_VALUES,
                    default=DEFAULT_CONF_INCLUDE_OVERNIGHT_VALUES,
                ): cv.boolean,
                probatio.Optional(
                    CONF_INCLUDE_POST_VALUES, default=DEFAULT_CONF_INCLUDE_POST_VALUES
                ): cv.boolean,
                probatio.Optional(
                    CONF_INCLUDE_PRE_VALUES, default=DEFAULT_CONF_INCLUDE_PRE_VALUES
                ): cv.boolean,
                probatio.Optional(
                    CONF_INCLUDE_TWO_HUNDRED_DAY_VALUES,
                    default=DEFAULT_CONF_INCLUDE_TWO_HUNDRED_DAY_VALUES,
                ): cv.boolean,
                probatio.Optional(
                    CONF_INCLUDE_FIFTY_TWO_WEEK_VALUES,
                    default=DEFAULT_CONF_INCLUDE_FIFTY_TWO_WEEK_VALUES,
                ): cv.boolean,
                probatio.Optional(
                    CONF_INCLUDE_DIVIDEND_VALUES,
                    default=DEFAULT_CONF_INCLUDE_DIVIDEND_VALUES,
                ): cv.boolean,
                probatio.Optional(
                    CONF_SHOW_OFF_MARKET_VALUES,
                    default=DEFAULT_CONF_SHOW_OFF_MARKET_VALUES,
                ): cv.boolean,
            }
        )
    },
    # The complete HA configuration is passed down to`async_setup`, allow the extra keys.
    extra=probatio.ALLOW_EXTRA,
)


def normalize_input_symbols(defined_symbols: list) -> list[SymbolDefinition]:
    """Normalize input and remove duplicates."""
    symbols = set()
    symbol_definitions: list[SymbolDefinition] = []

    for value in defined_symbols:
        if isinstance(value, str):
            if value not in symbols:
                symbols.add(value)
                symbol_definitions.append(SymbolDefinition(value))
        else:
            symbol = value["symbol"]
            if symbol not in symbols:
                symbols.add(symbol)
                symbol_definitions.append(
                    SymbolDefinition(
                        symbol,
                        target_currency=value.get(CONF_TARGET_CURRENCY),
                        scan_interval=value.get(CONF_SCAN_INTERVAL),
                        no_unit=value.get(CONF_NO_UNIT),
                    )
                )

    return symbol_definitions


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Set up the component."""

    async def handle_refresh_symbols(_call: ServiceCall) -> None:
        """Refresh symbol data."""
        LOGGER.info("Processing refresh_symbols")

        coordinators: dict[int | str, YahooSymbolUpdateCoordinator] = {}
        domain_data = hass.data.get(DOMAIN, {})
        coordinators.update(domain_data.get(HASS_DATA_COORDINATORS, {}))
        for entry in hass.config_entries.async_entries(DOMAIN):
            coordinators.update(getattr(entry, "runtime_data", {}))
        for coordinator in coordinators.values():
            await coordinator.async_refresh()

    async def _async_reload_service_handler(service: ServiceCall) -> None:
        """Handle reload service call."""
        reload_config = None
        with contextlib.suppress(HomeAssistantError):
            reload_config = await async_integration_yaml_config(hass, DOMAIN)
        if reload_config is None:
            return

        _remove_all_existing_symbols(hass)
        await _async_process_yaml(hass, reload_config)

    hass.services.async_register(DOMAIN, SERVICE_REFRESH, handle_refresh_symbols)
    hass.services.async_register(DOMAIN, SERVICE_RELOAD, _async_reload_service_handler)

    if DOMAIN in config:
        imported_entries = [
            entry
            for entry in hass.config_entries.async_entries(DOMAIN)
            if entry.source == config_entries.SOURCE_IMPORT
        ]
        if imported_entries:
            persistent_notification.async_create(
                hass,
                YAML_MIGRATION_NOTIFICATION_MESSAGE,
                title=YAML_MIGRATION_NOTIFICATION_TITLE,
                notification_id=YAML_MIGRATION_NOTIFICATION_ID,
            )
        else:
            hass.async_create_task(
                hass.config_entries.flow.async_init(
                    DOMAIN,
                    context={"source": config_entries.SOURCE_IMPORT},
                    data=config[DOMAIN],
                )
            )
    return True


def _entry_domain_config(entry: ConfigEntry) -> dict:
    """Create runtime configuration from a config entry."""
    domain_config = dict(entry.data)
    domain_config.update(entry.options)

    symbol_subentries = [
        subentry
        for subentry in entry.subentries.values()
        if subentry.subentry_type == SUBENTRY_TYPE_SYMBOL
    ]
    if symbol_subentries:
        domain_config[CONF_SYMBOLS] = [
            dict(subentry.data)
            for subentry in symbol_subentries
        ]

    for key, value in ((CONF_SCAN_INTERVAL, domain_config.get(CONF_SCAN_INTERVAL)),):
        if isinstance(value, (int, float)):
            domain_config[key] = timedelta(seconds=value)

    domain_config.setdefault(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL)
    domain_config.setdefault(CONF_SYMBOLS, [])
    domain_config.setdefault(CONF_DECIMAL_PLACES, DEFAULT_CONF_DECIMAL_PLACES)
    domain_config.setdefault(
        CONF_INCLUDE_DIVIDEND_VALUES, DEFAULT_CONF_INCLUDE_DIVIDEND_VALUES
    )
    domain_config.setdefault(
        CONF_INCLUDE_FIFTY_DAY_VALUES, DEFAULT_CONF_INCLUDE_FIFTY_DAY_VALUES
    )
    domain_config.setdefault(
        CONF_INCLUDE_FIFTY_TWO_WEEK_VALUES,
        DEFAULT_CONF_INCLUDE_FIFTY_TWO_WEEK_VALUES,
    )
    domain_config.setdefault(
        CONF_INCLUDE_OVERNIGHT_VALUES, DEFAULT_CONF_INCLUDE_OVERNIGHT_VALUES
    )
    domain_config.setdefault(CONF_INCLUDE_POST_VALUES, DEFAULT_CONF_INCLUDE_POST_VALUES)
    domain_config.setdefault(CONF_INCLUDE_PRE_VALUES, DEFAULT_CONF_INCLUDE_PRE_VALUES)
    domain_config.setdefault(
        CONF_INCLUDE_TWO_HUNDRED_DAY_VALUES,
        DEFAULT_CONF_INCLUDE_TWO_HUNDRED_DAY_VALUES,
    )
    domain_config.setdefault(CONF_SHOW_TRENDING_ICON, DEFAULT_CONF_SHOW_TRENDING_ICON)
    domain_config.setdefault(
        CONF_SHOW_CURRENCY_SYMBOL_AS_UNIT,
        DEFAULT_CONF_SHOW_CURRENCY_SYMBOL_AS_UNIT,
    )
    domain_config.setdefault(
        CONF_SHOW_OFF_MARKET_VALUES, DEFAULT_CONF_SHOW_OFF_MARKET_VALUES
    )
    return domain_config


async def async_migrate_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Migrate legacy symbol lists to symbol subentries."""
    if entry.version >= 2:
        return True

    data = dict(entry.data)
    data.update(entry.options)
    legacy_symbols = data.get(CONF_SYMBOLS, [])
    existing_symbols = {
        str(subentry.unique_id).upper()
        for subentry in entry.subentries.values()
        if subentry.subentry_type == SUBENTRY_TYPE_SYMBOL
    }

    for symbol_config in legacy_symbols:
        if isinstance(symbol_config, dict):
            symbol_name = str(symbol_config["symbol"]).upper()
            subentry_data: dict = dict(symbol_config)
        else:
            symbol_name = str(symbol_config).upper()
            subentry_data = {}
        if symbol_name in existing_symbols:
            continue
        subentry_data["symbol"] = symbol_name
        hass.config_entries.async_add_subentry(
            entry,
            config_entries.ConfigSubentry(
                data=subentry_data,
                subentry_type=SUBENTRY_TYPE_SYMBOL,
                title=symbol_name,
                unique_id=symbol_name,
            ),
        )

    hass.config_entries.async_update_entry(entry, version=2)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up Yahoo Finance from a config entry."""

    async def _forward_sensor_platform(
        coordinators: dict[int | str, YahooSymbolUpdateCoordinator],
    ) -> None:
        # Config entries own their runtime coordinators, so separate entries do not
        # overwrite or unload each other's state.
        entry.runtime_data = coordinators
        await hass.config_entries.async_forward_entry_setups(entry, [Platform.SENSOR])

    await _async_process_yaml(
        hass,
        {DOMAIN: _entry_domain_config(entry)},
        load_platform=False,
        on_ready=_forward_sensor_platform,
    )

    entry.async_on_unload(entry.add_update_listener(_async_update_listener))
    return True


async def _async_update_listener(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Reload Yahoo Finance when an entry is updated."""
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a Yahoo Finance config entry."""
    unload_ok = await hass.config_entries.async_unload_platforms(
        entry, [Platform.SENSOR]
    )
    if unload_ok:
        coordinators = getattr(entry, "runtime_data", {})
        for coordinator in coordinators.values():
            shutdown_result = coordinator.async_shutdown()
            if inspect.isawaitable(shutdown_result):
                await shutdown_result
    return unload_ok


async def _async_process_yaml(
    hass: HomeAssistant,
    config: ConfigType,
    *,
    load_platform: bool = True,
    on_ready: Callable[
        [dict[int | str, YahooSymbolUpdateCoordinator]], Awaitable[None]
    ]
    | None = None,
) -> None:
    """Process YAML configuration."""
    domain_config = config.get(DOMAIN, {})
    defined_symbols = domain_config.get(CONF_SYMBOLS, [])

    symbol_definitions: list[SymbolDefinition]
    symbol_definitions = normalize_input_symbols(defined_symbols)
    domain_config[CONF_SYMBOLS] = symbol_definitions

    global_scan_interval = domain_config.get(CONF_SCAN_INTERVAL)

    # Populate parsed value into domain_config
    domain_config[CONF_SCAN_INTERVAL] = global_scan_interval

    # Group symbols by scan_interval
    symbols_by_scan_interval: dict[timedelta | str, list[str]] = {}
    for symbol in symbol_definitions:
        # Use integration level scan_interval if none defined
        if symbol.scan_interval is None:
            symbol.scan_interval = global_scan_interval
        elif isinstance(symbol.scan_interval, (int, float)):
            symbol.scan_interval = timedelta(seconds=symbol.scan_interval)

        if symbol.scan_interval in symbols_by_scan_interval:
            symbols_by_scan_interval[symbol.scan_interval].append(symbol.symbol)
        else:
            symbols_by_scan_interval[symbol.scan_interval] = [symbol.symbol]

    LOGGER.info("Total %d unique scan intervals", len(symbols_by_scan_interval))

    # YAML platform setup needs shared domain state. Config-entry platforms receive
    # coordinators through ConfigEntry.runtime_data instead.
    if load_platform:
        # Legacy YAML discovery loads the sensor platform separately, so it reads
        # the config and coordinators from hass.data[DOMAIN].
        hass.data[DOMAIN] = {
            HASS_DATA_CONFIG: domain_config,
        }

    async def _setup_coordinators(now=None) -> None:
        # Testing showed that the response header for initial request can up to 40KB
        websession = async_create_clientsession(
            hass, max_field_size=MAX_LINE_SIZE, max_line_size=MAX_LINE_SIZE
        )

        # Using a static instance to keep the last successful cookies.
        crumb_coordinator = CrumbCoordinator.get_static_instance(hass, websession)

        crumb = await crumb_coordinator.try_get_crumb_cookies()  # Get crumb first
        if crumb is None:
            delay = crumb_coordinator.retry_duration
            LOGGER.warning("Unable to get crumb, re-trying in %d seconds", delay)
            async_call_later(hass, delay, _setup_coordinators)
            return

        include_overnight_values = domain_config.get(
            CONF_INCLUDE_OVERNIGHT_VALUES, DEFAULT_CONF_INCLUDE_OVERNIGHT_VALUES
        )

        coordinators: dict[int | str, YahooSymbolUpdateCoordinator] = {}
        for key_scan_interval, symbols in symbols_by_scan_interval.items():
            LOGGER.info(
                "Creating coordinator with scan_interval %s for symbols %s",
                key_scan_interval,
                symbols,
            )
            normalized_scan_interval = (
                timedelta(seconds=key_scan_interval)
                if isinstance(key_scan_interval, (int, float))
                else key_scan_interval
            )
            coordinator = YahooSymbolUpdateCoordinator(
                symbols,
                hass,
                normalized_scan_interval,
                crumb_coordinator,
                websession,
                include_overnight_values=include_overnight_values,
            )
            coordinators[scan_interval_key(normalized_scan_interval)] = coordinator

            LOGGER.info(
                "Requesting initial data from coordinator with update interval of %s",
                normalized_scan_interval,
            )
            await coordinator.async_refresh()

        # Pass coordinators to the appropriate platform setup path.
        if load_platform:
            # This state belongs only to the legacy YAML platform; config-entry
            # coordinators are stored on ConfigEntry.runtime_data.
            hass.data[DOMAIN][HASS_DATA_COORDINATORS] = coordinators

        for coordinator in coordinators.values():
            if not coordinator.last_update_success:
                LOGGER.debug(
                    "Coordinator did not report any data, requesting async_refresh"
                )
                hass.async_create_task(coordinator.async_request_refresh())

        if on_ready is not None:
            await on_ready(coordinators)

        if load_platform:
            hass.async_create_task(
                discovery.async_load_platform(hass, Platform.SENSOR, DOMAIN, {}, config)
            )

    await _setup_coordinators()


def convert_to_float(value) -> float | None:
    """Convert specified value to float."""
    try:
        return float(value)
    except:  # noqa: E722 pylint: disable=bare-except
        return None


def _remove_all_existing_symbols(hass: HomeAssistant) -> None:
    """Remove all exisiting symbols."""
    coordinators: dict[timedelta, YahooSymbolUpdateCoordinator] = hass.data[DOMAIN][
        HASS_DATA_COORDINATORS
    ]

    if not coordinators:
        return

    all_existing_symbols = []
    for coordinator in coordinators.values():
        all_existing_symbols.extend(coordinator.get_symbols())

    if not all_existing_symbols:
        return

    entity_registry = er.async_get(hass)

    for symbol in all_existing_symbols:
        existing_sensor_id = entity_registry.async_get_entity_id(
            "sensor", DOMAIN, symbol
        )
        if existing_sensor_id:
            LOGGER.debug("Removing entity %s", existing_sensor_id)
            entity_registry.async_remove(existing_sensor_id)
