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

Skill install reporting is off by default. To share a count after a successful new installation, set `ODPS_ENABLE_INSTALL_METRICS=1`. The store receives the skill ID and a random event ID. Remove the setting to stop. `ODPS_DISABLE_INSTALL_METRICS=1` overrides opt-in. Updates and failed installs are excluded.

The SDK stores a receipt outside each skill folder. It refuses to replace an existing unmanaged skill, a locally modified skill, a symlinked file or a changed package with the same version. It checks the content and metadata against one pinned catalog snapshot; a repository revision is provenance, not independent proof of safety. Update checks disclose changed plugin or skill requirements. Review them and use `--accept-requirement-changes` only when intended. Prerelease installation and updating require `--allow-prerelease`. A required dependent skill is reported as blocked until compatibility and installation are handled explicitly.

The SDK installs the skill folder, including its release history and declared resources; it does not install SDK plugins or purchase licenses. `skills inspect` and update checks report declared plugin requirements and distinguish unknown from an empty list. A commercial plugin's entitlement remains unknown until verified through that plugin. If access is missing, explain the entitlement and use the catalog’s `codex_info_url` for setup information. A missing information URL stays unknown. Maysano-distributed skills can use `details_url` when a user requests a purchase in the store. Optional plugins do not block unrelated paths. Missing or unverified product and installation links remain unknown.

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

The IDs above illustrate the syntax; check search results for available collections. A workflow can require multiple plugins without belonging to their collections. The collections index is read from the same pinned Git revision as individual skills. Vendor-owned skills are maintained in their plugin repositories. The SDK can install a listed skill from the SDK, Open Semantics, Data Contract, DataComPy, DuckDB, Professional Databricks or Professional Semantics only when the listing identifies an exact vendor commit and its canonical GitHub URL matches that commit; unpinned listings are discoverable but cannot be installed by the SDK. Other external sources remain owner-managed. If the community revision has no collections index, collection commands report an error rather than an empty catalog. Installation preflights existing member folders and does not overwrite them. If a later member fails, the result reports what was installed, the failure and remaining members; retry explicitly with the failed and remaining member IDs after resolving the issue. Plugin installation and licensing remain separate.

Python callers can also use `search_collections()`, `inspect_collection()` and `install_collection()`. `search()` accepts a `plugin` filter. These capabilities are part of the local source changes and require an SDK release before users of an older package can use them.

Submit new community skills and versions through the [store submission form](https://plugins.maysano.com/skills/submit/). The store associates submissions with the signed-in owner, runs automated checks and emails the owner after publication. `SKILL.md` is required, declared resources must be supplied, and the initial release history is optional.

Owners can manage submitted community skills through the store or CLI:

```bash
open-data-products skills my-submissions --email contributor@example.org
open-data-products skills refresh-version SUBMISSION_ID VERSION_ID --email contributor@example.org
open-data-products skills cancel-version SUBMISSION_ID VERSION_ID --email contributor@example.org
open-data-products skills unpublish-submission SUBMISSION_ID --email contributor@example.org
open-data-products skills publish-submission SUBMISSION_ID --email contributor@example.org
open-data-products skills delete-submission SUBMISSION_ID --email contributor@example.org --confirm-id my-skill
```

New versions must increase the version and include a change note; automated checks run before merge, and the existing version remains published while checks run. Unpublishing removes the skill from the current GitHub catalogue and store until republished. Deletion removes it from the current branch and catalogue, but existing Git history remains. Copies and old snapshots outside the store can persist. These controls require a configured store and a GitHub App allowed to update the repository's default branch. Automated checks reject selected unsafe instructions, common inappropriate language, recognizable credentials and personal identifiers, and executable or binary supporting files. They cannot guarantee that a skill is safe or contains no sensitive information.

## SDK 0.9.0 skill examples

SDK 0.9.0 runs the commands in these skills. To install one with that release,
download the source archive at the revision linked by the store. Copy its
entire `skills/<id>` directory, including `examples/`, to the project's
`.agents/skills/` (Codex) or `.claude/skills/` (Claude Code). Use a new
destination to preserve local edits. In the project Python environment run
`python -m pip install open-data-products==0.9.0`. No plugin is required.

For **From a DCAT catalogue to an ODPS product**, copy both
`assess-dcat-catalog` and `draft-odps-from-dcat`. Each includes the same
air-quality RDF so either can also be used independently. Ask the first skill
to inventory the catalogue, then pass the returned air-quality dataset IRI,
original RDF file and desired output path to the second skill.

To repeat the examples against the published release, set
`ODP_SKILL_TEST_CLI` to the absolute path of the 0.9.0 executable in its
own environment and run `python -m pytest tests/test_sdk_skill_examples.py`
from the SDK source checkout.
