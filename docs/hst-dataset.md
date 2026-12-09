# Upload the HST bundles to Dataverse

`agel-upload-hst-dataset` makes the draft of the "AGEL HST Observations" dataset match the local bundle folder. Nothing is published.

```{warning}
**Run with `--dry-run` first, every time.** Without the flag the run is **live** and changes the Dataverse draft.
Read the audit CSV from the dry run and check everything over before running without the flag:

    agel-upload-hst-dataset --dry-run
```

## Why bundles

Harvard Dataverse allows 1,000 files per dataset, so each target is uploaded as one `.tar.gz`. Dataverse unpacks `.zip` files on upload but leaves `.tar.gz` files as they are.

Dataverse counts every file a dataset has ever held, including files removed from a draft that are still in a published version. A dataset that is already over the limit therefore **refuses new files, even after you delete the old ones**. Replacing a file is still allowed, so with `--delete-stale` the new files are uploaded **in place of** old ones.

## Build the bundle folder

The bundle folder is built straight from the full data tree (`HST_data/`, which is only read) by `make_bundles.py`, which sits next to it on the data drive:

```bash
conda run -n stenv python /Volumes/AGEL/agel_hst/make_bundles.py
```

It writes `HST_bundles/` and the target summary table. Raw exposures, the `*_img_L*` copies of the mosaics and the FITS cutouts are left out, and the RGB cubes are compressed. Every new bundle is read back and checked against its source files; unchanged bundles are kept, so they are not uploaded again.

* `HST_bundles/README.txt` is the dataset README. Edit it there; the build leaves it alone.
* Reduction caveats shown in the table are listed in `make_target_summary.py`.
* Do not rebuild while an upload is running.

## What is uploaded

| In `HST_BUNDLES_DIR` | On Dataverse |
|---|---|
| `README.txt`, `AGEL_HST_target_summary.csv` | top level |
| `{target}.tar.gz` | top level |
| `postage_stamps/*.png` | `postage_stamps/` |

Hidden files are ignored. Anything else is left out and listed in the audit log as `EXCLUDED`.

A live run stops before changing anything if the folder is incomplete: a missing README or table, an unfinished `.part` file, or bundles that do not match the table.

## Actions

| Action | Meaning |
|---|---|
| `SKIP` | same path and content |
| `REPLACE` | same path, new content |
| `MOVE` | same content, new path (not re-uploaded) |
| `ADD` | new file |
| `STALE` | in the dataset but not in the bundle folder; removed only with `--delete-stale` |

With `--delete-stale`, each new file is uploaded as a replacement for an old (`STALE`) file while the dataset is over the file limit, and the old files left over are deleted at the end. The audit log shows which old file each new one took the place of, and those `STALE` rows are marked as replaced. A live run stops without changing anything if the draft would end up with more than 1,000 files.

## Step by step

Each run opens the [startup settings window](configuration.md), where you confirm the folder, dataset DOI and dry-run/live. Add `--no-gui` to skip it.

1. Build the bundle folder (above).
2. In your env file, set `HST_BUNDLES_DIR`, `DATAVERSE_API_TOKEN` and `DATAVERSE_HST_DATASET_PID`.
3. **Dry run** (changes nothing):
   ```bash
   agel-upload-hst-dataset --dry-run
   ```
4. **Check it over.** Confirm the dataset DOI and file counts in the terminal output, then open the new `audit_logs/hst_dataset_dryrun_*.csv`.
5. Full **live** upload:
   ```bash
   agel-upload-hst-dataset
   ```
6. Review the draft on Dataverse, then publish it yourself.

### Replacing a per-file version of the dataset

If the dataset still holds individual data files, preview their removal, then replace them in one run:

```bash
agel-upload-hst-dataset --delete-stale --dry-run
agel-upload-hst-dataset --delete-stale
```

Every `STALE` row in the preview will be deleted from the draft or taken over by a new file. The published version is not changed until you publish, and the draft can be discarded on Dataverse.

### Testing one target

`--only` limits the run to one target's bundle, stamp and old files. It works only when the result stays within the file limit.

```bash
agel-upload-hst-dataset --only AGEL000316-334804A --dry-run
agel-upload-hst-dataset --only AGEL000316-334804A
```

If files fail, run the same command again; files already uploaded are skipped.

## Copying stamps into the data tree

`--stamps-only` copies the newest stamp of each target from `STAMPS_DIR` into `HST_DATA_DIR/{target}/HST/` and removes older stamp copies there. It does not contact Dataverse, and also accepts `--dry-run`.
