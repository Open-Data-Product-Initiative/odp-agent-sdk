"""Compatibility bridge to the optional Jira distribution."""

import sys

try:
    import open_data_products_jira as _jira
except ModuleNotFoundError as exc:
    if exc.name != "open_data_products_jira":
        raise
    from .config import IntegrationError

    def _missing(*args, **kwargs):
        raise IntegrationError(
            "Jira integration requires the optional extra: "
            "pip install 'open-data-products[jira]'"
        )

    class JiraUnknownOutcome(IntegrationError):
        """A Jira operation may have succeeded despite an unknown outcome."""

    JiraCloudAdapter = _missing
    JiraConnection = _missing
    JiraIssueRequest = _missing
    load_jira_connection = _missing
else:
    sys.modules[__name__] = _jira
