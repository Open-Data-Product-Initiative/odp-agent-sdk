# LLM Generation

The SDK can use a configured LLM provider to turn plain source documents into
standards-ready ODPC fragments and ODPG graph YAML. The default provider is
local Ollama with Qwen 2.5, but the same generation workflow also supports
local OpenAI-compatible servers such as LM Studio, vLLM, NVIDIA NIM, llama.cpp
server, LocalAI, text-generation-webui, and other compatible local runtimes. It
can also run GGUF models in-process through optional embedded llama.cpp
support, without depending on a separate local LLM server. Through these local
runtimes, the SDK can run locally hosted models such as Llama, DeepSeek, Qwen,
Mistral, Mixtral, Phi, Gemma, Code Llama, StarCoder, Yi, Command R, Falcon,
Granite, Nemotron, Vicuna, WizardLM, and other compatible models.

Online providers can also be selected through the generation config, including
OpenAI-compatible providers such as Together AI, Cerebras, SambaNova, Mistral,
Gemini, xAI, Z.ai, and Sakana Fugu, plus Claude through the Anthropic Messages
API. This workflow stops before catalog
publishing: it produces source-backed fragment files and a graph file that can
be validated, inspected, and used by the existing ODPC/ODPG helpers.

For a step-by-step embedded llama.cpp setup, see the
[embedded llama.cpp guide](llama-cpp.md). For a local NVIDIA NIM container
workflow, see the [NVIDIA NIM guide](nvidia-nim.md). For hosted GLM generation,
see the [Z.ai GLM guide](zai-glm.md). For opinionated guidance on which local
or hosted model to use for each SDK workflow, see the
[LLM selection guide](llm-selection-guide.md).

## LLM Setup

Default local generation requires Ollama running locally and Qwen 2.5
available:

```bash
ollama pull qwen2.5
ollama list
```

The default provider is `ollama` and the default model is `qwen2.5`. External
providers can be selected with a generation config file. OpenAI generation
requires `OPENAI_API_KEY` in the environment; the SDK stores only the
environment variable name in config.

The bundled config also includes local provider presets. Pull an Ollama model,
then select the matching preset:

```bash
ollama pull gemma3n:e4b
ollama pull qwen2.5:7b
ollama pull qwen3:8b
ollama pull llama3.1:8b
ollama pull mistral:7b
ollama pull phi4-mini

open-data-products generate \
  --config my-generation.config.yaml \
  --provider ollama-gemma3n \
  --input source_docs/signals/ \
  --kind signal \
  --output generated/ \
  --json
```

The larger local presets are available when the machine can tolerate slower
runs: `ollama-qwen25-14b`, `ollama-qwen3-14b`,
`ollama-deepseek14b`, and `ollama-large-q4`.

For LM Studio, NVIDIA NIM, and similar local servers, use a provider entry with
`type: openai-chat` and set the model to the name loaded in that server. The
bundled config includes `lmstudio-gemma4-e4b` and `lmstudio-gemma4-12b`
presets for local Gemma 4 models, plus `nvidia-nim` for NIM LLM containers on
`http://localhost:8000/v1`. See the [NVIDIA NIM guide](nvidia-nim.md) for the
container startup and readiness checks.

```bash
open-data-products generate \
  --config my-generation.config.yaml \
  --provider lmstudio-gemma4-e4b \
  --input source_docs/signals/ \
  --kind signal \
  --output generated/ \
  --json

open-data-products generate \
  --config my-generation.config.yaml \
  --provider nvidia-nim \
  --model meta/llama-3.1-8b-instruct \
  --input source_docs/signals/ \
  --kind signal \
  --output generated/ \
  --json
```

For direct embedded llama.cpp support, install the optional extra and point a
`llama-cpp` provider at a local GGUF model file. See the
[embedded llama.cpp guide](llama-cpp.md) for the full workflow.

```bash
pip install "open-data-products[llama-cpp]"
```

