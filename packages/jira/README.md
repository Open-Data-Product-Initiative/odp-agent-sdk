# Open Data Products Jira integration

This package provides the Jira Cloud adapter for the Open Data Products SDK.
Install it with `pip install "open-data-products[jira]"` and see the SDK's
Jira integration documentation for configuration and reviewed delivery.

The development source also supports reading a Jira issue and searching with JQL. Install the matching SDK and Jira integration from this source; the published 0.9.0 Jira package may not include these commands:

```sh
open-data-products jira read DATA-123 --config connections.yaml --connection jira
open-data-products jira search 'project = DATA' --limit 20 --config connections.yaml --connection jira
```

The existing reviewed Jira delivery workflows remain available for compatibility.
