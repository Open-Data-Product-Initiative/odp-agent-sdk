# Commercial SDK products: skills and implementation plan

Status: product direction and proposed implementation, 11 December 2026. This is
an implementation plan, not a release announcement. It covers the current and planned commercial products identified in the adjacent
store catalog and applies to future products. OpenMetadata and DataHub are not
commercial products at this time, despite their existing catalog entries.
A catalog entry, optional SDK package or skill is not proof of a commercial
capability, release, entitlement, or support commitment.

## Product and architecture

Each commercial plugin is **one product**: a licensed SDK extension plus the
skills needed to discover, set up and use its supported workflows in Claude Code
and Codex. Distribute host-compatible skill packages through the chosen
marketplace(s), and the extension in compatible Python distributions; link them
from one product page and one guided setup. A customer can enter through either
skill search or the product page. The licensed extension, not the skill prompt,
enforces commercial authorization. The extension must also expose its supported
capabilities to CLI, CI and Python users without either assistant. MCP is an
optional additional interface, not a prerequisite for a product or a substitute
for these interfaces. Where a public Python interface or CI contract is absent,
its design and implementation are a release task, not a current claim.

The intended entry point is a user finding a product skill in the Claude Code or
Codex registry, installing it, and starting the workflow. The skill checks the
selected environment and can install missing open SDK components from a trusted
source when authorized. When the requested capability requires the commercial
extension, it explains the boundary and links to the product page and pilot so
the user can discuss purchase or evaluation. After the user obtains access, the
same flow guides extension installation, activation and configuration. The
existing product pages are discussion routes; they do not establish released
products, self-service checkout or active pilot entitlement. Initial portable and Claude Code plugin manifests accompany each skill.
Marketplace catalogs, host installation tests, submission and publication
remain release work; source files and manifests alone do not put a skill in
either registry.

Skills orchestrate documented, version-compatible interfaces; they do not
reimplement business logic, bypass license checks or invent unsupported flags.
Prefer an existing bounded MCP tool where it covers the workflow, otherwise use
the documented CLI with structured output; a supported Python API can serve
local automation. A plugin may own a separate MCP server or a documented SDK
integration point. Never assume setup entry-point discovery registers commands,
MCP tools or adapters. MCP configuration is an explicit, optional setup step;
CLI-capable workflows must remain usable when MCP is absent.

Open SDK skills should remain independently discoverable and usable without a
purchase. Existing `odp-author`, `odp-validate` and `odp-explore-graph` are
open starting points; add or extend open platform-discovery skills only where
needed and supported. Commercial skills can refer to them without requiring a
commercial entitlement for open work. A skill's description must name its
customer outcome, supported platform, required SDK/integration and compatible
versions, and whether a separately installed licensed extension is required.
Include discovery terms for both the platform and the task. Proposed names below
are planning labels, not published marketplace identifiers.

## Skill-first setup and local diagnosis

The product's setup skill presents a single checklist, records what is ready,
and resumes after each user action. It must:

1. Identify the assistant host and the Python environment/interpreter that will
   actually run the selected CLI or MCP server; explain environment mismatch.
   Inspect installed distribution metadata and executable paths locally. Check
   Python, SDK, open integration, commercial extension, skill and plugin API
   versions against a shipped, versioned compatibility matrix. Distinguish
   missing, incompatible and unknown; do not guess compatibility from a reused
   version number. Provide the product's trusted installation instructions for
   missing components and explain supported platforms and package sources.
2. Inspect shared workspace and named connection configuration without
   displaying secrets. Check required non-secret settings, credential reference
   presence and read-only mode; distinguish a present reference from a valid
   credential or platform permission. Reuse shared configuration and guide the
   user through SDK setup. Preview any local configuration changes and obtain
   approval before writing. Ask the user to enter secrets directly into the
   appropriate secure activation or credential mechanism, never into the chat,
   command history, repository or diagnostic report.
