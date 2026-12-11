# Open Data Products Jira integration

Install with `pip install "open-data-products[jira]"`. This distribution reads Jira Cloud issues and searches with JQL; project and issue-type discovery support configuration.

```sh
open-data-products jira read DATA-123 --config connections.yaml --connection jira
open-data-products jira search 'project = DATA' --limit 20 --config connections.yaml --connection jira
```

Reviewed issue creation, attachments and handover delivery are provided separately by the professional Jira plugin.
