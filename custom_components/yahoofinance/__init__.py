"""The Yahoo finance component.

https://github.com/iprak/yahoofinance
"""

from datetime import timedelta
from typing import Any, Final

import aiohttp
import probatio

from homeassistant import config_entries
from homeassistant.components import persistent_notification
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_SCAN_INTERVAL, SERVICE_RELOAD, Platform
from homeassistant.core import CALLBACK_TYPE, HomeAssistant, ServiceCall, callback
from homeassistant.exceptions import ConfigEntryNotReady
from homeassistant.helpers.aiohttp_client import async_create_clientsession
import homeassistant.helpers.config_validation as cv
from homeassistant.helpers.event import async_call_later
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
    LOGGER,
    MANUAL_SCAN_INTERVAL,
    MAX_LINE_SIZE,
    MINIMUM_SCAN_INTERVAL,
    RELOAD_DEBOUNCE_DELAY,
    SERVICE_REFRESH,
    SUBENTRY_TYPE_SYMBOL,
    YAML_MIGRATION_NOTIFICATION_ID,
    YAML_MIGRATION_NOTIFICATION_MESSAGE,
    YAML_MIGRATION_NOTIFICATION_TITLE,
)
from .coordinator import CrumbCoordinator, YahooSymbolUpdateCoordinator
from .dataclasses import SymbolDefinition, scan_interval_key

type YahooFinanceConfigEntry = ConfigEntry[
    dict[int | str, YahooSymbolUpdateCoordinator]
]
"""Config entry whose runtime data holds the coordinators keyed by scan interval."""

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
        """Refresh symbol data for every loaded config entry."""
        LOGGER.info("Processing refresh_symbols")

        # Only loaded entries have runtime data.
        for entry in hass.config_entries.async_loaded_entries(DOMAIN):
            for coordinator in entry.runtime_data.values():
                await coordinator.async_refresh()

    async def _async_reload_service_handler(_call: ServiceCall) -> None:
        """Reload all Yahoo Finance config entries."""

        for entry in hass.config_entries.async_entries(DOMAIN):
            await hass.config_entries.async_reload(entry.entry_id)

    hass.services.async_register(DOMAIN, SERVICE_REFRESH, handle_refresh_symbols)
    hass.services.async_register(DOMAIN, SERVICE_RELOAD, _async_reload_service_handler)

    if DOMAIN in config:
        # The integration supports a single config entry, so the YAML is only
        # imported when nothing is configured yet. Once an entry exists, the YAML
        # section is ignored and the entry is managed from the UI.
        entries = hass.config_entries.async_entries(DOMAIN)
        if not entries:
            hass.async_create_task(
                hass.config_entries.flow.async_init(
                    DOMAIN,
                    context={"source": config_entries.SOURCE_IMPORT},
                    data=config[DOMAIN],
                ),
                name=f"{DOMAIN} YAML import",
            )
        elif any(entry.source == config_entries.SOURCE_IMPORT for entry in entries):
            persistent_notification.async_create(
                hass,
                YAML_MIGRATION_NOTIFICATION_MESSAGE,
                title=YAML_MIGRATION_NOTIFICATION_TITLE,
                notification_id=YAML_MIGRATION_NOTIFICATION_ID,
            )
        else:
            LOGGER.warning(
                "The `%s:` section in the YAML configuration is ignored because the "
                "integration is already configured from the UI. Remove the section "
                "from the YAML configuration",
                DOMAIN,
            )
    return True


_SETTING_DEFAULTS: Final[dict[str, Any]] = {
    CONF_SCAN_INTERVAL: DEFAULT_SCAN_INTERVAL,
    CONF_DECIMAL_PLACES: DEFAULT_CONF_DECIMAL_PLACES,
    CONF_INCLUDE_DIVIDEND_VALUES: DEFAULT_CONF_INCLUDE_DIVIDEND_VALUES,
    CONF_INCLUDE_FIFTY_DAY_VALUES: DEFAULT_CONF_INCLUDE_FIFTY_DAY_VALUES,
    CONF_INCLUDE_FIFTY_TWO_WEEK_VALUES: DEFAULT_CONF_INCLUDE_FIFTY_TWO_WEEK_VALUES,
    CONF_INCLUDE_OVERNIGHT_VALUES: DEFAULT_CONF_INCLUDE_OVERNIGHT_VALUES,
    CONF_INCLUDE_POST_VALUES: DEFAULT_CONF_INCLUDE_POST_VALUES,
    CONF_INCLUDE_PRE_VALUES: DEFAULT_CONF_INCLUDE_PRE_VALUES,
    CONF_INCLUDE_TWO_HUNDRED_DAY_VALUES: DEFAULT_CONF_INCLUDE_TWO_HUNDRED_DAY_VALUES,
    CONF_SHOW_TRENDING_ICON: DEFAULT_CONF_SHOW_TRENDING_ICON,
    CONF_SHOW_CURRENCY_SYMBOL_AS_UNIT: DEFAULT_CONF_SHOW_CURRENCY_SYMBOL_AS_UNIT,
    CONF_SHOW_OFF_MARKET_VALUES: DEFAULT_CONF_SHOW_OFF_MARKET_VALUES,
}
"""Integration-wide settings and their defaults."""


def entry_settings(entry: ConfigEntry) -> dict[str, Any]:
    """Return the integration-wide settings of an entry with defaults applied.

    Options override data. A stored scan interval in seconds becomes a timedelta;
    `manual` is kept as is. Symbols are not part of the settings, they come from
    the symbol subentries.
    """
    settings: dict[str, Any] = {**entry.data, **entry.options}

    interval = settings.get(CONF_SCAN_INTERVAL)
    if isinstance(interval, (int, float)):
        settings[CONF_SCAN_INTERVAL] = timedelta(seconds=interval)

    for key, default in _SETTING_DEFAULTS.items():
        settings.setdefault(key, default)
    return settings