3. Check local activation material and product identity without exposing keys;
   guide activation for the correct product and installation. Offline diagnosis
   can say missing, present, malformed or unverifiable locally, but cannot
   establish current entitlement, revocation, service reachability or platform
   access. Current Databricks, Jira and Semantics development clients require
   online authorization for their commercial operations; offline diagnostics
   do not grant offline commercial use. Offline entitlement policy is a separate
   product decision.
4. Offer explicit MCP setup only if the user selects it and the product actually
   supports it. Show server command, environment and permissions for review,
   then verify the configured server in the selected host. Installing a skill
   installs neither SDK nor MCP configuration. Provide the CLI route regardless.
5. Run a local, offline-first diagnostic with stable categories, actionable
   next steps and a redacted machine-readable report: environment, dependencies,
   version compatibility, configuration, credential references, activation
   material, chosen interface and host setup. Never resolve or print secrets,
   customer content or absolute paths in a shareable report; distinguish local
   facts from unknowns. Installation, activation, endpoint, permission and
   entitlement checks that need a network are separately identified and run
   only with the user's permission. Before online assistance or sharing a
   report, show the destination and exact redacted data, obtain consent, and
   allow inspection or cancellation. No automatic upload or telemetry.

This diagnostic and guided setup are **planned shared product requirements**;
existing `config extensions list` reports local entry-point metadata only. It
is not a compatibility, licensing or connection health check. Online activation
and commercial authorization are separate from optional network diagnostics.

## Review and execution contract

Before any external change, present the target account, environment and object,
proposed operation and diff/payload, input sources and attachments, permissions,
validation findings and unresolved assumptions, destructive or irreversible
consequences, and what will be sent to each service. Obtain the user's explicit
execution decision; bind it to the reviewed input and target using the
underlying workflow's supported review/digest and freshness checks. For bulk
work, show each item and partial-failure behavior. Deletion requires its
additional explicit confirmation. Do not claim a skill's conversational consent
is itself a platform authorization or bypass a read-only profile. On stale
review, require a fresh review; on partial or unknown outcome, report what is
known and inspect the destination before any retry. Apply the same rules in CI
through explicit, auditable inputs and existing guards, not an assistant-only
approval. For external LLM or vocabulary calls disclose the content and
destination before sending; human review of proposed semantic mappings remains
necessary. Local file writes should also identify destination and overwrite
behavior before approval.

## Skill ownership and source locations

Open SDK capabilities have their skills in the SDK's `skills/` directory and
use `odp-sdk-setup`, with additional open integration setup skills where useful.
Commercial capabilities and their setup skills belong to the relevant
professional repository. A commercial product may rely on the open SDK, but an
open workflow must not require installing or activating a commercial extension.
Each capability skill links to a setup skill in its own distribution. Installing
either skill bundle does not install its Python packages or configure MCP.

| Product | Open SDK skills | Commercial repository skills |
| --- | --- | --- |
| Databricks | Ontos discovery and comparison | Setup, reviewed product changes and contract association |
| Jira | Local handover preparation | Setup, reviewed issue creation and delivery |
| Semantics | Concept search, payload analysis and draft export | Setup, Jaro-Winkler/Jaccard methods and LLM assessment |
| AWS DataZone | Discovery, draft and comparison | Setup and proposed change planning; remote writes remain unimplemented |
| OpenSpec | Handover preparation and structural validation | Setup for a proposed extension; repository automation is unimplemented |
| GitHub | Local handover preparation | Setup and proposed repository change review; SDK GitHub automation is unimplemented |
| Dawiso | SDK document validation may assist local planning | Setup, local mapping and change planning; no Dawiso adapter established |
| OpenMetadata | Integration setup, discovery, reviewed changes and contracts | None; this remains open |
| DataHub | Integration setup, discovery, reviewed changes and contract ingestion | None; this remains open |

The initial open and commercial host manifests and skill sources are not
marketplace releases. The provisional OpenMetadata and DataHub standalone skill
repositories have been superseded by SDK sources. Proposed product repositories
do not establish released extensions. Marketplace catalogs, host installation
tests, submission and publication remain open.

## Product inventory and workflow ownership

