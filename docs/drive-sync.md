# Google Drive → Airtable sync

`agel-upload-drive-sync` attaches Drive files to Airtable records by **filename matching**, using `rclone` for Drive access.

```{warning}
**Run with `--dry-run` first, every time.** Without the flag the run is **live** and changes real data.
Read the audit CSV from the dry run and check everything over before running without the flag:

    agel-upload-drive-sync --dry-run
```

## How matching works

A file matches a record if its filename contains the record's Target Name (case-insensitive). If `AGEL_014A` matches, the file also attaches to `AGEL_014B`, `AGEL_014C`, … (same name minus last character). Processed files are tracked in `.sync_state.json` so re-runs skip unchanged files.

## Step by step

Every command below opens the [startup settings window](configuration.md) first, where you confirm the base, table, fields, rclone remote and folder, and dry-run/live. Add `--no-gui` to skip it.

1. Install rclone (`brew install rclone`, `apt-get install rclone`, or from <https://rclone.org/downloads/>).
2. Configure a Drive remote: run `rclone config`, choose `n` (new), name it `gdrive`, type *Google Drive*, accept defaults, authorize in the browser. Test with `rclone lsd gdrive:`.
3. In Airtable, the table needs a unique `Target Name` text field and an `Attachments` attachment field.
4. Set `AIRTABLE_*` and `RCLONE_*` in `.env` (see [](configuration.md)); for this tool set `AIRTABLE_TARGET_FIELD=Target Name`, `AIRTABLE_ATTACHMENT_FIELD=Attachments`.
5. Dry run:
   ```bash
   agel-upload-drive-sync --dry-run --verbose
   ```
6. Live run:
   ```bash
   agel-upload-drive-sync --verbose
   ```

## Options

`--dry-run`, `--verbose`, `--audit-csv PATH` (default `sync_audit.csv`), `--state-file PATH`, `--max-files N` (default 500), `--no-progress`, `--compliance`, `--compliance-category`, `--no-gui`.

The tool never deletes anything; it appends attachments and skips duplicate URLs. Airtable must be able to fetch the share link, so test a link in a private window.
