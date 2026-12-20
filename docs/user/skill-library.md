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

Find a task directly, or browse a plugin's explicitly declared skill collection:

```bash
open-data-products skills search "contract review"
open-data-products skills search --plugin example-plugin
open-data-products skills collections search "contract review"
open-data-products skills collections inspect example-collection --json
open-data-products skills collections install example-collection --target codex
open-data-products skills collections install example-collection --skill example-skill --target codex
```

The IDs above illustrate the syntax; check search results for available collections. A workflow can require multiple plugins without belonging to their collections. The collections index is read from the same pinned Git revision as individual skills. Vendor-owned skills are maintained in their plugin repositories. The SDK can install a listed Databricks or Semantics vendor skill only when the listing identifies an exact vendor commit and its canonical GitHub URL matches that commit; unpinned listings are discoverable but cannot be installed by the SDK. Other external sources remain owner-managed. If the community revision has no collections index, collection commands report an error rather than an empty catalog. Installation preflights existing member folders and does not overwrite them. If a later member fails, the result reports what was installed, the failure and remaining members; retry explicitly with the failed and remaining member IDs after resolving the issue. Plugin installation and licensing remain separate.

Python callers can also use `search_collections()`, `inspect_collection()` and `install_collection()`. `search()` accepts a `plugin` filter. These capabilities are part of the local source changes and require an SDK release before users of an older package can use them.

When the store's community submission service is configured, contributors can submit a complete skill folder and check their submissions:

```bash
open-data-products skills submit ./my-skill --email contributor@example.org --domain healthcare --confirm-rights
open-data-products skills my-submissions --email contributor@example.org
```

The skill folder must contain `SKILL.md`, `RELEASE-HISTORY.md` and every declared resource. The domain option is optional and repeatable; when used it replaces the domains in the submitted skill metadata. The rights flag confirms the contributor has permission to publish the files publicly. The CLI requests an email sign-in code and reads it privately from the local terminal; it keeps the authenticated store session in memory and signs out after the operation. A submitted skill is sent to the community GitHub repository for its checks. An open pull request is not a published catalog entry. The user can also track submitted skills in their store profile. These commands are local SDK changes and require a later release to become available in an installed package.

For a plugin listed in the Maysano store, its skill can declare the exact store catalog slug as `store_plugin_id` in its `odps-plugins` entry. When such a skill is inspected, installed, or checked for updates, the SDK looks up that ID in `https://plugins.maysano.com/api/plugin-index` and reports the product-page URL and store lookup status. The store index is independent of the pinned skills snapshot. If the index is unavailable, malformed, the ID is absent, or license information conflicts, the SDK reports that state rather than guessing. A store listing is not evidence of a published build, compatibility, a successful purchase or entitlement. Other plugins may use their own catalog-declared verified product links. Skill instructions still contain the prerequisite checks and installation guidance needed by the assistant.