The following rows define intended skill coverage. **Open** means current SDK
code or its open integration as checked in this workspace, not necessarily a
published version; **commercial development** means code in the adjacent local
professional repository, not a release. **Proposed** means no commercial
implementation was established by this review. Each product includes a setup
and diagnostics skill plus the focused outcome skills inventoried above; the
rows below describe desired outcomes, with the source bundles listed above.
All use the common setup and review contract above. The skill bundles are not
yet published. Interfaces for proposed capabilities are design targets only.

| Product and status | Customer outcome and skill coverage | Workflow ownership and invocation; review before external changes |
| --- | --- | --- |
| **Databricks — commercial development** | `odp-databricks-ontos-write`: compare definitions and review Ontos product changes. Open `odp-databricks-discover` helps find/read/export. | Open SDK Databricks CLI/Python provides discovery, reads, comparison and local export. The professional CLI and its separate MCP server implement reviewed Ontos create, update, version, delete and contract association; use both for end-to-end handover. Review target, actual changes and contract association; permanent deletion requires confirmation. Unity Catalog changes and Marketplace publishing in the catalog are proposals, not demonstrated commercial functionality. |
| **Jira — commercial development** | `odp-jira-deliver`: review a prepared package and deliver an issue and attachments; open Jira reads and search remain in the SDK. | Open SDK retains Jira reads/search and local handover preparation in the accompanying development split. Professional Jira CLI and its MCP server implement reviewed issue creation and delivery; use both for preparation through delivery. Review project, issue fields, attachments and digest; inspect Jira before retrying uncertain creation or partial uploads. Grouped issue creation and synchronization remain proposals. Existing SDK handoff documentation may describe earlier behavior; release/migration must reconcile it. |
| **OpenSpec — commercial proposed** | `odp-openspec-prepare`: prepare a reviewable repository handover and check alignment; open `odp-author`/`odp-validate` support SDK artifacts. | Open SDK prepares handover artifacts and optionally invokes separately installed OpenSpec structural validation. Repository changes, PR gates and alignment features as a commercial product are proposals; establish the boundary and actual extension interface first. Review target repository, files/diff, schema and any PR action. Local generation does not itself modify an external system. |
| **Semantics — commercial development** | `odp-semantics-analyze`: discover candidates and review payload mappings and draft semantic artifacts; open `odp-semantics-search` covers open search/analysis. | Open Semantics extension provides exact and normalized Levenshtein methods and local report/export workflows. Professional adds Jaro-Winkler, Jaccard and `--llm` through the existing SDK semantics CLI and extension APIs. Both use the shared vocabulary profile. Review candidate evidence, sample limits, selected mappings and any LLM/vocabulary data sent; lexical score is not semantic correctness. ODPS 4.3 remains a development draft. Do not imply MCP exists. |
| **AWS DataZone — commercial proposed** | `odp-datazone-change-plan`: inspect existing assets and review proposed product changes; open `odp-datazone-discover` uses read-only SDK discovery. | Open AWS integration has bounded reads, comparison and local drafts via CLI/Python and selected MCP tools; no AWS publication or writes are implemented. Commercial create/update is proposed, requiring an extension and reviewed interface. Review account, region, domain, project, affected assets and payload; do not imply grants or publication already work. |
| **Dawiso — commercial proposed** | `odp-dawiso-mapping-plan`: plan comparisons using supplied metadata. An open discovery skill is contingent on an actual open adapter. | Catalog describes the outcome; no implemented adapter or commercial boundary was established here. Define open versus commercial scope and supported CLI/Python/MCP interfaces before promising either. Review destination, mapping, source and diff. |
| **GitHub — commercial proposed** | `odp-github-handover`: review repository artifacts, checks and delivery tasks; use open author/validate skills for SDK documents. | Open local artifact preparation exists; GitHub repository writes, PR checks and issue integration as a commercial product are proposals. Define boundaries and extension interfaces first. Review repository, branch, diff, PR/issue action and permissions. |

### Open integrations outside the commercial product plan

