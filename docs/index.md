# agel-db-upload

Source code: <https://github.com/AGEL-Survey/agel_db_upload>

Command-line tools for a research lab's data workflow.

| Command | Purpose |
|---|---|
| `agel-upload-airtable` | Upload the newest local HST postage stamp per target into an Airtable attachment field |
| `agel-upload-dataverse` | Keep exactly one newest stamp per target in a Harvard Dataverse dataset (draft only) |
| `agel-upload-drive-sync` | Attach Google Drive files (via rclone share links) to Airtable records by filename |
| `agel-upload-diagnose` | Check why Airtable writes are failing (no data changed) |

```{toctree}
:maxdepth: 2
installation
configuration
hst-airtable
hst-dataverse
drive-sync
compliance
troubleshooting
```
