# Changelog

## Unreleased
* `agel-upload-hst-dataset`: upload one `.tar.gz` per target, the loose postage stamps, README and target summary table to a Dataverse dataset, within the 1,000-file limit. Live by default like the other tools; run with `--dry-run` first. `--delete-stale` removes old files, and when the dataset is over the file limit new files are uploaded as replacements for them (Dataverse refuses new files otherwise); `--stamps-only` copies the newest stamps into `{target}/HST/`.
* Docs: prominent dry-run-first warnings for every upload tool.
* Fix HTTP 403 from Harvard Dataverse by sending a client name.

## 0.1.0 — 2026-12-03
* First public release.
* `agel-upload-airtable`, `agel-upload-dataverse`, `agel-upload-drive-sync` and `agel-upload-diagnose` commands.
* Filename compliance gate using `agel-data-compliance` (`--compliance enforce|warn|off`).
* SPDX `MIT` license metadata, Read the Docs documentation and tests.
