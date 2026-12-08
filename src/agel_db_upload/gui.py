"""Startup settings window shared by the upload tools.

Shows every non-secret setting that will be used (Airtable base/table/fields, Dataverse dataset,
stamps folder, ...) pre-filled from the env file, lets you change them for this run, and makes it
explicit whether the run is a DRY RUN or LIVE. Tokens are never displayed or editable; the window
only says whether each one is set.

Skip it with ``--no-gui`` (or ``AGEL_NO_GUI=1``) for scripted/cron use. If tkinter or a display is
unavailable, the same summary is printed in the terminal and you confirm with y/N.
"""
import os
import sys

from . import compliance

# Field spec: (ENV_KEY, label, kind, required)   kind: "text" | "dir"
AIRTABLE_FIELDS = [
    ("AIRTABLE_BASE_ID", "Airtable base ID (app...)", "text", True),
    ("AIRTABLE_TABLE", "Table name or ID", "text", True),
    ("AIRTABLE_TARGET_FIELD", "Target (match) field", "text", True),
    ("AIRTABLE_ATTACHMENT_FIELD", "Attachment field", "text", True),
    ("AIRTABLE_ATTACHMENT_FIELD_ID", "Attachment field ID (fld..., optional)", "text", False),
]
STAMPS_FIELD = [("STAMPS_DIR", "Stamps folder", "dir", True)]
DATAVERSE_FIELDS = [
    ("DATAVERSE_URL", "Dataverse server URL", "text", True),
    ("DATAVERSE_DATASET_PID", "Dataset DOI (doi:10.7910/DVN/...)", "text", True),
    ("DATAVERSE_DIRECTORY_LABEL", "Folder for NEW files (optional)", "text", False),
]
RCLONE_FIELDS = [
    ("RCLONE_REMOTE", "rclone remote", "text", True),
    ("RCLONE_FOLDER", "Drive folder", "text", True),
    ("RCLONE_BIN", "rclone binary", "text", False),
]
DEFAULTS = {"DATAVERSE_URL": "https://dataverse.harvard.edu", "RCLONE_BIN": "rclone"}
HST_DEFAULTS = {"AIRTABLE_TARGET_FIELD": "objname", "AIRTABLE_ATTACHMENT_FIELD": "HST Imaging"}
DRIVE_DEFAULTS = {"AIRTABLE_TARGET_FIELD": "Target Name", "AIRTABLE_ATTACHMENT_FIELD": "Attachments"}


def add_arguments(ap):
    ap.add_argument("--no-gui", action="store_true",
                    help="Do not show the startup settings window (use settings as given; for scripts/cron).")


def _secret_status(keys):
    return [(k, bool((os.getenv(k) or "").strip())) for k in keys]


def _console(title, fields, secrets, dry_run, mode, category, current, note=None):
    print(f"\n=== {title} ===")
    for key, label, _, _ in fields:
        print(f"  {label:<42} {current[key] or '(empty)'}")
    for key, ok in secrets:
        print(f"  {key:<42} {'set (hidden)' if ok else 'NOT SET'}")
    print(f"  {'Run mode':<42} {'DRY RUN (no writes)' if dry_run else 'LIVE (will write changes)'}")
    if mode:
        print(f"  {'Compliance':<42} {mode} / {category}")
    if note:
        print(f"  {note}")
    if not sys.stdin.isatty():
        return {**current, "dry_run": dry_run, "compliance": mode, "category": category}
    if input("Proceed with these settings? [y/N] ").strip().lower() != "y":
        return None
    return {**current, "dry_run": dry_run, "compliance": mode, "category": category}


