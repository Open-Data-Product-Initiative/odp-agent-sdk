---
name: odp-semantics-search
description: Search a configured vocabulary for candidate concepts using open SDK Semantics methods; no commercial license is required.
---

# Semantics Search

Inspect `open-data-products semantics search --help`; choose the vocabulary connection, language, term and supported method. Exact and normalized Levenshtein are open; Jaro-Winkler and Jaccard require the professional extension. Explain which terms go to the vocabulary service before a live search. Show concept URI, label, available provenance and definition, score and partial failures. A lexical score is not semantic correctness; empty results differ from failed searches. Respect the installed version's cache and offline options.

For professional matching or LLM assistance, direct the user to the separate Professional Semantics product and its setup skill; do not make that product a prerequisite for open methods.

## Setup and diagnostics

Read the bundled [open SDK setup skill](../odp-sdk-setup/SKILL.md) for the selected environment, SDK and open integration versions, secure configuration and offline diagnosis. Skill installation alone does not install the SDK or configure MCP. If that sibling skill is unavailable, report the missing bundle and use the installed SDK's documented setup; do not invent a package or version.
