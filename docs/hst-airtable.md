# Upload HST stamps to Airtable

`agel-upload-airtable` uploads PNGs straight from disk into an Airtable attachment field (no public URL required).

```{warning}
**Run with `--dry-run` first, every time.** Without the flag the run is **live** and changes real data.
Read the audit CSV from the dry run and check everything over before running without the flag:

    agel-upload-airtable --dry-run
```

## How it works

- Scans `STAMPS_DIR` (top level only) for files named `{objname}_{anything}.png`, where objname looks like `AGEL000316-334804A`.
- Keeps only the **newest** file per objname: the latest `_v.MM.DD.YYYY.png` date wins; undated files count as oldest; ties go to the most recently modified file.
- Matches objname to the target field. By default the stamp also goes to sibling records (`...A` → `...B`, `...C`); use `--no-variants` to disable.
- **One image per record:** after upload, all other attachments in the field are removed. The new file is uploaded *before* anything is removed.
- A record that already holds exactly that file is skipped. Files over 5 MB are skipped.

## Step by step

Every command below opens the [startup settings window](configuration.md) first, where you confirm the base, table, fields, stamps folder, compliance mode and dry-run/live. Add `--no-gui` to skip it.

1. Install and configure ([](installation.md), [](configuration.md)). Set `STAMPS_DIR` (or choose the folder in the window).
2. **Offline dry run** (no token needed) against a CSV export of the table with columns `objname`, `record-id`, and the attachment field:
   ```bash
   agel-upload-airtable --dry-run --catalog-csv Parent_Catalogue.csv
   ```
3. **Online dry run** (reads Airtable, writes nothing):
   ```bash
   agel-upload-airtable --dry-run
   ```
4. **Test on one or two records:**
   ```bash
   agel-upload-airtable --only AGEL000316-334804A
   ```
5. **Full run:**
   ```bash
   agel-upload-airtable
   ```
6. Review the audit CSV in `audit_logs/`.

## Options

| Option | Meaning |
|---|---|
| `--stamps-dir PATH` | Override `STAMPS_DIR` |
| `--dry-run` | Write nothing |
| `--catalog-csv FILE` | Dry-run against a CSV export (implies dry run) |
| `--no-variants` | Only the exact objname |
| `--only OBJ [OBJ...]` | Limit to these objnames |
| `--audit-csv PATH` | Audit log path |
| `--env-file PATH` | Settings file |
| `--compliance`, `--compliance-category` | Filename checks, see [](compliance.md) |
| `--no-gui` | Skip the startup settings window |

## Audit actions

`ADD`, `REPLACE`, `CLEANUP` (extras removed), `SKIP_UP_TO_DATE`, `SKIP_NO_RECORD`, `SKIP_TOO_LARGE`, `ERROR`; dry runs prefix changes with `DRYRUN_`.