def confirm_settings(title, fields, secrets, dry_run, mode, category, auto_ok=False, defaults=None, note=None):
    """Show the window; return a dict of values, or None if cancelled."""
    defaults = {**DEFAULTS, **(defaults or {})}
    current = {k: os.getenv(k) or defaults.get(k, "") for k, *_ in fields}
    try:
        import tkinter as tk
        from tkinter import filedialog, ttk
        root = tk.Tk()
    except Exception:
        return _console(title, fields, secrets, dry_run, mode, category, current, note)

    root.title(title)
    root.resizable(True, False)
    frm = ttk.Frame(root, padding=14)
    frm.grid(sticky="nsew")
    root.columnconfigure(0, weight=1)
    frm.columnconfigure(1, weight=1)

    ttk.Label(frm, text="Review the settings for this run", font=("TkDefaultFont", 13, "bold")).grid(
        row=0, column=0, columnspan=3, sticky="w", pady=(0, 8))

    vars_, row = {}, 1
    for key, label, kind, _ in fields:
        ttk.Label(frm, text=label).grid(row=row, column=0, sticky="w", pady=2, padx=(0, 10))
        v = tk.StringVar(value=current[key])
        vars_[key] = v
        ttk.Entry(frm, textvariable=v, width=58).grid(row=row, column=1, sticky="ew", pady=2)
        if kind == "dir":
            ttk.Button(frm, text="Browse…", command=lambda v=v: v.set(
                filedialog.askdirectory(initialdir=v.get() or None) or v.get())).grid(row=row, column=2, padx=(6, 0))
        row += 1

    ttk.Separator(frm).grid(row=row, column=0, columnspan=3, sticky="ew", pady=8)
    row += 1
    for key, ok in secrets:
        ttk.Label(frm, text=key).grid(row=row, column=0, sticky="w")
        ttk.Label(frm, text="set (hidden)" if ok else "NOT SET - add it to your env file",
                  foreground="#1a7f37" if ok else "#c62828").grid(row=row, column=1, sticky="w")
        row += 1

    ttk.Separator(frm).grid(row=row, column=0, columnspan=3, sticky="ew", pady=8)
    row += 1
    mode_v = tk.StringVar(value=mode or "")
    cat_v = tk.StringVar(value=category or "")
    if mode:
        ttk.Label(frm, text="Filename compliance").grid(row=row, column=0, sticky="w")
        ttk.Combobox(frm, textvariable=mode_v, values=compliance.MODES, state="readonly", width=12).grid(
            row=row, column=1, sticky="w")
        row += 1
        ttk.Label(frm, text="Compliance category").grid(row=row, column=0, sticky="w", pady=2)
        ttk.Entry(frm, textvariable=cat_v, width=24).grid(row=row, column=1, sticky="w")
        row += 1

    if note:
        ttk.Label(frm, text=note, foreground="#c62828").grid(row=row, column=0, columnspan=3, sticky="w", pady=(8, 0))
        row += 1

    dry_v = tk.BooleanVar(value=dry_run)
    ttk.Checkbutton(frm, text="Dry run (show what would happen; write nothing)", variable=dry_v).grid(
        row=row, column=0, columnspan=3, sticky="w", pady=(8, 2))
    row += 1
    banner = tk.Label(frm, anchor="w", padx=8, pady=4)
    banner.grid(row=row, column=0, columnspan=3, sticky="ew")
    row += 1
    err = ttk.Label(frm, foreground="#c62828")
    err.grid(row=row, column=0, columnspan=3, sticky="w")
    row += 1

    result = {}
    run_btn = ttk.Button(frm)

    def refresh(*_):
        if dry_v.get():
            banner.config(text="DRY RUN: nothing will be written", bg="#e6f4ea", fg="#1a7f37")
            run_btn.config(text="Run dry run")
        else:
            banner.config(text="LIVE: this will upload / change data", bg="#fdecea", fg="#c62828")
            run_btn.config(text="Run LIVE")

    def on_run():
        missing = [lab for k, lab, _, req in fields if req and not vars_[k].get().strip()]
        if missing:
            err.config(text="Required: " + ", ".join(missing))
            return
        result.update({k: v.get().strip() for k, v in vars_.items()})
        result.update(dry_run=dry_v.get(), compliance=mode_v.get(), category=cat_v.get().strip() or category)
        root.destroy()

    dry_v.trace_add("write", refresh)
    run_btn.config(command=on_run)
    run_btn.grid(row=row, column=1, sticky="e", pady=(8, 0))
    ttk.Button(frm, text="Cancel", command=root.destroy).grid(row=row, column=2, padx=(6, 0), pady=(8, 0))
    refresh()
    root.bind("<Escape>", lambda e: root.destroy())
    root.lift()
    root.attributes("-topmost", True)
    root.after(300, lambda: root.attributes("-topmost", False))
    if auto_ok:  # for smoke tests
        root.after(200, on_run)
    root.mainloop()
    return result or None


def startup(args, title, fields, secret_keys, defaults=None, note=None):
    """Show the settings window (unless disabled) and apply the chosen values to os.environ / args."""
    if getattr(args, "no_gui", False) or os.getenv("AGEL_NO_GUI"):
        return
    keys = [k for k, *_ in fields]
    if "STAMPS_DIR" in keys and getattr(args, "stamps_dir", None):
        os.environ["STAMPS_DIR"] = args.stamps_dir
    dry = bool(getattr(args, "dry_run", False) or getattr(args, "catalog_csv", None))
    res = confirm_settings(title, fields, _secret_status(secret_keys), dry, getattr(args, "compliance", None),
                           getattr(args, "compliance_category", None),
                           auto_ok=bool(os.getenv("AGEL_GUI_AUTOOK")), defaults=defaults, note=note)
    if res is None:
        sys.exit("Cancelled; nothing was run.")
    for k in keys:
        os.environ[k] = res[k]
    args.dry_run = bool(res["dry_run"])
    args.compliance, args.compliance_category = res["compliance"], res["category"]
    if "STAMPS_DIR" in keys:
        args.stamps_dir = res["STAMPS_DIR"]
