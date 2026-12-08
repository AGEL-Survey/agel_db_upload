# agel-db-upload

Source code: <https://github.com/AGEL-Survey/agel_db_upload>

Command-line tools for a research lab's data workflow.

| Command | Purpose |
|---|---|
| `agel-upload-airtable` | Upload the newest local HST postage stamp per target into an Airtable attachment field |
| `agel-upload-dataverse` | Keep exactly one newest stamp per target in a Harvard Dataverse dataset (draft only) |
| `agel-upload-hst-dataset` | Mirror the full local HST data tree into a Dataverse dataset (draft only) |
| `agel-upload-drive-sync` | Attach Google Drive files (via rclone share links) to Airtable records by filename |
| `agel-upload-diagnose` | Check why Airtable writes are failing (no data changed) |

```{warning}
**Always run an upload command with `--dry-run` first** and check its audit CSV. Without the flag the run is **live**.
```

```{toctree}
:maxdepth: 2
installation
configuration
hst-airtable
hst-dataverse
hst-dataset
drive-sync
compliance
troubleshooting
```
