# agel-db-upload

[![Documentation Status](https://readthedocs.org/projects/agel-db-upload/badge/?version=latest)](https://agel-db-upload.readthedocs.io/en/latest/?badge=latest)

Command-line tools for syncing lab files into Airtable and Harvard Dataverse.

| Command | Purpose |
|---|---|
| `agel-upload-airtable` | Upload newest local HST postage stamp per target to an Airtable attachment field |
| `agel-upload-dataverse` | Keep one newest stamp per target in a Dataverse dataset (draft only) |
| `agel-upload-hst-dataset` | Mirror the full local HST data tree into a Dataverse dataset (draft only) |
| `agel-upload-drive-sync` | Attach Google Drive files (via rclone) to Airtable records by filename |
| `agel-upload-diagnose` | Diagnose failing Airtable writes (changes no data) |

> [!WARNING]
> **Always run with `--dry-run` first** and check the audit CSV. Without the flag the run is **live** and changes real data.

## Quick start

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install .
cp example.env .env      # fill in your tokens; never commit it
agel-upload-airtable --dry-run
```

Full step-by-step guides are in [`docs/`](docs/index.md) (built for Read the Docs).
Build locally: `pip install ".[docs]" && sphinx-build docs docs/_build/html`.

Filenames are checked against the AGEL Data Guidelines (via `agel-data-compliance`) before upload;
see `--compliance` in the docs.

Each tool opens a settings window at startup so you can see (and change) the base, table, fields, folder and
dry-run/live mode before anything runs; use `--no-gui` to skip it.

Every run writes an audit CSV.
