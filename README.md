# Extractor

Extractor reads SEC filing exhibits, extracts key security fields, verifies the
results when an LLM is configured, and writes reviewable output files.

![Extractor workbench snapshot](assets/workbench_snapshot.png)

Run speed depends heavily on the configured LLM provider and model. Network
requests are usually only part of the runtime; model reasoning and response time
can dominate total extraction time.

## Contents

- [Getting Started](#getting-started)
- [LLM Setup](#llm-setup)
- [Using The App](#using-the-app)
- [Command Line](#command-line)
- [Inputs And Outputs](#inputs-and-outputs)
- [Configuration](#configuration)
- [Project Structure](#project-structure)
- [Troubleshooting](#troubleshooting)
- [Development](#development)
- [Possible Improvements](#possible-improvements)

## Getting Started

### Install

Open a terminal in the project folder and install the required packages:

```powershell
python -m pip install -r requirements.txt
```

### Start The App

```powershell
python -m extractor --app
```

The app can run without an LLM, but files that require model-backed review will
go to **MANUAL REVIEW**. To configure an LLM now, see [LLM Setup](#llm-setup).

If LLM is enabled but not configured, Extractor asks whether to continue without
LLM. Reply `y` if you want to continue and review those files manually.

![LLM config incomplete warning](assets/llm_config_incomplete_warning.png)

## LLM Setup

Extractor is not tied to one LLM provider. It can use any provider that matches
one of the supported request adapters.

LLM is used for model-backed steps such as accuracy checks and reference mapping.
Without LLM, extraction can still run, but required model-backed checks are
marked for manual review.

### Choose A Provider

Most users should start with a company/internal LLM endpoint if one is available.
Ask the provider owner for:

- API base URL
- Model name
- API key, if required
- Request format: OpenAI-compatible chat completions, Ollama-compatible chat, or something else

Supported adapter types:

| Adapter type | Use when the provider exposes |
| --- | --- |
| `openai_compatible` | `/chat/completions` using the OpenAI-style request format |
| `ollama` | `/api/chat` using the Ollama request format |

If your provider uses a different native API shape, add a provider adapter under
`extractor/llm/providers/` and register it in `extractor/llm/registry.py`.

### Configure The Active Provider

Edit `run.toml` and set the provider name you want to use:

```toml
[llm]
enabled = true
active_provider = "company_llm"
max_parallel_requests = 3
```

Then add a matching provider block.

For an OpenAI-compatible endpoint:

```toml
[llm.providers.company_llm]
type = "openai_compatible"
model = "your-model-name"
endpoint = "https://your-llm-endpoint.example.com/v1"
```

Use the API base URL only. Extractor adds `/chat/completions`.

For an Ollama-compatible endpoint:

```toml
[llm.providers.company_llm]
type = "ollama"
model = "your-model-name"
endpoint = "https://your-llm-endpoint.example.com"
```

Use the API base URL only. Extractor adds `/api/chat`.

Keep secrets in `run.local.toml`, not in `run.toml`:

```toml
[llm.providers.company_llm]
api_key = "your-api-key-here"
```

You can also read the key from an environment variable:

```toml
[llm.providers.company_llm]
api_key_env = "COMPANY_LLM_API_KEY"
```

### Common Provider Examples

Company/internal gateway:

```toml
[llm]
enabled = true
active_provider = "company_llm"

[llm.providers.company_llm]
type = "openai_compatible"
model = "your-company-model"
endpoint = "https://your-company-gateway.example.com/v1"
```

External hosted model through an OpenAI-compatible endpoint:

```toml
[llm]
enabled = true
active_provider = "external_llm"

[llm.providers.external_llm]
type = "openai_compatible"
model = "your-model-name"
endpoint = "https://your-provider-or-gateway.example.com/v1"
```

Ollama-compatible endpoint:

```toml
[llm]
enabled = true
active_provider = "ollama_endpoint"

[llm.providers.ollama_endpoint]
type = "ollama"
model = "your-model-name"
endpoint = "http://localhost:11434"
```

### Run Without LLM

To intentionally run without LLM, edit `run.toml`:

```toml
[llm]
enabled = false
```

Extractor will still process files, but any required model-backed checks will
route results to manual review.

## Using The App

Start the app:

```powershell
python -m extractor --app
```

The app lets you add local files, add SEC URLs, import spreadsheet lists, run
small batches, and open generated outputs.

Current app limits are configured in `run.toml`:

| Setting | Current value |
| --- | ---: |
| Active input limit | 500 |
| Default files per run | 5 |
| Maximum files per run | 50 |
| Auto-run queued items | Off by default |

### Add Inputs

Use **Add files** for local files, **Add URL** for one public URL, or drag files
into the browse area.

For CSV/XLSX files, Extractor previews the detected input column and sample
records before import. You can accept the detected records or import only a
start/end range.

### Start A Run

Click **Run queue**. The app shows a short summary before creating the run:
number of files, files per run, output settings, auto-run status, and a few
sample inputs.

### Review Results

The completed tab shows recent runs with status counts, run time, and an output
button. Use the filters to show all runs, successful runs, manual-review runs,
or failed runs.

## Command Line

Run one URL or local HTML file:

```powershell
python -m extractor --link <url-or-local-html> --visual
```

Run multiple direct inputs:

```powershell
python -m extractor --link <url-1> <url-2> <local-html> --visual
```

Run a CSV/XLSX input list:

```powershell
python -m extractor --input-file <csv-or-xlsx> --visual
```

Run only part of a CSV/XLSX input list:

```powershell
python -m extractor --input-file inputs.xlsx --start-index 1 --end-index 10 --visual
```

Show all CLI options:

```powershell
python -m extractor --help
```

## Inputs And Outputs

Supported inputs:

| Input | Supported |
| --- | --- |
| Local `.html` / `.htm` files | Yes |
| Public SEC URLs | Yes |
| CSV files containing URLs or local paths | Yes |
| XLSX files containing URLs or local paths | Yes |

Outputs are written to:

```text
output/<run datetime>/
```

Common output files:

| Output | Purpose |
| --- | --- |
| CSV | Compact tabular results |
| XLSX | Spreadsheet results |
| TXT | Short text summary |
| Review report | Human-readable review report |
| Highlighted HTML | Source HTML with extraction highlights |
| Visual report | Step-by-step layer report |

Result statuses:

| Status | Meaning |
| --- | --- |
| Successful extraction | Required checks passed |
| Manual review | Human review is required |
| Failed | A technical failure stopped the run or record |

## Configuration

Main runtime config:

```text
run.toml
```

Local overrides and secrets:

```text
run.local.toml
```

Important sections:

| Section | Purpose |
| --- | --- |
| `active_profiles` | Selects default extraction requirements |
| `[app]` | App queue and run settings |
| `[llm]` | Enables/disables LLM and selects the active provider |
| `[llm.providers.*]` | Provider endpoint, model, limits, and API settings |
| `[layers.enabled]` | Turns optional layers on/off |
| `[output.types]` | Selects generated output files |
| `[logging]` | Terminal/file logging settings |

Extraction definitions live in:

```text
extractor/config/
```

## Project Structure

```text
extractor/
  app/        Desktop app UI, queueing, sessions, and workers
  cli/        Command-line parsing and CLI execution
  config/     Extraction definitions and rules
  layers/     Extraction pipeline layers
  lib/        Shared helpers and compatibility helpers
  llm/        LLM clients, adapters, parsing, retries, and parallel requests
  reports/    CSV/XLSX/TXT, highlighted HTML, review, and visual reports
  runtime/    Runtime config, paths, and logging
  state/      Extraction state accessors
  text/       Text normalization and value identity helpers
tests/
  app/
  cli/
  config/
  fixtures/
  layers/
  reports/
```

## Troubleshooting

### Missing Packages

Run:

```powershell
python -m pip install -r requirements.txt
```

Then start the app again:

```powershell
python -m extractor --app
```

### LLM Warning On Startup

If LLM is enabled but credentials or provider settings are missing, Extractor
will ask whether to continue without LLM.

Choose one:

- Configure the provider in `run.toml` and secrets in `run.local.toml`.
- Set `[llm] enabled = false` in `run.toml`.
- Continue without LLM and manually review affected results.

### Spreadsheet Import Finds Fewer Rows Than Expected

Extractor imports valid public URLs and local paths. Empty rows, unsupported
values, and duplicates are skipped.

### Outputs Are Missing

Check `[output.types]` in `run.toml` and confirm the run finished. Outputs are
written under `output/<run datetime>/`.

## Development

Run tests:

```powershell
python -m unittest discover -s tests -t .
```

Check Python syntax:

```powershell
python -m compileall -q extractor tests
```

Check CLI help:

```powershell
python -m extractor --help
```

## Possible Improvements

Future improvements could focus on:

- More provider adapters for native LLM APIs.
- Better concurrency controls for large batch runs.
- More detailed progress and timing breakdowns per extraction layer.
- Additional spreadsheet preview and validation tools.
- More configurable output templates.
- Optional caching for repeated filings or repeated model checks.
