![GitHub Release](https://img.shields.io/github/v/release/iprak/yahoofinance)
[![License](https://img.shields.io/packagist/l/phplicengine/bitly)](https://packagist.org/packages/phplicengine/bitly)
<a href="https://buymeacoffee.com/leolite1q" target="_blank"><img src="https://www.buymeacoffee.com/assets/img/custom_images/orange_img.png" height="20px"></a>

## Summary

A custom component to display stock information from [Yahoo finance](https://finance.yahoo.com/).

Each symbol gets a sensor and a device of its own. Prices can be shown in a currency other than the one Yahoo reports (target currency). Data is downloaded at regular intervals (scan interval), and a retry is attempted after 20 seconds if a download fails.

Note: ```This integration will mostly only work in US mainland. Data privacy requirements like GDPR can cause requests to fail. This is as of release 1.2.12.```

## Installation

This can be installed through [HACS](https://hacs.xyz/) or by copying all the files from `custom_components/yahoofinance/` to `<config directory>/custom_components/yahoofinance/`. Restart Home Assistant afterwards.

## Configuration

The integration is set up from the UI. Only one Yahoo Finance entry is supported; all symbols are managed inside it.

### Setting up the integration

1. Go to **Settings > Devices & services > Add integration** and pick **Yahoo Finance**.
2. Enter one or more symbols separated by commas, for example `ISTNX, ^SSMI, GBPUSD=X`, and select **Submit**.

   - Symbols are upper-cased and duplicates are dropped.
   - Symbols cannot contain spaces, commas or any of `& ? # / % + ;`.

Each symbol is added as a **Symbol** entry under the integration with default settings. Use **Configure** on a symbol (see [Symbol settings](#symbol-settings)) to change them.

### Adding a symbol

On the integration page (**Settings > Devices & services > Yahoo Finance**), select **Add symbol**.

| Field | Description |
| --- | --- |
| Symbol | The Yahoo Finance symbol (required). A symbol can only be added once. |
| Target currency | Optional 3-letter currency code, such as `EUR`, to convert prices into. See [Target currency](#target-currency). |
| Hide the unit of measurement | Removes the unit from the sensor. See [Hiding the unit](#hiding-the-unit). |
| Update schedule | **Use global interval** (default), **Custom interval** or **Manual updates**. |
| Scan interval | Used only with **Custom interval**. At least 30 seconds. |

### Symbol settings

To change a symbol, select **Configure** (the gear icon) next to it on the integration page. The same fields are shown as when adding, except the symbol itself, which cannot be changed. To track a different symbol, delete this one and add the new one.

To remove a symbol, use its **⋮ > Delete** menu. Its sensor and device are removed with it.

### Integration options

Settings that apply to all symbols are under **Configure** on the integration itself.

| Option | Default | Description |
| --- | --- | --- |
| Update schedule | Use scan interval | **Use scan interval** downloads data at the scan interval; **Manual updates** turns automatic updates off (use the [`refresh_symbols`](#actions) action instead). |
| Scan interval | 6 hours | How often data is downloaded. At least 30 seconds. |
| Decimal places | 2 | Numeric values are rounded to this many places. 0 shows whole numbers and -1 turns rounding off. |
| Include dividend values | Off | Adds the [dividend attributes](#include-dividend-values). |
| Include 50-day values | Off | Adds the [50-day attributes](#include-50-day-values). |
| Include 52-week values | Off | Adds the [52-week attributes](#include-52-week-values). |
| Include overnight values | Off | Adds the [overnight attributes](#include-overnight-values). |
| Include post-market values | Off | Adds the [post-market attributes](#include-post-market-values). |
| Include pre-market values | Off | Adds the [pre-market attributes](#include-pre-market-values). |
| Include 200-day values | Off | Adds the [200-day attributes](#include-200-day-values). |
| Show trending icon | Off | Shows a trending icon (trending-up, trending-down or trending-neutral) instead of the currency icon. |
| Show currency symbol as unit | Off | Uses the currency symbol, such as `$`, as the unit instead of the code, such as `USD`. See the note below. |
| Show off-market values | Off | Shows the pre-market, post-market or overnight price as the sensor value when the market is in that state. Also turn on the matching **Include ... values** options. |

Saving symbol settings or options reloads the integration automatically.

**Note:** Turning on **Show currency symbol as unit** changes the sensor's unit and generates a warning like `The unit of this entity changed to '$' which can't be converted ...`. Resolve it from **Developer tools > Statistics** by choosing to update the unit of the historical values without conversion.

### Scan intervals

- A symbol uses the integration's scan interval unless it has a **Custom interval** or **Manual updates** of its own.
- Symbols with the same scan interval are grouped together and downloaded in one request.
- If a target currency needs conversion data, that is downloaded with the symbol's group, unless another group already downloads it.

### Target currency

A symbol can be shown in a currency other than the one Yahoo reports. For example, `EMIM.L` with target currency `EUR` is reported in USD but shown in EUR, converted using the symbol `USDEUR=X`.

- If conversion data for the target currency is not found, the symbol stays in its original currency.
- The conversion is only applied to the attributes that represent prices.

### Hiding the unit

**Hide the unit of measurement** removes the unit from a symbol's sensor, which can be useful for index symbols such as `^GSPC`.

**Note:** This generates a warning like `The unit of sensor.yahoofinance_gspc cannot be converted to the unit of previously compiled statistics (USD). Generation of long term statistics will be suppressed unless the unit changes back to USD or a compatible unit.` Resolve it as the message says, otherwise new data might not show in cards.

## Entities and devices

Each symbol creates a device named after the company or fund (for example *Delaware Ivy Science and Techno*), with the symbol as its main sensor. The device links to the symbol's Yahoo Finance quote page. If the first quote has not arrived yet, the device is named after the symbol and renamed once the name is known; a name you gave the device yourself is kept.

The symbol `ISTNX` generates the entity `sensor.yahoofinance_istnx`, with the current price as its state and these attributes:

```
state_class: measurement
attribution: Data provided by Yahoo Finance
currencySymbol: $
symbol: ISTNX
quoteType: MUTUALFUND
quoteSourceName: Delayed Quote
marketState: PRE
averageDailyVolume10Day: 0
averageDailyVolume3Month: 0
regularMarketChange: -0.5
regularMarketChangePercent: -0.57
regularMarketDayHigh: 0
regularMarketDayLow: 0
regularMarketPreviousClose: 88.34
regularMarketPrice: 87.84
regularMarketVolume: 0
regularMarketTime: 2025-08-16T00:01:15+00:00
forwardPE: 0
trailingPE: 0
fiftyDayAverage: 83.88
fiftyDayAverageChange: 3.96
fiftyDayAverageChangePercent: 4.73
preMarketChange: 0
preMarketChangePercent: 0
preMarketTime: 0
preMarketPrice: 0
postMarketChange: 0
postMarketChangePercent: 0
postMarketPrice: 0
postMarketTime: 0
twoHundredDayAverage: 75.97
twoHundredDayAverageChange: 11.87
twoHundredDayAverageChangePercent: 15.63
fiftyTwoWeekLow: 57.36
fiftyTwoWeekLowChange: 30.48
fiftyTwoWeekLowChangePercent: 53.14
fiftyTwoWeekHigh: 88.41
fiftyTwoWeekHighChange: -0.57
fiftyTwoWeekHighChangePercent: -0.64
dividendDate: null
dividendRate: 0
dividendYield: 0
trailingAnnualDividendRate: 0
trailingAnnualDividendYield: 0
trending: down
unit_of_measurement: $
icon: mdi:trending-down
friendly_name: Delaware Ivy Science and Techno
```

### Attributes

- The attributes can be null if there is no data present.
- The `dividendDate` is in ISO format (YYYY-MM-DD).

### Optional attributes

These attributes are only added when the matching integration option is turned on.

#### Include dividend values
- dividendDate
- dividendRate
- dividendYield
- trailingAnnualDividendRate
- trailingAnnualDividendYield

#### Include 50-day values
- fiftyDayAverage
- fiftyDayAverageChange
- fiftyDayAverageChangePercent

#### Include 52-week values
- fiftyTwoWeekLow
- fiftyTwoWeekLowChange
- fiftyTwoWeekLowChangePercent
- fiftyTwoWeekHigh
- fiftyTwoWeekHighChange
- fiftyTwoWeekHighChangePercent

#### Include overnight values
- overnightMarketChange
- overnightMarketChangePercent
- overnightMarketPrice
- overnightMarketTime

#### Include post-market values
- postMarketChange
- postMarketChangePercent
- postMarketPrice
- postMarketTime

#### Include pre-market values
- preMarketChange
- preMarketChangePercent
- preMarketPrice
- preMarketTime

#### Include 200-day values
- twoHundredDayAverage
- twoHundredDayAverageChange
- twoHundredDayAverageChangePercent

## Examples

- A symbol can be a financial index, such as `^SSMI`. See [world indices](https://finance.yahoo.com/world-indices/).
- Yahoo also provides currency conversion as a symbol, such as `GBPUSD=X`.
- The trending icons themselves cannot be colored, but colors can be added using [lovelace-card-mod](https://github.com/thomasloven/lovelace-card-mod). Here [auto-entities](https://github.com/thomasloven/lovelace-auto-entities) is being used to simplify the code.

  ```yaml
  - type: custom:auto-entities
    card:
      type: entities
      title: Financial
    filter:
      include:
        - group: group.stocks
          options:
            entity: this.entity_id
            style: |
              :host {
                --paper-item-icon-color: {% set value=state_attr(config.entity,"trending") %}
                                        {% if value=="up" -%} green
                                        {% elif value=="down" -%} red
                                        {% else %} var(--paper-item-icon-color))
                                        {% endif %};
  ```

## Migrating from YAML

Configuring the integration in `configuration.yaml` is deprecated. An existing `yahoofinance:` section is imported automatically on startup, but only when the integration is not configured yet:

- The integration-wide settings become the integration options, and each symbol becomes a symbol entry with its own target currency, unit and scan interval settings. Settings left at their defaults are not stored, so they follow any future change of the defaults.
- Once the entry exists, changes to the YAML are ignored. Make changes from the UI, and remove the `yahoofinance:` section from `configuration.yaml` to complete the migration. A repair issue (**Settings > System > Repairs**) reminds you of this until the section is removed.
- If the imported entry is deleted while the YAML section is still present, the YAML is imported again on the next restart.
- If the integration was already set up from the UI, the YAML section is ignored and the same repair issue is shown.
- If the YAML section is invalid, nothing is imported and a repair issue shows the error. An existing entry keeps working.

For reference, this is how the YAML settings map to the UI:

| YAML | UI |
| --- | --- |
| `symbols` | One symbol entry per symbol |
| `scan_interval` (integration) | Options > Update schedule and Scan interval (`manual` = **Manual updates**) |
| `decimal_places`, `include_*_values`, `show_trending_icon`, `show_currency_symbol_as_unit`, `show_off_market_values` | The options of the same name |
| `symbol` > `target_currency` | Symbol > Target currency |
| `symbol` > `no_unit` | Symbol > Hide the unit of measurement |
| `symbol` > `scan_interval` | Symbol > Update schedule (**Custom interval** or **Manual updates**) |

## Actions

- The action `yahoofinance.refresh_symbols` refreshes the data of all symbols. If an update is already running, the refresh is queued to run after it instead of sending a second request at the same time.
- The integration can be reloaded from its menu (**⋮ > Reload**) under **Settings > Devices & services > Yahoo Finance**.

## Events

- The event `yahoofinance_data_updated` is sent when data is updated. It contains the list of symbols updated. This can be used to take actions upon data update.

## Breaking Changes

- 1.6.0 - The integration is configured from the UI. The YAML configuration is imported once and then ignored (see [Migrating from YAML](#migrating-from-yaml)). The `yahoofinance.reload` action has been removed; reload the integration from its menu instead.
- 1.5.0 - All dividend values are controlled by the new setting `include_dividend_values`. The fifty_day, post, pre, two_hundred and dividend attributes are now `excluded` by default.
- As of version [1.2.5](https://github.com/iprak/yahoofinance/releases/), `scan_interval` can be `manual` to suppress automatic update.
- As of version [1.1.0](https://github.com/iprak/yahoofinance/releases/), the entity id has changed from `yahoofinance.symbol` to `sensor.yahoofinance_symbol`.
- As of version 1.0.0, all the configuration is now under `yahoofinance`. If you are upgrading from an older version, then you would need to adjust the configuration.
- As of version 1.0.1, the minimum `scan_interval` is 30 seconds.
