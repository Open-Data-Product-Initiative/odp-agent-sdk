# Plan: publish individual skills where coding agents and users can find them

Status: proposed plan, 19 December 2026. This document is a plan, not evidence
that skills have been submitted, published, indexed or deployed. No SDK release
is included in this work.

## Goal

Make individual, self-contained skills discoverable and installable through
three high-priority channels:

1. **skills.sh** and its GitHub-compatible skills ecosystem.
2. **OpenAI's plugin directory**, used by Codex and ChatGPT.
3. **Claude's plugin directory**, including Claude Code.

The item being authored, described, tested and discovered is a **skill**. All
community skills are maintained in the existing public
[skills repository](https://github.com/Maysano/Professional-skills-and-workflows),
one folder per skill. Vendor plugin skills are maintained and bundled in their
respective plugin repositories. The community index links to both kinds without
maintaining copies of vendor skill instructions. The store can display skills and their publication status;
it is not necessary to have a commercial product to publish an open skill.
Some directories require a plugin-format package to distribute one or more
skills. Treat that package as a channel-specific distribution wrapper, not a
replacement for the skill or an assertion that the skill is a paid product.
The wrapper should not introduce tools, connectors or services that the skill
does not need.

Covering all three channels is a reasonable way to reach a large share of our
Codex, Claude Code and broader agent-skills audience. This is a hypothesis, not
a measured majority: there is no audience or attribution data yet. Measure
actual reach after launch. None of these channels makes a skill automatically
available to every coding agent; directory discovery, installation and local
skill loading remain separate steps.

## Current state and boundaries

- The store has product and skill listing information and an implemented
  `GET /api/plugin-index` for commercial product IDs and product-page URLs.
  That endpoint is a product index, not a directory of installable skill
  bundles. Its public deployment has not been established by this plan.
- The public [skills and workflows library](https://github.com/Maysano/Professional-skills-and-workflows)
  is the canonical repository for community skills and an index of vendor-owned
  skills. The vendor plugin repository is authoritative for its own skills.
  A store listing does not itself establish a complete installable skill folder.
- The store's existing skill records contain names and descriptions. A listing
  alone does not establish that a real, installable `SKILL.md` exists or that
  the store can redistribute it.
- The SDK skill search and install feature has been merged but not released on
  PyPI. Do not require an SDK release to implement or test skill publication.
- Keep each skill's metadata, actions, local checks and missing-dependency
  guidance in its own `SKILL.md`. A separate index or wrapper helps discovery;
  it must not become a required replacement for the skill's instructions.
- Skills can be open, commercially licensed, mixed or unknown. A skill may
  require an SDK, a commercial plugin or no plugin. The skill's availability,
  the dependency's installation, the dependency's license and the user's
  entitlement are distinct states.

## Design principles

1. **One authoritative folder per skill, multiple channels.** Community skill
   folders live in the shared repository; plugin-specific skills live with their
   vendor plugin. Index their locations and pin source revisions, then generate
   channel packages from the owning repository. Do not maintain a second copy
   of vendor instructions. Respect each contributor's rights and permitted channels.
2. **Publish skills individually.** Each skill has a stable ID, name,
   description, owner, version, license, source revision, required files,
   supported hosts and explicit dependency and entitlement information.
   Record unknowns as unknown. Multiple skills can share a distribution wrapper,
   but users must be able to understand which skill does what.
3. **The repository publishes; the store connects.** GitHub Actions can validate
   the repository and generate publication artifacts. The store can read its
   index and associate skills with products and status. Preserve contributors'
   attribution, permissions and withdrawal rights; do not assume every skill
   requires a commercial plugin or uses Maysano's licensing.
4. **Do not invent availability.** A published skill is not proof that its
   software dependency has a released build, is compatible with the user's
   environment, or is licensed to the user. Record and display these separately.
5. **Validate and observe.** Catalog validators detect missing fields and
   malformed bundles; they cannot prove that all required dependencies were
   declared, that links are correct or that instructions work. Require evidence
   from actual task simulations and maintain channel-specific test results.

## Three supported skill variations

The repository and publication system must support all three arrangements:

1. **One standalone skill, no plugin.** The skill is a complete, independently
   installable folder. It can require the SDK or other documented prerequisites,
   but it has no SDK plugin dependency. No plugin listing, store product link
   or commercial entitlement is needed to use it.
2. **One or more skills for a plugin.** By default, every SDK plugin has a
   **skill collection containing one or more skills**. Each skill is an
   independently maintained folder covering a task. The plugin may be open or
   commercial. Its supported installation path can distribute its associated
   skills without turning them into separately maintained copies. Existing
   plugins with no verified associated skill are a gap to resolve, not a
   reason to invent an implementation.
3. **A workflow expressed as a skill that uses one or more plugins.** The
   workflow has its own `SKILL.md` and may coordinate several plugins in order.
   Record each plugin separately and identify which workflow path and steps need
   it, whether it is required or optional for that path, its verified setup and
   compatibility, and any applicable license. A workflow can use a plugin
   already associated with other skills without changing their ownership.

These are relationships, not three mutually exclusive storage types. A plugin
can be associated with many skills; a workflow skill can depend on multiple
plugins; and the same plugin can appear in more than one workflow. A workflow
still lives in its own single skill folder alongside all other skills. The
metadata and generated indexes must represent a list of plugin relationships,
not a single `plugin_id` field on each skill.

For every workflow path, distinguish a plugin **associated with** a skill from
a plugin **required to execute** a particular step. Check only the SDK, inputs
and plugins needed for the selected path. Install and recheck each missing
required plugin individually when authorized, and handle each commercial
plugin's entitlement and store link separately. If one required plugin cannot
be installed or licensed, report its affected steps and continue independent
steps where possible; do not claim the full workflow succeeded. An optional
plugin is checked or installed only when its path is selected. Unknown
requirements remain unknown, not an empty list.

## Two discovery paths

Support both task-oriented skill discovery and product-oriented collection
discovery from the same GitHub skill metadata and generated indexes:

1. **Find an individual skill or workflow.** Search by task, name, description,
   domain or related plugin. Show its purpose, type, plugin requirements and
   relevant collection links; keep it individually inspectable and installable.
2. **Find a plugin's skill collection.** Search by plugin/collection name or a
   member skill's task. Show the plugin, the collection and its individual
   member skills; allow inspection of each member and, where supported, install
   a selected skill or the collection. A single-member collection is valid.

Search must distinguish an explicitly attached skill from a workflow that
merely depends on a plugin. A workflow can link to multiple relevant plugins
without silently becoming a member of each collection. Unknown requirements,
unverified compatibility and unavailable listings must remain visible as such.
Never manufacture collections, skills, licenses or product URLs from store
marketing descriptions. Do not make the store, a commercial license, a paid
plugin or a particular directory a prerequisite for discovering an open skill.

**Implementation acceptance:** The machine-readable repository catalog supports
both paths without duplicating maintained `SKILL.md` content. The SDK can
search and inspect both types from the same pinned repository revision. The
store exposes navigable skill/collection links only for verified catalog
records, with useful empty or unavailable states. A test fixture demonstrates a
standalone skill, a plugin with multiple member skills, and a workflow that
requires multiple plugins. Real listings must not be inferred from the fixture.

## Plugin skill collections

For every plugin, make a collection of **one or more attached skills** the
default. This includes a single-member collection when a plugin has one skill.
A collection is a discoverable, versioned view of **individual skills**, not a
new skill and not the plugin software. This default does not require a standalone
skill with no plugin to be associated with an artificial plugin or collection.
Each member retains its own `SKILL.md`, metadata, version, license, checks and
release history in its owning repository. Users can find an individual skill
or explore the related skills as a collection.

For example, a plugin could have separate setup, discovery and update skills.
Its collection would list those three skills by their real IDs and describe
what each does. Those labels are illustrative, not claims about released
plugins or existing skill IDs. A cross-plugin workflow is not automatically a
member of every plugin collection merely because it depends on those plugins;
include a workflow only when its association with a collection is explicit.

- **Membership:** derive the default membership from explicit plugin-to-skill
  associations in the shared repository's metadata. Allow maintainers to order
  or curate the members without creating a second maintained copy of the skills.
  Validate missing, duplicate, unauthorized or incompatible entries. Do not
  infer collection membership from a workflow's dependency list alone.
- **Collection record:** identify the collection and plugin by stable IDs;
  include its display name, description, member skill IDs and versions, source
  repository revision, compatibility and license information, and product-page
  link when available. Pin each published collection snapshot to a repository
  revision. A collection version and its members' versions are distinct;
  establish a release/versioning rule before publishing updates.
- **Installation:** where a host or supported tool permits it, offer the whole
  collection or selected members. Also retain individual skill installation.
  Preview the members and prerequisites before installation. Installing a
  collection of skills does not automatically install the underlying plugin,
  activate a license or complete a purchase; guide those steps separately when
  the user selects a workflow that requires them.
- **Updates:** compare member IDs and versions when updating a collection;
  report added, updated, removed and locally modified skills. Never overwrite a
  locally modified or unmanaged skill. Do not silently remove a skill a user
  installed independently. Respect the existing explicit acceptance rule for
  changed plugin requirements and identify which member changed.
- **Distribution:** generate collections and channel-specific packages from
  the same pinned source as their individual skills. A directory may list a
  collection as one package and require all its members to be installed
  together, or may support individual installation. Test and document the
  actual behavior per channel; do not promise separate listings or selective
  installation where the channel does not provide them.
- **Store:** the plugin page can display its skill collection and a list of
  member skills, including each skill's purpose and dependency requirements.
  Use the existing repository index as the source of skill metadata. A
  commercial plugin's purchase and entitlement status must remain separate from
  the availability of its skill collection.

Local collection search and selected-member installation are implemented. Vendor installations require a pinned vendor source revision; unpinned listings remain discoverable but cannot yet be installed through the SDK.

## Skills attached to commercial plugins

Some commercial plugins have skills attached to them. Those skills are real
parts of the plugin's customer experience: they help users set up the plugin,
check its prerequisites and use its supported workflows. Treat the relationship
as first-class in the shared skills repository, the store and each distribution
channel. It is not necessary to make the commercial software open source, give
away a paid entitlement or make every skill in the repository commercial.

- Maintain each attached skill once in its vendor plugin repository, with
  its owner, version, license, compatible SDK/plugin versions and supported
  task paths. Preserve any existing customer-facing plugin package while this
  source arrangement is established; verify actual files and rights before
  moving or replacing anything.
- Record each plugin-to-skill association and, separately, each plugin that a
  workflow path requires. Include the stable store product ID and verified
  product page for each relevant commercial plugin where available. A workflow
  can depend on several plugins; an optional plugin must not block an unrelated
  path.
- Generate any copies shipped with a plugin distribution or an assistant
  directory package from the same pinned skill revision. Those are distribution
  artifacts, not separately maintained skills. Check that the plugin's packaged
  skill, repository version and compatibility evidence agree before publishing.
- A user who enters through the commercial plugin must still receive its
  attached skills through that plugin's documented installation path. A user
  who discovers the skill first can install the skill and be guided through the
  separate SDK and commercial-plugin setup. Test both entry points; a listing or
  skill installation alone does not install the software or grant a license.
- The skill must tell Claude and Codex how to check the required SDK and plugin
  locally, guide installation and activation when supported and authorized,
  recheck, and resume. If the plugin or access is missing, explain which step is
  blocked. Never request license secrets in chat or buy on the user's behalf.
  Continue unrelated open paths where possible.
- Follow each distribution channel's current terms when explaining missing
  entitlement. In particular, the OpenAI directory's limits on promoting or
  initiating digital purchases apply to its distributed package. Its
  informational-link route is distinct from checkout through the store.
  The commercial plugin's own licensing system enforces access.

For the pilot, select at least one actual attached commercial skill and its
plugin in addition to an open skill. Verify the plugin's current distribution,
version, license and compatibility before publishing claims about it. If a
commercial plugin is not yet released or its entitlement flow cannot be tested,
keep the gap explicit and use a fictional fixture only for the control-flow test.

## Proposed architecture

```mermaid
flowchart LR
    G[Community skill repository] --> C[Community index and store]
    P[Vendor plugin repositories and skills] --> V[Validate and generate vendor packages]
    P --> C
    G --> D[skills.sh discovery]
    P --> D
    V --> O[OpenAI directory package]
    V --> A[Claude directory package]
    C -. optional .-> W[Store well-known skill endpoint]
    D --> U[User installs a skill]
    O --> U
    A --> U
    W --> U
    U --> H[Agent loads the skill and checks its own prerequisites]
```

The diagram is the target design. The three directories have different
submission, indexing and update rules. A GitHub commit, built ZIP, submitted
package, platform approval and visible listing are different events and must
not share a single `published` flag.

For directory packaging, start with one collection per plugin, containing one
or more attached skills. Also evaluate individual skill wrappers and
cross-plugin workflow skills as separate publication units where a channel
supports them. A collection wrapper can simplify submission, but users may
have to install its members together and see one shared listing; separate
wrappers can mean more submissions. Every option keeps each skill independent
and maintained once in its GitHub folder. Verify how each host presents,
installs and invokes the skills before making channel-specific promises.

### Store skill publication record

Reuse the skills repository's generated index and its `SKILL.md` metadata as
source of truth. The store should link to skills by their repository ID rather
than maintaining a second editable copy of their metadata. Add only the
store-specific associations and per-channel status that are actually needed.
The implementation must be able to present:

- Immutable store skill ID and exact `SKILL.md` name; display name, task
  description, owner/provider and support contact.
- Authoritative source location, pinned immutable revision and relative skill
  folder; declared resources and release history; content digest and version.
- Skill license and explicit provider-granted rights for each publication
  channel, including source sharing, packaging, updates and withdrawal.
- Per-host compatibility and test evidence; no inferred support from file format.
- SDK and other software dependencies, their versions and installation/check
  guidance, and whether they are required for a particular workflow path.
- A list of plugin relationships, including associations and per-path required
  or optional dependencies. For each relevant commercial plugin, record its
  stable store product ID, product-page URL and verified compatibility. A
  standalone skill needs no plugin link. Skill licenses, each plugin's license
  and user entitlements are separate.
- Plugin skill-collection ID, description, explicitly associated members and
  their versions, ordering, pinned source revision, and collection publication
  status. A cross-plugin workflow is included only through an explicit
  association, not merely because it depends on a plugin.
- Channel selection; packaging version and source revision; submission/listing
  IDs and URLs where actually supplied; lifecycle status, last check, errors and
  retry state. Track each skill and channel separately, even when a wrapper
  includes multiple skills.

Define a collision policy for skill names before publication. Agent skill names
must remain valid for target hosts; avoid overwriting an unrelated skill with the
same name. If a provider opts out or withdraws rights, stop serving new copies
and queue supported removals or updates in each channel. Record channels that
need a manual platform action or have not confirmed removal.

### Distribution and publication flow

1. A contributor adds or updates the actual skill folder in the shared GitHub
   repository, including its metadata, license and any necessary permissions.
2. Validate the skill, its folder, declared files and metadata; confirm that
   local checks and task steps are in `SKILL.md`. Check that any described
   dependency, product link, installation command and version have evidence.
3. Build a reproducible snapshot and channel-specific artifacts. Preserve
   `SKILL.md`, release history and declared supporting files, source provenance
   and license. Keep channel-specific packaging outside the maintained skill.
4. Expose a reviewable preview of exactly what will be distributed, its target
   channels, dependency guidance and version. Apply the provider's selected
   publication settings and the platform's own submission rules; do not
   represent review or approval by an external platform as complete in advance.
5. Submit or update only where the channel actually supports the operation.
   Where a dashboard or review is required, prepare the artifact and track the
   handoff instead of pretending a programmatic submission succeeded.
6. Reconcile external state and URLs. Use durable per-channel jobs with
   idempotent retry, visible failure and version history; a failure in one
   channel must not silently mark the others published.
7. Verify that a user can find, install and use the selected skill, and that
   updates and withdrawal behave as documented for that channel. Installed
   agents may need to refresh or start a new session before discovering it.

Only publish user-approved or provider-authorized material. The store must not
execute an untrusted skill to build an index, expose credentials, store user
license keys in skills, or silently install paid software. External source
fetching must respect pinned revisions, provider ownership and safe URL and
artifact handling. Existing provider-specific license enforcement stays with
that provider's software, not the skill text or listing.

## Channel work

### 1. skills.sh and GitHub-compatible skills

- Use the existing skills repository directly. Start with one real skill in
  `skills/<skill-id>/` whose rights and requirements are sufficiently documented.
- Validate this GitHub repository with the skills CLI's list and install flows
  for Codex and Claude Code. Record the tested CLI version, repository
  revision, selected skill and installed paths. Test the actual result rather
  than assuming that `skills/` layout alone ensures compatibility.
- Provide store links to the canonical skill source and an install instruction
  generated for that source. Keep task-specific checks inside the skill.
- Verify whether and when the skill appears in skills.sh. Its documented
  leaderboard is based on installation telemetry; a GitHub commit is not a
  guarantee of listing, ranking or discovery by every assistant.
- Test updated skill behavior and removal. Record whether the channel uses
  telemetry, and do not fabricate popularity or installation counts.

### 2. OpenAI directory: Codex and ChatGPT

- Generate a valid OpenAI skill distribution wrapper from one or more approved
  skill folders, with appropriate publisher, version, description, license and
  links. Do not require an MCP server for an instruction-only skill.
- Check the current package, desktop-execution, security and review rules for
  each submitted skill. If a future submission needs an MCP server, establish
  the supported first-submission and authentication requirements before
  selecting that package design.
- Build a ZIP and validate it; record automated findings and the review state.
  Submission, platform approval and publication are separate events. Updated
  skills and package metadata require the channel's supported update process.
- **Commercial boundary:** current OpenAI directory guidelines allow users to
  access an existing paid account and link to an informational entitlement page,
  but prohibit selling digital subscriptions through the plugin and linking
  directly to transactional upgrade or checkout pages. Review the actual skill
  instructions and links for this channel; the generic instruction to prompt a
  purchase may require a compliant channel-specific presentation. Preserve the
  canonical task and prerequisite instructions, and record any transformation
  or blocker rather than silently weakening the skill. Recheck current policy
  before submission.
- Verify installation and use in a fresh Codex session; verify any ChatGPT
  claims separately. A public listing is subject to OpenAI review.

### 3. Claude directory and Claude Code

- Generate a valid Claude distribution wrapper containing the selected skill
  folders, attribution, version, documentation and supporting files.
- Prepare a third-party directory submission and record required details,
  artifacts and approval state. Anthropic's official repository directs
  third-party publishers to its directory management process; do not assume a
  GitHub pull request automatically publishes a third-party skill.
- Check current commercial, authentication and distribution terms before
  submitting each skill. Do not assume OpenAI and Anthropic have identical
  purchase or entitlement rules.
- Test discovery, installation, invocation, updates and dependency guidance in
  Claude Code. Record the exact host version and whether installation came from
  the public directory or a separately added custom marketplace.

### Optional: store-hosted skills endpoint

Expose a separate well-known skills index and the actual permitted skill files
for clients that support this discovery convention. Generate the endpoint from
validated, versioned skill snapshots and include the `SKILL.md` and declared
files. Do not reuse `/api/plugin-index` as if it were an installable skills
index. Test the selected convention against current client implementations,
including install, update, cache invalidation, missing files and withdrawal.
An endpoint on the store domain is not a central directory and does not cause
Codex or Claude to discover all store skills automatically.

## Phased implementation

### Local implementation status

The skills repository now generates an additive, revision-pinned collection
index from explicit membership in skill metadata. Both skill and workflow
templates document how to declare membership without conflating it with plugin
dependencies. The SDK source supports searching individual skills and
collections, inspecting a collection, and installing selected members. The
store source provides task and collection search backed by a reviewed snapshot
of one committed skills repository revision.

These are local source changes, not proof of publication or an SDK release. The
store's initial snapshot predates the collection index and reports that index
as unavailable until it can be refreshed from a commit that contains it. The
local community catalog now indexes two experimental vendor collections,
Professional Databricks and Professional Semantics, with two self-contained
skills each maintained in the owning plugin repository. Their updated vendor
files and index entries remain uncommitted and have no published source revision. Local, deterministic Codex
and Claude Code package previews can be built from an explicitly uncommitted
working tree or a pinned commit. A standalone community validation skill also
has independent Codex and Claude Code package previews. They are not submitted or release-ready:
skill licenses and redistribution rights, commercial release availability,
and host compatibility need review. Tests also use labeled synthetic plugin
collections and workflows. Directory submission flows, channel reconciliation,
real commercial entitlement tests, and fresh-host verification in this plan
remain to be completed. Catalog presence does not establish publication
rights, host compatibility, licensing, or successful use.

The two vendor Python wheel configurations now include their own skill folders
as distribution data; installing a wheel does not register those skills with an
assistant. Local wheel builds were inspected to verify the included files. The
assistant ZIPs are separate delivery artifacts and do not install the Python
extension or grant entitlement.

### Phase 0: inventory and pilot skills

- Inventory the actual skill folders already in the shared repository and map
  any relevant store listing to the corresponding skill ID and owner. Vendor
  skills must exist as complete folders in their vendor repository before they
  can be distributed; the community index does not own their files.
- Select real examples for all three arrangements: a standalone skill, plugins
  with one and with multiple associated skills, and a workflow skill using
  one or more plugins. Include a workflow with two plugins in the test matrix
  to exercise the multiple-plugin case. At least one associated plugin should
  be commercial when a real, suitable example is available.
- Record ownership, skill and plugin licenses, versions, dependencies, rights,
  compatibility evidence and the status of each actual installation and
  entitlement path. An unready example remains explicitly blocked; use a
  fictional fixture for control-flow tests and do not present a proposed plugin
  or skill as released.
- Record baseline host versions and an explicit pilot test matrix. Confirm
  whether the store deployment and product index are reachable; do not assume.

**Acceptance:** Each available real pilot points to maintained skill files and
has reviewed rights and per-path dependency records. A commercial skill is
linked to the correct plugin and product page. Coverage includes all three
arrangements, including a two-plugin workflow with real components or an
explicitly labeled fixture. Missing facts block only affected channels or paths.

### Phase 1: repository publishing workflow

- Extend the existing GitHub validation and index workflows to generate
  channel-specific artifacts from each owning repository at a pinned commit.
  Reuse the current metadata and generated index; do not introduce separately
  maintained copies of a vendor's skills.
- Implement validated pinned snapshots, provenance, resource and metadata
  checks, and a reproducible preview. Preserve existing product and entitlement
  data; do not include provider credentials in public artifacts. The store may
  add links and channel-status records later; it is not a prerequisite for
  publishing from the repository.
- Add focused tests for missing files, unknown licenses, duplicate names,
  provider rights, malformed sources, unsupported dependencies, status changes,
  withdrawal, multi-provider ownership and attempts to publish a listing with no
  actual skill. Test plugin collections with one and with multiple independent
  skills and a workflow with multiple plugins, including per-path requirements and explicit
  collection membership. Ensure the old catalog API remains compatible.

**Acceptance:** A repository contributor can prepare individual skills and a
plugin collection for selected channels; a private or nonconsented skill is not
published. Every preview maps to existing skill folders and a recorded Git
revision. An individual skill remains usable without installing its collection.

### Phase 2: skills.sh-compatible discovery

- Use the existing public GitHub repository as the skill source; provide an
  install command for the selected skill and, optionally, a store link.
- Exercise list, install, use and update in clean environments, including one
  supported Codex and one supported Claude Code host where available.
- Record whether skills.sh actually discovers or lists the pilot. Its listing is
  an observed external result, not a condition the store can force.

**Acceptance:** A user can find and install the pilot from the designated source
without the SDK's unreleased skill-installer feature. Tests prove the installed
skill matches the selected snapshot and loads in each claimed host.

### Phase 3: OpenAI and Claude directory packages

- Generate platform-specific wrappers and reviewable ZIPs from the same pilot
  snapshot; run format and rights checks and prepare required review material.
- Submit through each platform's supported process when authorized and track
  draft, submitted, in-review, approved, published, rejected and withdrawn
  states separately. Support channels without an automated submission API.
- Validate the OpenAI commercial boundary and the current Claude rules.
- Verify the live directory listing and a fresh-host installation only after
  platform approval. Record external review delays and failures transparently.

**Acceptance:** For each platform, the artifact contains the same intended skill
and has verifiable source/version and compatible instructions. A channel is
marked published only after its real listing is confirmed; approval is not
assumed. An unavailable platform does not block the others.

### Phase 4: updates, discovery endpoints and operations

- Implement scheduled or event-driven reconciliation, idempotent retry and
  provider-visible status and failure reporting. Test source updates, manual
  platform review, depublication and right withdrawal.
- Optionally implement the store-hosted well-known skills endpoint after the
  first three channels' pilot paths are proven.
- Report aggregate discovery, referral, install and successful-use measures only
  where the platform provides them and users' privacy choices permit. Explain
  gaps, telemetry opt-outs and overlap: do not add channel counts and call them
  unique users. Assess the majority-audience hypothesis using evidence.

**Acceptance:** The team can tell which exact skill version is available in
which channel, detect a failed or pending update, and see whether a withdrawal
has actually propagated. No unsupported audience or entitlement claim is shown.

## End-to-end test scenarios

For each claimed host and channel, record actual versions, source revision,
commands, results and remaining limits:

1. Find and install an open skill, start or refresh the host, and complete its
   intended task with no unrelated plugin or purchase prompt.
2. Invoke a skill with a missing SDK; follow the skill's own local checks and
   authorized installation guidance in an isolated environment, then continue.
3. Invoke a skill attached to a commercial plugin through both entry points:
   a skill installed from a directory, and the plugin's own documented
   installation path. Test a missing plugin, no entitlement, an existing
   entitlement and unknown entitlement using safe test fixtures. Verify that
   the attached skill is shipped and discovered, the correct product is linked,
   the test plugin enforces its simulated entitlement, channel rules are
   followed, secrets are not requested, and a purchase is never performed
   automatically. Verify real plugin enforcement separately when a supported
   released plugin and authorized test entitlement are available.
4. Exercise an optional dependency and verify that an unrelated path can
   continue when that dependency is missing.
5. Exercise a protected discovery directory: request the host's normal approval
   for the specific installation; if denied, clearly report the blocker. Do not
   bypass the host sandbox or claim that a copy outside a discovery directory is
   installed. Verify discovery in a fresh session where required.
6. Test an invalid or absent store ID, stale product link, unreachable index,
   ambiguous license, modified local skill and an unsupported host. Report
   unknown or blocked states without guessing; do not overwrite local edits.
7. Discover plugin collections with one member and with multiple members.
   Inspect their individual members and install two independently invocable
   skills together where supported. Also install a
   single member separately. Verify both refer to the correct plugin, no plugin
   license or purchase is implicitly granted, and updating one member does not
   overwrite the other or change the plugin's license state. Exercise additions,
   removals, a locally edited member and a cross-plugin workflow that is not an
   explicit member.
8. Run a workflow skill with at least two plugin dependencies. Exercise all
   installed, one missing, a missing optional plugin, two separate commercial
   entitlements and an unavailable store link. Verify per-step and per-path
   blockers, independent progress and the final outcome. Repeat with a
   one-plugin workflow; do not require multiple plugins when one is sufficient.
9. Update the skill in its authoritative source and exercise each channel's
   real supported update and withdrawal flow. Confirm whether a new submission,
   external review, user action or host restart is needed.

Use synthetic data and isolated environments. A mocked commercial plugin proves
only the guidance and control flow, not payment, vendor entitlement or live
platform compatibility. Run real vendor flows only with authorized test
accounts, released compatible components and consent.

## Decisions to make during the pilot

- Which real skill and provider should be first, and may the complete skill
  folder be redistributed publicly through each channel?
- Should the store only display repository skills and publication status, or
  additionally serve generated immutable snapshots? GitHub remains the single
  maintained source either way.
- For each channel, can the default plugin skill collection and individual
  members be separately listed or installed? Record platform limits and choose
  the appropriate generated package without changing the maintained skills.
- What provider UI and operational roles are needed for opt-in, status review,
  updates and withdrawal? Avoid assuming a channel exposes an API.
- What evidence is required to label an assistant supported, or a dependency
  compatible? Where is evidence stored and who owns its renewal?
- Which aggregate metrics can each channel actually provide without tracking
  individuals or counting the same user several times?

## References

External documentation checked 19 December 2026; recheck platform requirements
before implementing or submitting:

- [Agent Skills specification](https://agentskills.io/specification)
- [Skills CLI commands and agent targets](https://github.com/vercel-labs/skills/blob/main/docs/commands.md)
- [Skills.sh FAQ and listing behavior](https://www.skills.sh/docs/faq)
- [Vercel well-known skills handler](https://github.com/vercel-labs/skills-handler)
- [OpenAI plugin submission](https://developers.openai.com/plugins/deploy/submission)
- [OpenAI plugin guidelines, including commerce](https://developers.openai.com/plugins/plugin-guidelines)
- [Anthropic official plugin directory and third-party submission](https://github.com/anthropics/claude-plugins-official)
- [Claude Code custom plugin marketplaces](https://code.claude.com/docs/en/plugin-marketplaces)
- [Codex skill discovery and distribution](https://learn.chatgpt.com/docs/build-skills)
