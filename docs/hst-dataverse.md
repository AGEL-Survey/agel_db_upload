# Upload HST stamps to Harvard Dataverse

`agel-upload-dataverse` makes a Dataverse dataset hold exactly **one newest stamp per target**. All changes go into the dataset's **draft**; nothing is published.

```{warning}
**Run with `--dry-run` first, every time.** Without the flag the run is **live** and changes real data.
Read the audit CSV from the dry run and check everything over before running without the flag:

    agel-upload-dataverse --dry-run
```

## Per-target decisions

| Situation | Action |
|---|---|
| Same filename already present | `SKIP_UP_TO_DATE` (extras deleted → `CLEANUP_EXTRAS`) |
| Older stamp(s) present | `REPLACE` the newest-looking one; delete extras |
| Identical bytes, different name | `RENAME_IDENTICAL` |
| Nothing present | `ADD` |
| Dataset already has a newer date | `SKIP_DATASET_NEWER` (warning) |

Non-stamp files (README etc.) are never touched. Description, file path, tags and restriction are copied from the replaced file.

## Step by step

Every command below opens the [startup settings window](configuration.md) first, where you confirm the server, dataset DOI, stamps folder, compliance mode and dry-run/live. Add `--no-gui` to skip it.

1. Install and configure. Set `STAMPS_DIR`, `DATAVERSE_URL`, `DATAVERSE_API_TOKEN`, `DATAVERSE_DATASET_PID`.
2. Dry run (works without a token against the published version):
   ```bash
   agel-upload-dataverse --dry-run
   ```
3. Test one target:
   ```bash
   agel-upload-dataverse --only AGEL000316-334804A
   ```
4. Full run:
   ```bash
   agel-upload-dataverse
   ```
5. Open the dataset on Dataverse, review the draft, and click **Publish** yourself.

Options: `--dry-run`, `--only`, `--stamps-dir`, `--env-file`, `--audit-csv`, `--compliance`, `--compliance-category`, `--no-gui`. Targets in the dataset but not locally are listed as `NOT_IN_LOCAL_FOLDER` and left alone.
