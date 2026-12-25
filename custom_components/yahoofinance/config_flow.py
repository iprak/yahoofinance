"""Config flow for the Yahoo Finance integration."""

from datetime import timedelta
from typing import Any

import probatio

from homeassistant import config_entries
from homeassistant.components import persistent_notification
from homeassistant.config_entries import (
    ConfigSubentry,
    ConfigSubentryFlow,
    SubentryFlowResult,
)
from homeassistant.const import CONF_SCAN_INTERVAL
from homeassistant.data_entry_flow import FlowResult
from homeassistant.helpers import config_validation as cv, selector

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
    CONFIG_ENTRY_VERSION,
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
    SUBENTRY_TYPE_SYMBOL,
    YAML_IMPORT_UNIQUE_ID,
    YAML_MIGRATION_NOTIFICATION_ID,
    YAML_MIGRATION_NOTIFICATION_MESSAGE,
    YAML_MIGRATION_NOTIFICATION_TITLE,
)
from .symbols import symbol_subentries_data

CONF_SCAN_INTERVAL_MODE = "scan_interval_mode"
CONF_SYMBOL_SCAN_INTERVAL_MODE = "symbol_scan_interval_mode"


def _format_symbols(symbols: list[Any] | tuple[Any, ...] | str) -> str:
    """Format symbols for editing in a comma-separated text field."""
    if isinstance(symbols, str):
        return symbols

    formatted = []
    for symbol in symbols:
        if isinstance(symbol, str):
            formatted.append(symbol.upper())
        else:
            formatted.append(str(symbol["symbol"]).upper())
    return ", ".join(dict.fromkeys(formatted))


def _normalize_symbols(
    symbols: Any,
    existing_symbols: list[Any] | tuple[Any, ...] | None = None,
) -> list[Any]:
    """Normalize a symbol text field and preserve per-symbol settings."""
    if isinstance(symbols, str):
        parsed_symbols = [
            symbol.strip() for symbol in symbols.split(",") if symbol.strip()
        ]
    else:
        parsed_symbols = list(symbols)

    existing_by_symbol: dict[str, Any] = {}
    for existing in existing_symbols or []:
        if isinstance(existing, dict):
            existing_by_symbol[str(existing["symbol"]).upper()] = dict(existing)
        else:
            existing_by_symbol[str(existing).upper()] = str(existing).upper()

    normalized = []
    seen = set()
    for parsed in parsed_symbols:
        parsed_dict = dict(parsed) if isinstance(parsed, dict) else None
        symbol = (
            str(parsed_dict["symbol"]).upper()
            if parsed_dict is not None
            else str(parsed).upper()
        )
        if symbol in seen:
            continue
        seen.add(symbol)

        existing = existing_by_symbol.get(symbol)
        if isinstance(existing, dict):
            existing["symbol"] = symbol
            normalized.append(existing)
        elif existing is not None:
            normalized.append(symbol)
        elif parsed_dict is not None:
            parsed_dict["symbol"] = symbol
            normalized.append(parsed_dict)
        else:
            normalized.append(symbol)
    return normalized


def _symbols_schema(default: str = "") -> probatio.Schema:
    """Build the initial symbols form schema."""
    return probatio.Schema({probatio.Required(CONF_SYMBOLS, default=default): str})


def _duration_selector_value(interval: Any) -> dict[str, int]:
    """Convert an interval value into a duration-selector default.

    The selector only shows the hours, minutes and seconds fields (days are
    disabled), so the total must be split across those fields. A value such as
    {"seconds": 21600} would be displayed as 0 hours and 0 minutes.
    """
    if isinstance(interval, (int, float)):
        interval = timedelta(seconds=interval)
    elif not isinstance(interval, timedelta):
        interval = cv.time_period(interval)
    hours, remainder = divmod(int(interval.total_seconds()), 3600)
    minutes, seconds = divmod(remainder, 60)
    return {"hours": hours, "minutes": minutes, "seconds": seconds}


def _duration_selector_field(
    interval: Any,
) -> dict[probatio.Optional, selector.DurationSelector]:
    """Build an optional hours, minutes and seconds duration selector field.

    Seconds are enabled because the minimum scan interval is 30 seconds and
    intervals imported from YAML can be shorter than a minute.
    """
    return {
        probatio.Optional(
            CONF_SCAN_INTERVAL,
            default=_duration_selector_value(interval),
        ): selector.DurationSelector(
            selector.DurationSelectorConfig(
                enable_day=False,
                enable_second=True,
                allow_negative=False,
            )
        )
    }


