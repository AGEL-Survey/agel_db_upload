# Configuration

All tools read settings from environment variables, loaded from a file in the **folder you run the command from**: `.env`, or `hst_upload.env`. Use `--env-file PATH` to point elsewhere (HST tools).

```bash
cp example.env .env
```
then edit `.env`. Never commit it (it is git-ignored).

## Create an Airtable token

1. Airtable → Developer hub → *Personal access tokens* → **Create token**.
2. Scopes: `data.records:read` and `data.records:write`.
3. Restrict it to the one base you need.
4. Copy the `pat...` value into `AIRTABLE_PAT`.

`AIRTABLE_BASE_ID` is the `app...` part of the base URL. `AIRTABLE_TABLE` is the table name or `tbl...` id.

## Variables

| Variable | Used by | Meaning |
|---|---|---|
| `AIRTABLE_PAT`, `AIRTABLE_BASE_ID`, `AIRTABLE_TABLE` | Airtable tools | Credentials / location |
| `AIRTABLE_TARGET_FIELD` | all Airtable tools | Field holding the target name (default `objname`; drive-sync default `Target Name`) |
| `AIRTABLE_ATTACHMENT_FIELD` | all Airtable tools | Attachment field (default `HST Imaging`; drive-sync default `Attachments`) |
| `AIRTABLE_ATTACHMENT_FIELD_ID` | hst-airtable | Optional `fld...` id for the upload URL |
| `STAMPS_DIR` | HST tools | Folder of local stamp PNGs |
| `DATAVERSE_URL` | hst-dataverse | Default `https://dataverse.harvard.edu` |
| `DATAVERSE_API_TOKEN` | hst-dataverse | From your Dataverse account → API Token |
| `DATAVERSE_DATASET_PID` | hst-dataverse | `doi:10.7910/DVN/XXXXXX` (a DOI URL also works) |
| `DATAVERSE_DIRECTORY_LABEL` | hst-dataverse | Optional folder for new files |
| `HST_BUNDLES_DIR` | hst-dataset | Folder of per-target bundles to upload |
| `HST_DATA_DIR` | hst-dataset (`--stamps-only`) | Root of the local HST data tree |
| `DATAVERSE_HST_DATASET_PID` | hst-dataset | DOI of the full HST dataset (it also uses the Dataverse URL and token) |
| `RCLONE_REMOTE`, `RCLONE_FOLDER`, `RCLONE_BIN` | drive-sync | rclone remote and Drive folder |

## Startup settings window

When you start `agel-upload-airtable`, `agel-upload-dataverse`, `agel-upload-hst-dataset` or `agel-upload-drive-sync`, a window opens showing every non-secret setting that will be used, pre-filled from your env file (and any command-line options):

- Airtable base ID, table, target field, attachment field (and field ID)
- Stamps folder (with a Browse button), Dataverse server / dataset DOI / folder, or the rclone remote and folder
- Filename compliance mode and category (not used by `agel-upload-hst-dataset`)
- A **Dry run** checkbox, with a green "DRY RUN" or red "LIVE" banner so it is obvious whether the run will write anything

To open the window as a dry run, just add `--dry-run` (`agel-upload-airtable --dry-run`); the box is pre-ticked.

Change anything for this run only (the env file is not modified), then click **Run dry run** / **Run LIVE**, or **Cancel** to stop without doing anything. API tokens are never shown or editable; the window only says whether each one is set.

- `--no-gui` (or `AGEL_NO_GUI=1`) skips the window, for scripts and cron jobs.
- With no display or no tkinter, the same summary is printed in the terminal and you answer `y/N`.
- tkinter ships with python.org and conda Pythons. The Python bundled with macOS has an old Tk that can misbehave on recent macOS; use `--no-gui` there or a conda/python.org Python.