```yaml
providers:
  llamacpp-embedded:
    type: llama-cpp
    model: local-gguf
    modelPath: models/qwen2.5-7b-instruct-q4_k_m.gguf
    contextWindow: 8192
    gpuLayers: -1
```

Then select that provider like any other generation runtime:

```bash
open-data-products generate \
  --config my-generation.config.yaml \
  --provider llamacpp-embedded \
  --input source_docs/signals/ \
  --kind signal \
  --output generated/ \
  --json
```

Use `type: openai-chat` when llama.cpp is running as a separate server with a
`/v1/chat/completions` endpoint. Use `type: llama-cpp` when the SDK should load
the GGUF file directly in the Python process.

For a direct provider-by-model comparison across hosted and local runtimes, see
the [provider and model matrix](provider-model-matrix.md).

## Folder Layout

Generation assets live together under `open_data_products/generation/`:

```text
open_data_products/generation/
  data/prompts/        # editable prompt templates
  source_docs/         # prompt source files and optional compact context sidecars
  fragments/           # generated ODPC fragments, ODPG graph, HTML explorer
```

When installed from PyPI, bundled prompt templates are package data. Copy them
to a project-owned folder before editing:

```bash
open-data-products config generation --copy-prompts-to prompts/
```

The `source_docs/` folder is generic. Replace the bundled sample files with
source documents for any domain. The generator reads `.md` and `.txt` files. It
can also include YAML catalog or graph context when the YAML file has a sibling
`.gcf` or `.toon` sidecar; in that case the compact sidecar text is inlined into
the prompt instead of the full YAML body.

Filenames are included in prompts as source boundaries, for example:

```text
--- Source file: turnaround-delay-signal.txt ---
```

The SDK does not route files by filename. The `--kind` option selects the
artifact prompt to run. Descriptive filenames still help the model infer intent,
so prefer names like `*-product.md`, `*-signal.txt`, `*-use-case.md`, and
`*-objective.txt`.

For folder generation, keep each artifact type in its own input folder, such as
`source_docs/products/`, `source_docs/use_cases/`, `source_docs/objectives/`,
and `source_docs/signals/`. This prevents a selected prompt like `--kind signal`
from processing product or use-case prose.

## Generate One Artifact

Use `--kind` when one source file should produce one selected artifact type:

```bash
open-data-products generate \
  --input open_data_products/generation/source_docs/turnaround-delay-signal.txt \
  --kind signal \
  --output open_data_products/generation/fragments/ \
  --model qwen2.5 \
  --json
```

Supported `--kind` values are:

- `product-reference`
- `odps-product`
- `use-case`
- `objective`
- `signal`
- `graph`

Single-artifact generation writes one YAML artifact to the output folder. For
fragment kinds, the final filename comes from the generated object id, not from
the source filename.

## Generate From A Folder

Use an explicit `--kind` value when generating from a type-specific source
folder:

```bash
open-data-products generate \
  --input source_docs/products/ \
  --kind product-reference \
  --output open_data_products/generation/fragments/ \
  --model qwen2.5 \
  --json
```

For selected-kind folder generation, each `.md`, `.txt`, or sidecar-backed YAML
source document is processed separately with the selected prompt. Put only
matching source files in that folder. The output folder contains one or more
matching artifacts, depending on what the model can extract:

- `productReference:` files such as `product_reference_<id>.yaml`
- `OpenDataProduct` files such as `odps_product_<id>.yaml`
- `useCase:` files such as `use_case_<id>.yaml`
- `businessObjective:` files such as `business_objective_<id>.yaml`
- `signal:` files such as `signal_<id>.yaml`
- `Graph` files such as `odpg_graph.yaml`

Use `--kind product-reference` for ODPC catalog references and
`--kind odps-product` for full ODPS product YAML documents.

For `--kind odps-product`, the default `--profile minimal` writes only the
mandatory ODPS product shell: `schema`, `version`, and
`product.details.en.productID`, `name`, `visibility`, `status`, and `type`.
The SDK strips optional ODPS structures from the minimal model response before
validation and writing. Use `--profile complete-draft` or
`--include-components` when you want optional components such as `SLA`,
`dataQuality`, `pricingPlans`, `license`, `dataAccess`, `dataHolder`,
`contract`, `paymentGateways`, or `productStrategy`.