def _scan_interval_seconds(interval: Any) -> int:
    """Parse an interval and enforce the minimum supported duration."""
    parsed_interval = cv.time_period(interval)
    if parsed_interval < MINIMUM_SCAN_INTERVAL:
        raise probatio.Invalid(
            f"Scan interval should be at least {MINIMUM_SCAN_INTERVAL.total_seconds()} seconds"
        )
    return int(parsed_interval.total_seconds())


def _global_options_schema(defaults: dict[str, Any]) -> probatio.Schema:
    """Build the integration-wide options schema."""
    interval = defaults.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL)
    manual_interval = interval == MANUAL_SCAN_INTERVAL
    if manual_interval:
        interval = DEFAULT_SCAN_INTERVAL

    return probatio.Schema(
        {
            probatio.Optional(
                CONF_SCAN_INTERVAL_MODE,
                default="manual" if manual_interval else "interval",
            ): probatio.In(
                {"interval": "Use scan interval", "manual": "Manual updates"}
            )
        }
        | _duration_selector_field(interval)
        | {
            probatio.Optional(
                CONF_DECIMAL_PLACES,
                default=defaults.get(CONF_DECIMAL_PLACES, DEFAULT_CONF_DECIMAL_PLACES),
            ): probatio.Coerce(int),
            probatio.Optional(
                CONF_INCLUDE_DIVIDEND_VALUES,
                default=defaults.get(
                    CONF_INCLUDE_DIVIDEND_VALUES,
                    DEFAULT_CONF_INCLUDE_DIVIDEND_VALUES,
                ),
            ): cv.boolean,
            probatio.Optional(
                CONF_INCLUDE_FIFTY_DAY_VALUES,
                default=defaults.get(
                    CONF_INCLUDE_FIFTY_DAY_VALUES,
                    DEFAULT_CONF_INCLUDE_FIFTY_DAY_VALUES,
                ),
            ): cv.boolean,
            probatio.Optional(
                CONF_INCLUDE_FIFTY_TWO_WEEK_VALUES,
                default=defaults.get(
                    CONF_INCLUDE_FIFTY_TWO_WEEK_VALUES,
                    DEFAULT_CONF_INCLUDE_FIFTY_TWO_WEEK_VALUES,
                ),
            ): cv.boolean,
            probatio.Optional(
                CONF_INCLUDE_OVERNIGHT_VALUES,
                default=defaults.get(
                    CONF_INCLUDE_OVERNIGHT_VALUES,
                    DEFAULT_CONF_INCLUDE_OVERNIGHT_VALUES,
                ),
            ): cv.boolean,
            probatio.Optional(
                CONF_INCLUDE_POST_VALUES,
                default=defaults.get(
                    CONF_INCLUDE_POST_VALUES,
                    DEFAULT_CONF_INCLUDE_POST_VALUES,
                ),
            ): cv.boolean,
            probatio.Optional(
                CONF_INCLUDE_PRE_VALUES,
                default=defaults.get(
                    CONF_INCLUDE_PRE_VALUES,
                    DEFAULT_CONF_INCLUDE_PRE_VALUES,
                ),
            ): cv.boolean,
            probatio.Optional(
                CONF_INCLUDE_TWO_HUNDRED_DAY_VALUES,
                default=defaults.get(
                    CONF_INCLUDE_TWO_HUNDRED_DAY_VALUES,
                    DEFAULT_CONF_INCLUDE_TWO_HUNDRED_DAY_VALUES,
                ),
            ): cv.boolean,
            probatio.Optional(
                CONF_SHOW_TRENDING_ICON,
                default=defaults.get(
                    CONF_SHOW_TRENDING_ICON,
                    DEFAULT_CONF_SHOW_TRENDING_ICON,
                ),
            ): cv.boolean,
            probatio.Optional(
                CONF_SHOW_CURRENCY_SYMBOL_AS_UNIT,
                default=defaults.get(
                    CONF_SHOW_CURRENCY_SYMBOL_AS_UNIT,
                    DEFAULT_CONF_SHOW_CURRENCY_SYMBOL_AS_UNIT,
                ),
            ): cv.boolean,
            probatio.Optional(
                CONF_SHOW_OFF_MARKET_VALUES,
                default=defaults.get(
                    CONF_SHOW_OFF_MARKET_VALUES,
                    DEFAULT_CONF_SHOW_OFF_MARKET_VALUES,
                ),
            ): cv.boolean,
        }
    )


