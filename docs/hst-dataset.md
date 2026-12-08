# Mirror the full HST dataset to Dataverse

`agel-upload-hst-dataset` makes the draft of the "AGEL HST Observations" dataset match the local HST data tree. Nothing is published.

```{warning}
**Run with `--dry-run` first, every time.** Without the flag the run is **live** and changes real data (local stamp copies and the Dataverse draft).
Read the audit CSV from the dry run and check everything over before running without the flag:

    agel-upload-hst-dataset --dry-run
```

## What is uploaded

* `README.txt` at the top of `HST_DATA_DIR`
* for each target folder: `README.md`, `pipeline_config.yaml`, and the `.fits`, `.h5` and `.png` files under `HST/`

Raw exposures (`*_flt.fits`, `*_flc.fits`, `*_raw.fits`) are **not** uploaded.

Hidden files, `temp/` folders and other files are left out and listed in the audit log as `EXCLUDED`.

The newest stamp of each target in `STAMPS_DIR` is copied into `{target}/HST/`, and older stamp copies there are removed.

## Actions

| Action | Meaning |
|---|---|
| `SKIP` | same path and content |
| `REPLACE` | same path, new content |
| `MOVE` | same content, new path (not re-uploaded) |
| `ADD` | new file |
| `STALE` | in the dataset but not local; removed only with `--delete-stale` |

## Step by step

Each run opens the [startup settings window](configuration.md), where you confirm the folders, dataset DOI and dry-run/live. Add `--no-gui` to skip it.

1. In your env file, set `HST_DATA_DIR`, `STAMPS_DIR`, `DATAVERSE_API_TOKEN` and `DATAVERSE_HST_DATASET_PID`.
2. **Dry run** (changes nothing locally or on Dataverse):
   ```bash
   agel-upload-hst-dataset --dry-run
   ```
3. **Check it over.** Confirm the dataset DOI in the terminal output, then open the new `audit_logs/hst_dataset_dryrun_*.csv` and review the `ADD` / `REPLACE` / `MOVE` / `STALE` files, and anything `EXCLUDED`.
4. Test one target (dry run, then live):
   ```bash
   agel-upload-hst-dataset --only AGEL000316-334804A --dry-run
   agel-upload-hst-dataset --only AGEL000316-334804A
   ```
5. Full **live** upload, then review the draft on Dataverse:
   ```bash
   agel-upload-hst-dataset
   ```
6. Once the draft looks right, preview the removals (the `STALE` rows), then remove them:
   ```bash
   agel-upload-hst-dataset --delete-stale --dry-run
   agel-upload-hst-dataset --delete-stale
   ```

If files fail, run the same command again; files already uploaded are skipped. `--stamps-only` copies the stamps without contacting Dataverse (it also accepts `--dry-run`).
