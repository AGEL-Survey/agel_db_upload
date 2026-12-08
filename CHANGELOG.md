# Changelog

## Unreleased
* `agel-upload-hst-dataset`: mirror the full local HST data tree into a Dataverse dataset, copying each target's newest stamp into `{target}/HST/`. Live by default like the other tools; run with `--dry-run` first. Raw exposures are not uploaded.
* Docs: prominent dry-run-first warnings for every upload tool.
* Fix HTTP 403 from Harvard Dataverse by sending a client name.

## 0.1.0 — 2026-12-03
* First public release.
* `agel-upload-airtable`, `agel-upload-dataverse`, `agel-upload-drive-sync` and `agel-upload-diagnose` commands.
* Filename compliance gate using `agel-data-compliance` (`--compliance enforce|warn|off`).
* SPDX `MIT` license metadata, Read the Docs documentation and tests.