For all ODPS product profiles, generated YAML is normalized and pruned against
the bundled ODPS schema before it is written. Unsupported root, product, and
detail fields are removed deterministically instead of being accepted as model
output.

## Provider Configuration

Use a generation config file when you want to select a provider, model, input
folder, and output folder together. When installed from PyPI, treat the bundled
config as a template inside the package, not as the file to edit. Copy it to a
project-owned path first. The `my-generation.config.yaml` name is only an
example for your copied file. You can also pass a folder path, such as
`--copy-to config/`, and missing folders are created automatically:

```bash
open-data-products config generation --copy-to my-generation.config.yaml
open-data-products config generation --copy-prompts-to prompts/
```

Then inspect or edit `my-generation.config.yaml`, validate it, and pass it
explicitly:

```bash
open-data-products config generation --config my-generation.config.yaml --print
open-data-products config generation --config my-generation.config.yaml --check
open-data-products generate --config my-generation.config.yaml --prompts prompts/ --kind signal --json
```

The config check verifies required provider/model settings, catches common key
typos such as `base_url`, rejects secret-looking values, and confirms configured
input and prompt paths exist before generation runs.

To use another provider already defined in the config, override only the
provider:

```bash
open-data-products generate \
  --config my-generation.config.yaml \
  --prompts prompts/ \
  --provider groq \
  --kind signal \
  --json

open-data-products generate \
  --config my-generation.config.yaml \
  --prompts prompts/ \
  --provider together \
  --model meta-llama/Llama-3.3-70B-Instruct-Turbo \
  --kind signal \
  --json

open-data-products generate \
  --config my-generation.config.yaml \
  --prompts prompts/ \
  --provider cerebras \
  --model gpt-oss-120b \
  --kind signal \
  --json

open-data-products generate \
  --config my-generation.config.yaml \
  --prompts prompts/ \
  --provider sambanova \
  --model Meta-Llama-3.3-70B-Instruct \
  --kind signal \
  --json

open-data-products generate \
  --config my-generation.config.yaml \
  --prompts prompts/ \
  --provider mistral \
  --model mistral-large-latest \
  --kind signal \
  --json

open-data-products generate \
  --config my-generation.config.yaml \
  --prompts prompts/ \
  --provider gemini \
  --model gemini-3.5-flash \
  --kind signal \
  --json

open-data-products generate \
  --config my-generation.config.yaml \
  --prompts prompts/ \
  --provider xai \
  --model grok-4.3 \
  --kind signal \
  --json

open-data-products generate \
  --config my-generation.config.yaml \
  --prompts prompts/ \
  --provider zai \
  --model glm-5.2 \
  --kind signal \
  --json

open-data-products generate \
  --config my-generation.config.yaml \
  --prompts prompts/ \
  --provider sakana-fugu \
  --model fugu-ultra \
  --kind signal \
  --json
```

CLI flags are for temporary overrides. Use them when testing a different model,
input, or output without editing the config:

```bash
open-data-products generate \
  --config my-generation.config.yaml \
  --prompts prompts/ \
  --provider openai \
  --model gpt-4.1-mini \
  --input source_docs/signals/ \
  --kind signal \
  --output fragments/ \
  --json
```

Example config:

```yaml
provider: ollama
model: qwen2.5
input: open_data_products/generation/source_docs/
output: open_data_products/generation/fragments/
# Optional project-owned prompt template folder.
# prompts: prompts/

providers:
  ollama:
    type: ollama
    model: qwen2.5
    baseUrl: http://localhost:11434

  # Local Ollama model presets. Select one with `--provider <name>` after
  # pulling the matching model with Ollama.
  ollama-gemma3n:
    type: ollama
    model: gemma3n:e4b
    baseUrl: http://localhost:11434

  ollama-qwen25:
    type: ollama
    model: qwen2.5:7b
    baseUrl: http://localhost:11434

  ollama-qwen3:
    type: ollama
    model: qwen3:8b
    baseUrl: http://localhost:11434

  ollama-llama:
    type: ollama
    model: llama3.1:8b
    baseUrl: http://localhost:11434

  ollama-mistral:
    type: ollama
    model: mistral:7b
    baseUrl: http://localhost:11434

  ollama-phi:
    type: ollama
    model: phi4-mini
    baseUrl: http://localhost:11434

  # Larger local presets that can be slower on laptop-class machines.
  ollama-qwen25-14b:
    type: ollama
    model: qwen2.5:14b
    baseUrl: http://localhost:11434

  ollama-qwen3-14b:
    type: ollama
    model: qwen3:14b
    baseUrl: http://localhost:11434

  ollama-deepseek14b:
    type: ollama
    model: deepseek-r1:14b
    baseUrl: http://localhost:11434

  ollama-large-q4:
    type: ollama
    model: qwen3:32b
    baseUrl: http://localhost:11434

  # Local OpenAI-compatible chat servers such as LM Studio, vLLM, NVIDIA NIM,
  # llama.cpp server, LocalAI, and text-generation-webui usually expose
  # /v1/chat/completions. Replace `model` with the model name loaded in that
  # server, such as Llama, DeepSeek, Qwen, Mistral, Mixtral, Phi, Gemma,
  # Code Llama, StarCoder, Yi, Command R, Falcon, Granite, Nemotron, Vicuna,
  # or WizardLM.
  lmstudio:
    type: openai-chat
    model: local-model
    baseUrl: http://localhost:1234/v1

  lmstudio-gemma4-e4b:
    type: openai-chat
    model: google/gemma-4-e4b
    baseUrl: http://localhost:1234/v1

  lmstudio-gemma4-12b:
    type: openai-chat
    model: google/gemma-4-12b
    baseUrl: http://localhost:1234/v1

  vllm:
    type: openai-chat
    model: local-model
    baseUrl: http://localhost:8000/v1

  nvidia-nim:
    type: openai-chat
    model: local-model
    baseUrl: http://localhost:8000/v1

  # Embedded llama.cpp support loads a local GGUF model directly in-process.
  # Install first with: pip install "open-data-products[llama-cpp]"
  llamacpp-embedded:
    type: llama-cpp
    model: local-gguf
    modelPath: models/qwen2.5-7b-instruct-q4_k_m.gguf
    contextWindow: 8192
    gpuLayers: -1

  openai:
    type: openai
    model: gpt-4.1-mini
    baseUrl: https://api.openai.com/v1
    apiKeyEnv: OPENAI_API_KEY

  # OpenAI-compatible Responses API providers. Select one with
  # `--provider openrouter` or `--provider groq`, and choose a model supported
  # by that provider.
  openrouter:
    type: openai
    model: openai/gpt-4.1-mini
    baseUrl: https://openrouter.ai/api/v1
    apiKeyEnv: OPENROUTER_API_KEY

  groq:
    type: openai
    model: openai/gpt-oss-120b
    baseUrl: https://api.groq.com/openai/v1
    apiKeyEnv: GROQ_API_KEY

  sakana-fugu:
    type: openai
    model: fugu
    baseUrl: https://api.sakana.ai/v1
    apiKeyEnv: SAKANA_API_KEY

  together:
    type: openai-chat
    model: meta-llama/Llama-3.3-70B-Instruct-Turbo
    baseUrl: https://api.together.ai/v1
    apiKeyEnv: TOGETHER_API_KEY

  cerebras:
    type: openai-chat
    model: gpt-oss-120b
    baseUrl: https://api.cerebras.ai/v1
    apiKeyEnv: CEREBRAS_API_KEY

  sambanova:
    type: openai-chat
    model: Meta-Llama-3.3-70B-Instruct
    baseUrl: https://api.sambanova.ai/v1
    apiKeyEnv: SAMBANOVA_API_KEY

  mistral:
    type: openai-chat
    model: mistral-large-latest
    baseUrl: https://api.mistral.ai/v1
    apiKeyEnv: MISTRAL_API_KEY

  gemini:
    type: openai-chat
    model: gemini-3.5-flash
    baseUrl: https://generativelanguage.googleapis.com/v1beta/openai
    apiKeyEnv: GEMINI_API_KEY

  xai:
    type: openai-chat
    model: grok-4.3
    baseUrl: https://api.x.ai/v1
    apiKeyEnv: XAI_API_KEY

  zai:
    type: openai-chat
    model: glm-5.2
    baseUrl: https://api.z.ai/api/paas/v4
    apiKeyEnv: ZAI_API_KEY

  # Anthropic Claude uses its own Messages API client.
  claude:
    type: anthropic
    model: claude-sonnet-4-5
    baseUrl: https://api.anthropic.com/v1
    apiKeyEnv: ANTHROPIC_API_KEY
    version: "2023-06-01"
    maxTokens: 8192

  # Providers with different auth or request formats should get a dedicated
  # SDK client before being enabled here, for example Azure OpenAI, Google
  # Gemini, Mistral, Cohere, and Bedrock.
```