def _entry_domain_config(entry: ConfigEntry) -> dict[str, Any]:
    """Create runtime configuration from a config entry."""
    domain_config = entry_settings(entry)

    # Symbol subentries are the only source of symbols. Any `symbols` value in
    # data/options is ignored (the import flow strips it), otherwise symbols the
    # user deleted could reappear.
    domain_config[CONF_SYMBOLS] = [
        dict(subentry.data)
        for subentry in entry.subentries.values()
        if subentry.subentry_type == SUBENTRY_TYPE_SYMBOL
    ]
    return domain_config


async def async_setup_entry(
    hass: HomeAssistant, entry: YahooFinanceConfigEntry
) -> bool:
    """Set up Yahoo Finance from a config entry.

    Raises ConfigEntryNotReady if Yahoo cannot be reached, so that Home Assistant
    retries the setup with its own back-off and ties the retry to the entry.
    """
    # Config entries own their runtime coordinators, so separate entries do not
    # overwrite or unload each other's state.
    entry.runtime_data = await _async_setup_coordinators(
        hass, entry, _entry_domain_config(entry)
    )
    await hass.config_entries.async_forward_entry_setups(entry, [Platform.SENSOR])

    _async_register_debounced_reload(hass, entry)
    return True


def _async_register_debounced_reload(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Reload the entry once after a burst of configuration changes.

    Editing options adds, updates and removes symbol subentries one by one and
    every change notifies the update listeners. Reloading for each of them would
    repeatedly rebuild the coordinators and refetch the crumb and quotes, so the
    reload is postponed until no further change arrived for a moment.
    """
    cancel_pending: CALLBACK_TYPE | None = None

    @callback
    def _reload(_now) -> None:
        nonlocal cancel_pending
        cancel_pending = None
        hass.config_entries.async_schedule_reload(entry.entry_id)

    async def _async_changed(_hass: HomeAssistant, _entry: ConfigEntry) -> None:
        nonlocal cancel_pending
        if cancel_pending is not None:
            cancel_pending()
        cancel_pending = async_call_later(hass, RELOAD_DEBOUNCE_DELAY, _reload)

    @callback
    def _cancel() -> None:
        nonlocal cancel_pending
        if cancel_pending is not None:
            cancel_pending()
            cancel_pending = None

    # A pending reload must not outlive the entry setup that scheduled it.
    entry.async_on_unload(_cancel)
    entry.async_on_unload(entry.add_update_listener(_async_changed))


async def async_unload_entry(
    hass: HomeAssistant, entry: YahooFinanceConfigEntry
) -> bool:
    """Unload a Yahoo Finance config entry."""
    unload_ok = await hass.config_entries.async_unload_platforms(
        entry, [Platform.SENSOR]
    )
    if unload_ok:
        for coordinator in entry.runtime_data.values():
            await coordinator.async_shutdown()
    return unload_ok


async def _async_setup_coordinators(
    hass: HomeAssistant, entry: ConfigEntry, domain_config: dict
) -> dict[int | str, YahooSymbolUpdateCoordinator]:
    """Create and prime coordinators for the configured symbols.

    Raises ConfigEntryNotReady if a crumb cannot be obtained from Yahoo.
    """
    defined_symbols = domain_config.get(CONF_SYMBOLS, [])

    symbol_definitions: list[SymbolDefinition]
    symbol_definitions = normalize_input_symbols(defined_symbols)
    domain_config[CONF_SYMBOLS] = symbol_definitions

    global_scan_interval = domain_config.get(CONF_SCAN_INTERVAL)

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

    # Testing showed that the response header for initial request can up to 40KB
    # Reuse the session of the static crumb coordinator so that reloads and retries
    # do not leave a new unclosed session behind each time.
    websession = CrumbCoordinator.get_static_websession(hass)
    if websession is None:
        websession = async_create_clientsession(
            hass, max_field_size=MAX_LINE_SIZE, max_line_size=MAX_LINE_SIZE
        )

    # Using a static instance to keep the last successful cookies.
    crumb_coordinator = CrumbCoordinator.get_static_instance(hass, websession)

    try:
        crumb = await crumb_coordinator.try_get_crumb_cookies()  # Get crumb first
    except (TimeoutError, aiohttp.ClientError) as ex:
        raise ConfigEntryNotReady(f"Unable to get crumb: {ex}") from ex

    if crumb is None:
        delay = crumb_coordinator.retry_duration
        LOGGER.warning("Unable to get crumb, re-trying in %d seconds", delay)
        raise ConfigEntryNotReady("Unable to get crumb", retry_after=delay)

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
            config_entry=entry,
        )
        coordinators[scan_interval_key(normalized_scan_interval)] = coordinator

        LOGGER.info(
            "Requesting initial data from coordinator with update interval of %s",
            normalized_scan_interval,
        )
        await coordinator.async_refresh()

    for coordinator in coordinators.values():
        if not coordinator.last_update_success:
            LOGGER.debug(
                "Coordinator did not report any data, requesting async_refresh"
            )
            # Tied to the entry so that it is cancelled when the entry unloads.
            entry.async_create_background_task(
                hass,
                coordinator.async_request_refresh(),
                f"{DOMAIN} retry refresh",
            )

    return coordinators


def convert_to_float(value) -> float | None:
    """Convert specified value to float."""
    try:
        return float(value)
    except:  # noqa: E722 pylint: disable=bare-except
        return None
