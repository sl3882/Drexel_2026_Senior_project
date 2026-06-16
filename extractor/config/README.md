# Extraction Config

This folder contains the stable extraction definitions used by the pipeline.

Runtime settings live at the project root:

- `run.toml`
  Shared runtime settings such as active profiles, LLM provider selection,
  enabled layers, output types, app limits, and logging.

- `run.local.toml`
  Optional local-only runtime overrides. Keep secrets here, such as provider API
  keys. This file is ignored by git.

## Definition Files

- `manifest.json`
  Runtime contract for available fields and config folders.

- `field_policy/`
  One JSON file per field. These define field-specific scoring, validation,
  normalization, and resolution behavior.

- `extraction_strategies/`
  One JSON file per field. These define where and how candidate text is found.

- `field_rules.json`
  Field-level model review and partial search policy.

- `extraction_profiles.json`
  Named project requirements such as `payment_calendar` and `governing_law`.
  This file defines available profiles; it does not select the active one.

- `accuracy_check/`
  Model-backed verification prompts and field-specific review instructions.

- `partial_search/`
  Model-backed search prompts for missing or incomplete values.

- `reference_mapping/`
  Known mapping definitions, aliases, and output codes.

- `sections.json` and `shared.json`
  Reusable document regions and shared extraction settings.

Definitions intentionally remain JSON. They are large, nested, machine-validated,
and regex-heavy; converting them wholesale to TOML would add churn and escaping
risk without improving runtime behavior. Prefer root TOML files for runtime
settings and local secrets, and JSON files here for extraction behavior.