**OpenMetadata and DataHub remain as they are.** Their existing open SDK
integrations, including reviewed writes, stay open; no commercial plugin is
planned for either at this time. Their catalog entries do not represent current
commercial products and should be corrected in the catalog as a separate
follow-up. Initial open `odp-openmetadata` and `odp-datahub` skills help users discover,
configure and use the existing integrations, including supported reads,
comparisons and reviewed writes. Their descriptions should name the outcome,
SDK and integration requirements, and state that no commercial extension or
license is required. They should guide installation and local configuration
checks, explain optional MCP setup only where supported, and invoke documented
open CLI, Python or MCP interfaces without claiming unsupported capabilities.
Before external changes, they follow the same review and execution contract
above. The common offline diagnostic principles apply without commercial
activation checks. These initial skills are SDK source bundles, not published marketplace artifacts. See the
[OpenMetadata guide](../integrations/openmetadata.md) and [DataHub guide](../integrations/datahub.md)
for existing capabilities and verification limits. A future change to this
decision requires a separate product decision.

The separate healthcare interoperability idea in the Semantics plan is a
potential future product, not an existing plugin. If pursued, it receives this
same skill/setup contract and a separately defined scope; it must not absorb or
relabel general Semantics capabilities. Other future commercial plugins must
add a row with outcome, open/commercial boundary, actual interfaces, skill
coverage, configuration, and review requirements before release.

## First implementation path and gates

1. **Establish release baselines.** Inventory exact SDK and professional
   Databricks revisions, public interfaces, license enforcement, wheel support,
   current rights and real compatibility; publish distinct compatible versions.
   Databricks is the first pilot because it already has a separate CLI, MCP and
   reviewed writes. Its development authorization service and sandbox checkout
   are not production readiness. Resolve any private SDK dependencies before
   presenting an API as supported.
2. **Specify the shared setup/diagnostic contract.** Define versioned local
   results and safe error codes, installation and activation recovery, optional
   network checks, host configuration and redaction. Build it in a reusable
   location chosen after confirming plugin ownership; do not duplicate licensing
   enforcement in skills. Verify clean environments, incompatible versions,
   missing configuration, missing/invalid activation, offline operation and
   no secret leakage. Unknown entitlement must never be reported as valid.
3. **Deliver one Databricks product experience.** Package host-compatible
   marketplace skills and link them to the same product and extension release.
   Start from a skill search in each host, install missing pieces in the selected
   environment, activate, reuse the named connection, and perform an open read
   and reviewed professional write. Verify CLI and Python/CI paths independently;
   exercise MCP only after explicit setup. Mock remote calls in routine tests;
   use an authorized disposable Ontos environment for a separately approved
   live test. Check read-only denial, stale digest, deletion and uncertain
   outcomes. Do not claim live verification from mocked tests.
4. **Generalize and roll out.** Apply the contract to Jira and Semantics after
   resolving their supported public API and release compatibility; then define
   the actual boundaries and implement capabilities for proposed products.
   Test both assistants, skill metadata and discovery, installed artifacts,
   clean/offline setup, cross-plugin entitlement isolation, shared configuration,
   removal, upgrades and incompatible combinations. Keep CLI/CI/Python parity
   and independent open SDK operation as release gates for every product.

## Product decisions still required

- Which marketplaces, skill packaging/review and update channels support both
  hosts, and how does the product page link to each without a second purchase?
- Supported SDK, Python, OS and architecture matrix, package provenance and
  distribution access; versioning and release ownership across repositories.
- Terms and ownership for Apache-licensed existing code, new work and skills;
  price, support, seats, activation limits, recovery and whether any offline
  entitlement or grace period is allowed. Preserve existing Apache rights.
- Define boundaries for OpenSpec, DataZone, Dawiso and GitHub. Decide whether
  their catalog claims exceed intended scope; correct the OpenMetadata and
  DataHub entries to reflect the decision that they are not commercial products.
- The supported public Python and CI contract, review evidence format, and the
  MCP versus CLI interface for each product; ownership of shared diagnostics.
- How optional support data is transmitted, retained and deleted, and what
  consent and customer-controlled redaction are required.
