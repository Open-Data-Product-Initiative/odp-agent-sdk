# Skill library

The SDK can search and manage skills and workflows from the public Maysano skills repository. Each catalog request resolves `main` to a Git revision and retrieves the catalog and selected skill files from that same revision. These are the repository's current records, not independently reviewed SDK releases. Catalog entries may be experimental, have unknown licenses or plugin requirements, or report an assistant as untested.

```bash
open-data-products skills search "education product" --assistant codex
open-data-products skills inspect education-product-definition --json
open-data-products skills install education-product-definition --target codex
open-data-products skills check-updates --target codex
open-data-products skills update education-product-definition --target codex
```

Use `--target claude-code` for Claude Code. Project scope is the default; use `--scope user` or an explicit `--destination` to select another discovery directory. Install and update write only when explicitly invoked. Search, inspect and update checks do not install anything. Restart the assistant if it does not discover a newly installed skill. The SDK does not configure the assistant or prove that it loaded the skill. If the host protects its discovery directory and denies the write, request approval through the host for the specific installation or update and retry. If approval is unavailable or denied, report the blocker; copying a skill elsewhere does not make it discoverable. Do not bypass the host sandbox.

The SDK stores a receipt outside each skill folder. It refuses to replace an existing unmanaged skill, a locally modified skill, a symlinked file or a changed package with the same version. It checks the content and metadata against one pinned catalog snapshot; a repository revision is provenance, not independent proof of safety. Update checks disclose changed plugin or skill requirements. Review them and use `--accept-requirement-changes` only when intended. Prerelease installation and updating require `--allow-prerelease`. A required dependent skill is reported as blocked until compatibility and installation are handled explicitly.

The SDK installs the skill folder, including its release history and declared resources; it does not install SDK plugins or purchase licenses. `skills inspect` and update checks report declared plugin requirements and distinguish unknown from an empty list. A commercial plugin's entitlement remains unknown until verified through that plugin. If the user lacks a license, ask them to purchase or obtain access through the verified product link before plugin setup. Do not perform the purchase or request license secrets. Optional plugins do not block unrelated paths. Missing or unverified product and installation links remain unknown.

Python callers can use `SkillLibrary.search()`, `inspect()`, `install()`, `check_update()`, `check_updates()` and `update()`. Installation and updates take an explicit destination path. No state-changing MCP tool is added.

For a plugin listed in the Maysano store, its skill can declare the exact store catalog slug as `store_plugin_id` in its `odps-plugins` entry. When such a skill is inspected, installed, or checked for updates, the SDK looks up that ID in `https://plugins.maysano.com/api/plugin-index` and reports the product-page URL and store lookup status. The store index is independent of the pinned skills snapshot. If the index is unavailable, malformed, the ID is absent, or license information conflicts, the SDK reports that state rather than guessing. A store listing is not evidence of a published build, compatibility, a successful purchase or entitlement. Other plugins may use their own catalog-declared verified product links. Skill instructions still contain the prerequisite checks and installation guidance needed by the assistant.