The config file is safe to commit when it only references secret environment
variable names. Do not store API keys in YAML. Set the required provider key in
the environment before running generation:

```bash
export OPENAI_API_KEY="..."
open-data-products generate --config my-generation.config.yaml --kind signal --json
```

The SDK never prints API key values in JSON output or error messages. If a
required secret env var is missing, generation fails before sending a request.
OpenAI HTTPS requests use the package `certifi` CA bundle, which avoids local
Python certificate-store issues without disabling TLS verification.

Provider entries with `type: openai` use the OpenAI Responses request shape,
Bearer token authentication, and `baseUrl + /responses`. That supports OpenAI
and providers that expose a compatible Responses API endpoint, such as
OpenRouter, Groq, and Sakana Fugu.

Provider entries with `type: openai-chat` use the Chat Completions request
shape, `baseUrl + /chat/completions`. Hosted providers such as Together AI,
Cerebras, SambaNova, Mistral, Gemini, xAI, and Z.ai use this profile when they
expose OpenAI-compatible chat completions with Bearer token authentication. Use
this profile for local
OpenAI-compatible servers such as LM Studio, vLLM, llama.cpp server, and
NVIDIA NIM. They can also work with other local runtimes that expose compatible
chat completions endpoints, such as LocalAI and text-generation-webui. Model
names are not fixed by the SDK; set `model` to whatever the selected server
exposes, or override it for one run with `--model`. Common local model families
include Llama, DeepSeek, Qwen, Mistral, Mixtral, Phi, Gemma, Code Llama,
StarCoder, Yi, Command R, Falcon, Granite, Nemotron, Vicuna, and WizardLM.

Provider entries with `type: llama-cpp` use optional in-process
`llama-cpp-python` bindings and load a GGUF model from `modelPath`. Use this
profile when you want direct llama.cpp inference without starting Ollama, LM
Studio, vLLM, or a llama.cpp server. Install it with
`pip install "open-data-products[llama-cpp]"` before selecting the provider.
The `contextWindow` and `gpuLayers` settings map to the llama.cpp context size
and GPU offload layer count.

Provider entries with `type: anthropic` use the Anthropic Messages API request
shape, `x-api-key` authentication, `anthropic-version`, and
`baseUrl + /messages`. Use this profile for Claude models. Providers with
different auth headers or request formats should be added as dedicated clients
instead of forced into an existing profile.

Smoke tests have produced valid ODPC signal fragments with OpenAI
`gpt-4.1-mini` and Groq `openai/gpt-oss-120b`. Provider availability, model
permissions, and output quality still depend on the account, model, and source
documents used at runtime.

To smoke-test OpenAI with one small source file while overriding config paths:

```bash
export OPENAI_API_KEY="..."
open-data-products generate \
  --config my-generation.config.yaml \
  --provider openai \
  --model gpt-4.1-mini \
  --input open_data_products/generation/source_docs/baggage-belt-congestion-signal.txt \
  --kind signal \
  --output /tmp/odp-openai-test \
  --json
```

For the planned SDK workflow recipe layer above provider presets, see
[`sdk-workflow-profiles-plan.md`](../planning/sdk-workflow-profiles-plan.md).

## Validate And Build From Generated Fragments

Validate the graph:

```bash
open-data-products validate open_data_products/generation/fragments/odpg_graph.yaml --json
```

Build an ODPC catalog from generated fragments:

```bash
open-data-products odpc-build open_data_products/generation/fragments/ \
  --output catalog.yaml \
  --json
```

Build YAML and standalone HTML together:

```bash
open-data-products odpc-build open_data_products/generation/fragments/ \
  --output catalog.yaml \
  --html catalog.html \
  --json
```

Generate an ODPG graph explorer HTML page:

```bash
open-data-products odpg-generate open_data_products/generation/fragments/odpg_graph.yaml \
  --output open_data_products/generation/fragments/graph_explorer.html \
  --json
```

## Prompts

Prompt templates are plain Markdown files under
`open_data_products/generation/data/prompts/`:

- `system.md`
- `odps_data_product_fragment.md`
- `odps_product_facts.md`
- `odps_product_merge_facts.md`
- `odps_product_minimal_yaml.md`
- `odps_product_component_draft.md`
- `odps_product_assemble_yaml.md`
- `odps_product_repair_yaml.md`
- `odpc_use_case_fragment.md`
- `odpc_objective_fragment.md`
- `odpc_signal_fragment.md`
- `odpg_graph_yaml.md`

`--kind odps-product` uses a multi-call prompt pipeline: extract facts,
optionally chunk and merge facts for long sources with `--max-source-chars`,
generate minimal ODPS YAML, enforce the mandatory-only minimal product shape,
optionally draft requested components, assemble the final document, validate
locally, and repair once when validation fails.
Contributor-facing implementation notes for this pipeline live in
[`generation-development.md`](../development/generation.md).

Use Python helpers to inspect or render prompts:

```python
from open_data_products import (
    list_generation_prompts,
    load_generation_prompt,
    render_generation_prompt,
)

print(list_generation_prompts())
print(load_generation_prompt("odpc_signal_fragment.md"))
print(render_generation_prompt(
    "odpc_signal_fragment.md",
    "open_data_products/generation/source_docs",
))
```

The same prompt files are also listed through bundled resources:

```bash
open-data-products resources --id generation.prompt.system --json
open-data-products resources --json
```
## ODCS wrapper enrichment

The deterministic `product wrap-contract` workflow does not require an LLM.
Pass `--enrich --config generation.config.yaml` when you want the existing
generation provider to apply a review-required business-language description and
discovery tags. Add `--full-draft` to fill the wider, schema-native ODPS product
details in the validated draft. See [Data Contract workflows](data-contracts.md)
for the source and output contract.

## Customer data and model destinations

The configured HTTP model receives the prompt, including selected source text. Portfolio email and phone masking can still leave names, file identifiers and identifying narrative. An assistant host may retain its own copy of tool results. For an unattended deployment, set the allowed origins in the service environment, for example:

```sh
export ODPS_ALLOWED_MODEL_ORIGINS='http://localhost:11434,https://model.example.org'
```

The built-in Ollama, OpenAI Responses, OpenAI-compatible chat and Anthropic HTTP clients compare the scheme, hostname and port before contacting the model. An empty setting blocks all of those HTTP calls. An unset setting uses the selected provider configuration. An in-process model requires no HTTP origin. Configure vocabulary servers, connectors, custom model clients and agent hosts separately.

Validation activity logs omit the input document path. Set `OPEN_DATA_PRODUCTS_ACTIVITY_LOG=0` to disable SDK activity logging. Review generated artifacts, local caches, assistant histories and backup copies under your workspace retention policy. Restrict support exports to the fields needed to investigate the issue.
