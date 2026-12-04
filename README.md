# HWC marketing document translation

Translate one DOCX, PPTX, XLSX, or PDF into up to ten target languages. The default engine is Azure Translator. The optional LLM engine translates extracted text through a pinned Microsoft Foundry prompt agent, or a direct model deployment when no agent is configured. There is no automated quality gate.

```text
Client → Entra-protected API → Durable Functions
  → precheck → prepare → translate per target → reconstruct → report → notify
  → <language>/<original-file-name>, report.json
```

Default `SUPPORTED_LANGUAGES`: `en,fr,de,es,it,pt,pt-PT,nl,pl,sv,da,nb,fi`. Change the comma-separated list in `.env` for local runs or the Function App setting for Azure. Codes must be in the [Latin-script allowlist](./src/services/languages.py).

## Local showcase

1. Install Python 3.11 and Azure CLI. Sign in with `az login` using an identity authorized on the Translator and Document Intelligence resources.
2. Run `py -3.11 -m venv .venv` and `.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt`.
3. Copy `.env.sample` to `.env`. Set `PYTHON_EXECUTABLE` to the virtual environment's Python and fill in the service endpoints. Leave Foundry settings blank if unused.
4. Generate the fictional Office documents with `.\.venv\Scripts\python.exe samples\generate_local_samples.py`.
5. Run `.\scripts\run-showcase.ps1`, open `http://localhost:8765`, upload a file, and select the target languages. The showcase runs locally without Durable Functions; it waits for the translation request to finish.

## Configuration and Azure setup

| Settings | Purpose |
|---|---|
| `TRANSLATOR_ENDPOINT`, `DOCINTEL_ENDPOINT` | Translator and PDF extraction |
| `SUPPORTED_LANGUAGES` | Enabled source and target codes |
| `FOUNDRY_MODEL_ENDPOINT`, `TRANSLATION_MODEL_NAME`, `TRANSLATION_REASONING_EFFORT` | Optional Responses deployment |
| `FOUNDRY_PROJECT_ENDPOINT`, `TRANSLATION_AGENT_NAME`, `TRANSLATION_AGENT_VERSION` | Optional pinned prompt agent; set all three to use Agent Service instead of the model endpoint |
| `GLOSSARY_MODE`, `GLOSSARY_PATH` | Static terminology or disabled |
| `TRANSLATOR_CHARACTER_RATE`, `LLM_INPUT_RATE`, `LLM_OUTPUT_RATE` | Optional USD rates per million units |
| `API_CLIENT_ID`, `API_ALLOWED_AUDIENCE`, `SHAREPOINT_HOSTS` | API audience and approved URL download hosts |
| `MAX_BASE64_MB`, `MAX_MULTIPART_MB`, `MAX_DOCUMENT_MB` | Intake size limits |
| `SLIDE_RENDER_URL`, `SLIDE_RENDER_SCOPE` | Optional remote rendering and token audience |

The deployment entry point is `azd up`. Before running it, register the API in Entra as described in the [Copilot Studio guide](./docs/copilot-studio-setup.md), select your subscription and region, and set `API_CLIENT_ID` and `API_ALLOWED_AUDIENCE` in the azd environment. Foundry is off by default; enabling it also requires a supported model, version and SKU. After deployment, smoke-test user authentication and both translation directions before enabling customer traffic. No live deployment was validated for this release.

Reports contain available usage and timings by target, plus output paths. Translator usage is measured in characters; model usage is measured in input and output tokens. Rates are optional: leave them blank for unknown estimates. These estimates are not Azure invoices and exclude infrastructure and extraction charges.

## Foundry translation agent

Select the `llm` engine and set the three agent settings above to invoke an existing, pinned agent version using the project Responses API. `TRANSLATION_MODEL_NAME` remains required for deployment metadata and publishing; keep it consistent with the agent's model deployment. Partial agent configuration fails explicitly, and agent errors never fall back to a direct model or Translator. Leave all three agent settings blank to retain direct-model mode.

The reproducible [agent definition](./src/agents/translation.py) uses the existing [translation instructions](./src/prompts/contextual_translation.md) and [strict output schema](./src/schemas/contextual_translation.schema.json), with no tools. The pinned agent owns its model, instructions, schema, and reasoning effort; the API does not permit instruction overrides. Publish and pin a new version after changing those settings or source files. Each batch is independent, requests `store=False`, and does not create a conversation. Usage reports include the agent name and pinned version.

To publish a new version from this source, sign in with `az login`, then run in PowerShell:

```powershell
Get-Content .env | ForEach-Object {
    if ($_ -match '^([A-Z][A-Z0-9_]*)=(.*)$') { Set-Item "env:$($Matches[1])" $Matches[2] }
}
$env:PYTHONPATH = "$(Get-Location);$(Join-Path (Get-Location) 'src')"
.\.venv\Scripts\python.exe -m scripts.publish_translation_agent
```

Publishing creates a new immutable version; it does not change `.env` or switch running deployments. Set `TRANSLATION_AGENT_VERSION` to the returned version when ready. Runtime never creates or updates agents.

For Azure Functions, set the agent settings and `TRANSLATION_MODEL_NAME` in the azd environment before provisioning; the infrastructure forwards them to the Function App. When reusing an existing project, grant the Function App managed identity the Foundry User role on that project separately. `DEPLOY_LLM_ENGINE` controls creation of a new model resource, not invocation of an existing agent. Agent Service retention policies also apply; `store=False` is not a guarantee of zero service-side retention.

## Limitations

- Phase 1 is Latin-script only. `ja`, `ko`, `zh-Hans`, `ar`, and other out-of-scope codes require a later phase.
- Text baked into images is not translated. No replacement boxes are added over pictures. Verify logos and images on representative outputs.
- Branded layouts need a human visual check. Longer text can overflow or wrap differently.
- PDF is reconstructed, not pixel-perfect. The Translator glossary is not applied on the PDF OCR path.
- Large batches may hit SharePoint write throttling. Retry writes independently and honor backoff.
- The HTTP result endpoint streams single files and streamed ZIP bundles. Verify network/proxy streaming behavior separately against the deployed host.

See [architecture](./docs/architecture.md), [glossary format](./docs/glossary-format.md), and [reconstruction and logos](./docs/reconstruction-and-logos.md).