def _symbol_subentry_schema(
    defaults: dict[str, Any] | None = None,
) -> probatio.Schema:
    """Build the add-symbol subentry schema."""
    defaults = defaults or {}
    interval = defaults.get(CONF_SCAN_INTERVAL)
    interval_mode = (
        "global"
        if interval is None
        else "manual"
        if interval == MANUAL_SCAN_INTERVAL
        else "custom"
    )
    interval_default = (
        DEFAULT_SCAN_INTERVAL
        if interval is None or interval == MANUAL_SCAN_INTERVAL
        else interval
    )
    return probatio.Schema(
        {
            probatio.Required("symbol", default=defaults.get("symbol", "")): str,
            # Optional with a suggested value (not a default) so that the field can be
            # cleared: a cleared field is omitted from the input, whereas a default
            # would silently bring the old value back.
            probatio.Optional(
                CONF_TARGET_CURRENCY,
                description=(
                    {"suggested_value": defaults[CONF_TARGET_CURRENCY]}
                    if defaults.get(CONF_TARGET_CURRENCY)
                    else None
                ),
            ): str,
            probatio.Required(
                CONF_NO_UNIT,
                default=defaults.get(CONF_NO_UNIT, False),
            ): cv.boolean,
            probatio.Required(
                CONF_SYMBOL_SCAN_INTERVAL_MODE,
                default=interval_mode,
            ): probatio.In(
                {
                    "global": "Use global interval",
                    "custom": "Custom interval",
                    "manual": "Manual updates",
                }
            ),
        }
        | _duration_selector_field(interval_default)
    )


class YahooFinanceConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Handle a config flow for Yahoo Finance."""

    VERSION = CONFIG_ENTRY_VERSION

    @classmethod
    def async_get_supported_subentry_types(
        cls, config_entry: config_entries.ConfigEntry
    ) -> dict[str, type[ConfigSubentryFlow]]:
        """Return subentry types supported by this handler."""
        return {SUBENTRY_TYPE_SYMBOL: YahooFinanceSymbolSubentryFlow}

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        """Handle the initial step."""
        if user_input is not None:
            symbols = _normalize_symbols(user_input[CONF_SYMBOLS])
            if not symbols:
                return self.async_show_form(
                    step_id="user",
                    data_schema=_symbols_schema(),
                    errors={CONF_SYMBOLS: "required"},
                )

            # Subentries are created together with the entry so that the first
            # setup already sees them.
            return self.async_create_entry(
                title="Yahoo Finance",
                data={},
                subentries=symbol_subentries_data(symbols),
            )

        return self.async_show_form(
            step_id="user",
            data_schema=_symbols_schema(),
        )

    async def async_step_import(self, import_config: dict[str, Any]) -> FlowResult:
        """Import legacy YAML configuration."""
        if any(
            entry.source == config_entries.SOURCE_IMPORT
            for entry in self._async_current_entries()
        ):
            return self.async_abort(reason="already_configured")

        await self.async_set_unique_id(YAML_IMPORT_UNIQUE_ID)
        self._abort_if_unique_id_configured()

        symbols = import_config.get(CONF_SYMBOLS, [])
        normalized_symbols = _normalize_symbols(symbols)

        if not normalized_symbols:
            return self.async_abort(reason="missing_symbols")

        for index, symbol in enumerate(normalized_symbols):
            if isinstance(symbol, dict):
                normalized_symbols[index]["symbol"] = symbol["symbol"].upper()
                interval = symbol.get(CONF_SCAN_INTERVAL)
                if isinstance(interval, timedelta):
                    normalized_symbols[index][CONF_SCAN_INTERVAL] = int(
                        interval.total_seconds()
                    )
            else:
                normalized_symbols[index] = symbol.upper()

        interval = import_config.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL)
        if isinstance(interval, timedelta):
            interval = int(interval.total_seconds())

        data = dict(import_config)
        data.pop(CONF_SYMBOLS, None)
        data[CONF_SCAN_INTERVAL] = interval
        persistent_notification.async_create(
            self.hass,
            YAML_MIGRATION_NOTIFICATION_MESSAGE,
            title=YAML_MIGRATION_NOTIFICATION_TITLE,
            notification_id=YAML_MIGRATION_NOTIFICATION_ID,
        )
        return self.async_create_entry(
            title="Yahoo Finance",
            data=data,
            subentries=symbol_subentries_data(normalized_symbols),
        )

    @staticmethod
    def async_get_options_flow(
        config_entry: config_entries.ConfigEntry,
    ) -> YahooFinanceOptionsFlow:
        """Get the options flow for this handler."""
        return YahooFinanceOptionsFlow()


class YahooFinanceSymbolSubentryFlow(ConfigSubentryFlow):
    """Handle a Yahoo Finance symbol subentry."""

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """Add a symbol subentry."""
        errors: dict[str, str] = {}
        if user_input is not None:
            symbol = user_input.pop("symbol").strip().upper()
            if not symbol:
                errors["symbol"] = "required"
            elif any(
                subentry.unique_id == symbol
                for subentry in self._get_entry().subentries.values()
            ):
                errors["symbol"] = "already_configured"
            else:
                try:
                    data = self._build_subentry_data(symbol, user_input)
                except probatio.Invalid:
                    errors["base"] = "invalid_scan_interval"
                else:
                    return self.async_create_entry(
                        title=symbol,
                        data=data,
                        unique_id=symbol,
                    )

        return self.async_show_form(
            step_id="user",
            data_schema=_symbol_subentry_schema(),
            errors=errors,
        )

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """Reconfigure a symbol subentry."""
        subentry = self._get_reconfigure_subentry()
        defaults = dict(subentry.data)
        defaults["symbol"] = subentry.title
        if user_input is not None:
            symbol = user_input.pop("symbol", subentry.title).strip().upper()
            if not symbol:
                return self.async_show_form(
                    step_id="reconfigure",
                    data_schema=_symbol_subentry_schema(defaults),
                    errors={"symbol": "required"},
                )
            if any(
                other.subentry_id != subentry.subentry_id
                and (other.unique_id == symbol or str(other.title).upper() == symbol)
                for other in self._get_entry().subentries.values()
                if other.subentry_type == SUBENTRY_TYPE_SYMBOL
            ):
                return self.async_show_form(
                    step_id="reconfigure",
                    data_schema=_symbol_subentry_schema(defaults),
                    errors={"symbol": "already_configured"},
                )
            try:
                data = self._build_subentry_data(symbol, user_input)
            except probatio.Invalid:
                return self.async_show_form(
                    step_id="reconfigure",
                    data_schema=_symbol_subentry_schema(defaults),
                    errors={"base": "invalid_scan_interval"},
                )
            return self.async_update_and_abort(
                self._get_entry(),
                subentry,
                title=symbol,
                unique_id=symbol,
                data=data,
            )

        return self.async_show_form(
            step_id="reconfigure",
            data_schema=_symbol_subentry_schema(defaults),
        )

    @staticmethod
    def _build_subentry_data(symbol: str, user_input: dict[str, Any]) -> dict[str, Any]:
        """Convert subentry form input to stored symbol configuration."""
        data: dict[str, Any] = {"symbol": symbol}
        currency = (user_input.get(CONF_TARGET_CURRENCY) or "").strip().upper()
        if currency:
            data[CONF_TARGET_CURRENCY] = currency
        data[CONF_NO_UNIT] = user_input[CONF_NO_UNIT]

        interval_mode = user_input[CONF_SYMBOL_SCAN_INTERVAL_MODE]
        if interval_mode == "manual":
            data[CONF_SCAN_INTERVAL] = MANUAL_SCAN_INTERVAL
        elif interval_mode == "custom":
            data[CONF_SCAN_INTERVAL] = _scan_interval_seconds(
                user_input[CONF_SCAN_INTERVAL]
            )
        return data


class YahooFinanceOptionsFlow(config_entries.OptionsFlow):
    """Handle Yahoo Finance options."""

    _working_data: dict[str, Any]

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        """Show the options menu."""
        self._working_data = dict(self.config_entry.data)
        self._working_data.update(self.config_entry.options)

        # Symbols are only ever read from the subentries.
        working_symbols: list[Any] = []
        for subentry in self.config_entry.subentries.values():
            if subentry.subentry_type != SUBENTRY_TYPE_SYMBOL:
                continue
            symbol = str(subentry.data.get("symbol") or subentry.title).upper()
            data = dict(subentry.data)
            data.pop("symbol", None)
            working_symbols.append({"symbol": symbol, **data} if data else symbol)
        self._working_data[CONF_SYMBOLS] = working_symbols
        return self._show_menu()

    def _show_menu(self) -> FlowResult:
        """Show available settings sections."""
        return self.async_show_menu(
            step_id="init",
            menu_options=["symbols", "global_settings", "finish"],
        )

    async def async_step_symbols(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        """Add or remove symbols."""
        existing_symbols = self._working_data.get(CONF_SYMBOLS, [])
        if user_input is not None:
            symbols = _normalize_symbols(
                user_input[CONF_SYMBOLS],
                existing_symbols,
            )
            if not symbols:
                return self.async_show_form(
                    step_id="symbols",
                    data_schema=_symbols_schema(_format_symbols(existing_symbols)),
                    errors={CONF_SYMBOLS: "required"},
                )
            self._working_data[CONF_SYMBOLS] = symbols
            return self._show_menu()

        return self.async_show_form(
            step_id="symbols",
            data_schema=_symbols_schema(_format_symbols(existing_symbols)),
        )

    async def async_step_global_settings(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        """Edit integration-wide settings."""
        if user_input is not None:
            updates = dict(user_input)
            interval_mode = updates.pop(CONF_SCAN_INTERVAL_MODE)
            try:
                updates[CONF_SCAN_INTERVAL] = (
                    MANUAL_SCAN_INTERVAL
                    if interval_mode == "manual"
                    else _scan_interval_seconds(updates[CONF_SCAN_INTERVAL])
                )
            except probatio.Invalid:
                return self.async_show_form(
                    step_id="global_settings",
                    data_schema=_global_options_schema(self._working_data),
                    errors={CONF_SCAN_INTERVAL: "invalid_scan_interval"},
                )
            self._working_data.update(updates)
            return self._show_menu()

        return self.async_show_form(
            step_id="global_settings",
            data_schema=_global_options_schema(self._working_data),
        )

    async def async_step_finish(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        """Save the settings."""
        symbols = self._working_data.get(CONF_SYMBOLS, [])
        desired_symbols: set[str] = set()
        existing_by_symbol = {
            str(subentry.data.get("symbol") or subentry.title).upper(): subentry
            for subentry in self.config_entry.subentries.values()
            if subentry.subentry_type == SUBENTRY_TYPE_SYMBOL
        }
        for symbol_config in symbols:
            if isinstance(symbol_config, dict):
                symbol = str(symbol_config["symbol"]).upper()
                data = dict(symbol_config)
            else:
                symbol = str(symbol_config).upper()
                data = {"symbol": symbol}
            desired_symbols.add(symbol)
            existing = existing_by_symbol.get(symbol)
            if existing is None:
                self.hass.config_entries.async_add_subentry(
                    self.config_entry,
                    ConfigSubentry(
                        data=data,
                        subentry_type=SUBENTRY_TYPE_SYMBOL,
                        title=symbol,
                        unique_id=symbol,
                    ),
                )
            else:
                updated_data = dict(existing.data)
                updated_data.update(data)
                updated_data["symbol"] = symbol
                self.hass.config_entries.async_update_subentry(
                    self.config_entry,
                    existing,
                    title=symbol,
                    unique_id=symbol,
                    data=updated_data,
                )

        for subentry in list(self.config_entry.subentries.values()):
            if (
                subentry.subentry_type == SUBENTRY_TYPE_SYMBOL
                and str(subentry.data.get("symbol") or subentry.title).upper()
                not in desired_symbols
            ):
                self.hass.config_entries.async_remove_subentry(
                    self.config_entry, subentry.subentry_id
                )
        # Symbols live in the subentries, keep them out of the options.
        options = {k: v for k, v in self._working_data.items() if k != CONF_SYMBOLS}
        return self.async_create_entry(title="", data=options)
