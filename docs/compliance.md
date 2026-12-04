# Data compliance checks

Before anything is uploaded or attached, every filename is checked against the AGEL Data Guidelines using the shared [`agel-data-compliance`](https://github.com/AGEL-Survey/AGEL_data_compliance) package (the same rules used by `agel-check`, the TOM and the HST pipeline). Only filenames are checked, never file contents.

## Modes

Set with `--compliance` on `agel-upload-airtable`, `agel-upload-dataverse` and `agel-upload-drive-sync`:

| Mode | Behaviour |
|---|---|
| `enforce` (default) | Files with a **block** finding are skipped (audit action `SKIP_NONCOMPLIANT`). **warn** findings are logged only. |
| `warn` | Nothing is skipped; all findings are logged. |
| `off` | No checks. |

`--compliance-category` chooses the rule set (default `agel_figure_table`, which covers PNG/PDF/table assets such as stamps and plots). Other values: `agel_imaging`, `agel_spectra`, `agel_model` (list with `agel-check --list-categories`).

## What is checked

- Allowed file extension for the category (**block**; `.pdf` is discouraged → warn)
- AGEL name present and, for coordinate-named categories, matching the target (**block**)
- Data-level flag such as `_L3` / `_level3` (**warn**)
- Figures/tables: name starts with `AGEL` (**warn**)

Findings appear in the `compliance` column of every audit CSV, e.g. `warn:missing-level-flag`, and counts appear in the run summary.

## Recommended workflow

1. Pre-check a folder on its own: `agel-check path/to/stamps/`
2. Dry-run the uploader (findings show up in the audit CSV).
3. Run live in `enforce` mode, so non-compliant names never reach Dataverse or Airtable.

```{note}
Files in the stamps folder that do not match `{objname}_*.png` are never uploaded, but they are still checked and written to the audit CSV: `SKIP_NONCOMPLIANT` if they have a block finding (e.g. `block:bad-extension`), otherwise `SKIP_NOT_A_STAMP`, with the findings in the `compliance` column. The Drive sync also records findings on files that matched no target.
```
