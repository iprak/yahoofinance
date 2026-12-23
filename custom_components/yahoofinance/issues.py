"""Repair issues for the Yahoo Finance integration."""

from homeassistant.core import HomeAssistant
from homeassistant.helpers import issue_registry as ir

from .const import DOMAIN, YAML_DEPRECATED_ISSUE_ID

YAML_MIGRATION_DOCUMENTATION_URL = (
    "https://github.com/iprak/yahoofinance#migrating-from-yaml"
)


def async_create_yaml_deprecated_issue(hass: HomeAssistant) -> None:
    """Ask the user to remove the `yahoofinance:` YAML section.

    The section is only used for a one-time import, so it has no effect once the
    integration is configured. The issue is not persistent: it is created again on
    each start for as long as the YAML section exists.
    """
    ir.async_create_issue(
        hass,
        DOMAIN,
        YAML_DEPRECATED_ISSUE_ID,
        is_fixable=False,
        is_persistent=False,
        severity=ir.IssueSeverity.WARNING,
        translation_key=YAML_DEPRECATED_ISSUE_ID,
        learn_more_url=YAML_MIGRATION_DOCUMENTATION_URL,
    )
