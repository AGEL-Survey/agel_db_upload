#!/usr/bin/env python3
"""
Drive → Airtable Attachment Sync (rclone + Python)

Features:
- Dry-run mode (--dry-run)
- CSV audit log (--audit-csv)
- Progress bar (tqdm)
- Clear status messages
- Incremental processing via .sync_state.json (skips unchanged files)
- Case-insensitive filename matching
- Variant expansion: if matched target differs only by last character, attach to all targets with same prefix[:-1]

Important:
- Airtable attachments require a URL Airtable can fetch.
- rclone link must generate a publicly accessible link (or at least accessible to Airtable servers).
"""

import os
import sys
import json
import csv
import time
import argparse
import subprocess
from pathlib import Path
from datetime import datetime, timezone
from typing import Dict, List, Tuple, Optional
from collections import defaultdict

from . import compliance, gui

import requests
from dotenv import load_dotenv
from tqdm import tqdm


DEFAULT_STATE_FILE = ".sync_state.json"


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def eprint(*args, **kwargs):
    print(*args, file=sys.stderr, **kwargs)


def run_cmd(cmd: List[str]) -> str:
    p = subprocess.run(cmd, capture_output=True, text=True)
    if p.returncode != 0:
        raise RuntimeError(
            "Command failed:\n"
            f"  {' '.join(cmd)}\n\n"
            f"STDOUT:\n{p.stdout}\n\n"
            f"STDERR:\n{p.stderr}\n"
        )
    return p.stdout


def load_state(path: str) -> dict:
    if Path(path).exists():
        return json.loads(Path(path).read_text(encoding="utf-8"))
    return {"processed": {}}  # key: remote_file -> modtime


def save_state(path: str, state: dict) -> None:
    Path(path).write_text(json.dumps(state, indent=2), encoding="utf-8")


def normalize(s: str) -> str:
    return s.lower()


def build_variant_groups(targets: List[str]) -> Dict[str, List[str]]:
    groups = defaultdict(list)
    for t in targets:
        if len(t) >= 2:
            groups[t[:-1]].append(t)
    return dict(groups)


def find_targets_for_filename(filename: str, targets: List[str], variant_groups: Dict[str, List[str]]) -> List[str]:
    fn = normalize(filename)
    direct = [t for t in targets if normalize(t) in fn]

    expanded = set(direct)
    for t in direct:
        key = t[:-1]
        for v in variant_groups.get(key, []):
            expanded.add(v)

    return sorted(expanded)


def append_attachment_if_missing(existing: list, url: str, filename: str) -> Tuple[list, bool]:
    existing = existing or []
    if any(isinstance(a, dict) and a.get("url") == url for a in existing):
        return existing, False
    return existing + [{"url": url, "filename": filename}], True


class AirtableClient:
    def __init__(self, pat: str, base_id: str, table: str, target_field: str, attachment_field: str, timeout: int = 60):
        self.base_id = base_id
        self.table = table
        self.target_field = target_field
        self.attachment_field = attachment_field
        self.timeout = timeout
        self.headers = {"Authorization": f"Bearer {pat}", "Content-Type": "application/json"}

    def _url(self, suffix: str = "") -> str:
        table_q = requests.utils.quote(self.table, safe="")
        if suffix:
            return f"https://api.airtable.com/v0/{self.base_id}/{table_q}/{suffix}"
        return f"https://api.airtable.com/v0/{self.base_id}/{table_q}"

    def list_all_records_minimal(self) -> List[dict]:
        # Pull all records once: record id, target field, attachment field
        records = []
        offset = None
        while True:
            params = {"pageSize": 100, "fields[]": [self.target_field, self.attachment_field]}
            if offset:
                params["offset"] = offset
            r = requests.get(self._url(), headers=self.headers, params=params, timeout=self.timeout)
            r.raise_for_status()
            data = r.json()
            records.extend(data.get("records", []))
            offset = data.get("offset")
            if not offset:
                break
        return records

    def get_record(self, record_id: str) -> dict:
        r = requests.get(self._url(record_id), headers=self.headers, timeout=self.timeout)
        r.raise_for_status()
        return r.json()

    def patch_record(self, record_id: str, fields: dict) -> None:
        r = requests.patch(self._url(record_id), headers=self.headers, json={"fields": fields}, timeout=self.timeout)
        r.raise_for_status()


def rclone_lsjson_recursive(rclone_bin: str, remote_root: str) -> List[dict]:
    # lsjson output includes: Path, Name, ModTime, IsDir, Size, MimeType (varies by remote)
    out = run_cmd([rclone_bin, "lsjson", remote_root, "-R"])
    return json.loads(out)


def rclone_link(rclone_bin: str, remote_file: str) -> str:
    out = run_cmd([rclone_bin, "link", remote_file])
    lines = [l.strip() for l in out.splitlines() if l.strip()]
    if not lines:
        raise RuntimeError(f"No link returned for {remote_file}")
    return lines[-1]


def ensure_audit_header(csv_path: str) -> None:
    exists = Path(csv_path).exists()
    if exists:
        return
    with open(csv_path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow([
            "timestamp_utc",
            "dry_run",
            "remote_file",
            "drive_filename",
            "drive_modtime",
            "share_link",
            "matched_targets",
            "record_ids",
            "action",
            "details",
            "error",
            "compliance",
        ])


def audit_row(csv_path: str, row: dict) -> None:
    ensure_audit_header(csv_path)
    with open(csv_path, "a", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow([
            row.get("timestamp_utc", ""),
            row.get("dry_run", ""),
            row.get("remote_file", ""),
            row.get("drive_filename", ""),
            row.get("drive_modtime", ""),
            row.get("share_link", ""),
            row.get("matched_targets", ""),
            row.get("record_ids", ""),
            row.get("action", ""),
            row.get("details", ""),
            row.get("error", ""),
            row.get("compliance", ""),
        ])


def main():
    load_dotenv()

    parser = argparse.ArgumentParser(
        description="Sync Google Drive files (via rclone) into Airtable attachment fields by filename matching."
    )
    parser.add_argument("--dry-run", action="store_true", help="Do not write to Airtable; log intended actions only.")
    parser.add_argument("--audit-csv", default="sync_audit.csv", help="Path to CSV audit log (default: sync_audit.csv).")
    parser.add_argument("--state-file", default=DEFAULT_STATE_FILE, help=f"Path to state file (default: {DEFAULT_STATE_FILE}).")
    parser.add_argument("--max-files", type=int, default=500, help="Max new/changed files to consider per run (default: 500).")
    parser.add_argument("--no-progress", action="store_true", help="Disable progress bar.")
    parser.add_argument("--verbose", action="store_true", help="Print per-file status messages.")
    compliance.add_arguments(parser)
    gui.add_arguments(parser)
    args = parser.parse_args()
    gui.startup(args, "Google Drive -> Airtable", gui.AIRTABLE_FIELDS[:4] + gui.RCLONE_FIELDS, ["AIRTABLE_PAT"], defaults=gui.DRIVE_DEFAULTS)

    # --- Load config from env ---
    required_env = ["AIRTABLE_PAT", "AIRTABLE_BASE_ID", "AIRTABLE_TABLE", "RCLONE_REMOTE", "RCLONE_FOLDER"]
    missing = [k for k in required_env if not os.environ.get(k)]
    if missing:
        eprint("Missing required environment variables:", ", ".join(missing))
        eprint("Create a .env file (see README) or export these variables.")
        sys.exit(2)

    airtable_pat = os.environ["AIRTABLE_PAT"]
    base_id = os.environ["AIRTABLE_BASE_ID"]
    table = os.environ["AIRTABLE_TABLE"]
    target_field = os.getenv("AIRTABLE_TARGET_FIELD", "Target Name")
    attachment_field = os.getenv("AIRTABLE_ATTACHMENT_FIELD", "Attachments")

    rclone_bin = os.getenv("RCLONE_BIN", "rclone")
    rclone_remote = os.environ["RCLONE_REMOTE"]
    if not rclone_remote.endswith(":"):
        rclone_remote = rclone_remote.rstrip(":") + ":"
    rclone_folder = os.environ["RCLONE_FOLDER"].strip("/")

    remote_root = f"{rclone_remote}{rclone_folder}"

    # --- Init clients / state ---
    state = load_state(args.state_file)
    processed: Dict[str, str] = state.get("processed", {})  # remote_file -> modtime

    at = AirtableClient(
        pat=airtable_pat,
        base_id=base_id,
        table=table,
        target_field=target_field,
        attachment_field=attachment_field,
    )

    print(f"[{utc_now_iso()}] Starting sync")
    print(f"  Remote root: {remote_root}")
    print(f"  Airtable: base={base_id}, table={table}")
    print(f"  Fields: target='{target_field}', attachments='{attachment_field}'")
    print(f"  Mode: {'DRY RUN' if args.dry_run else 'LIVE'}")
    print(f"  Audit CSV: {args.audit_csv}")
    print(f"  State file: {args.state_file}")

    # --- Fetch Airtable targets once ---
    print("Loading Airtable targets…")
    all_recs = at.list_all_records_minimal()

    # unique target per row (your assumption) -> map target -> record_id
    target_to_record: Dict[str, str] = {}
    for rec in all_recs:
        fields = rec.get("fields", {})
        t = fields.get(target_field)
        if t is None:
            continue
        t = str(t)
        if t in target_to_record:
            # Not fatal, but warn because uniqueness assumption may be violated
            eprint(f"WARNING: Duplicate Target Name '{t}' found in Airtable (multiple records). Using first encountered.")
            continue
        target_to_record[t] = rec["id"]

    targets = list(target_to_record.keys())
    variant_groups = build_variant_groups(targets)

    print(f"Loaded {len(targets)} target(s) from Airtable.")

    # --- List Drive files via rclone ---
    print("Listing Drive files via rclone…")
    items = rclone_lsjson_recursive(rclone_bin, remote_root)
    files = [it for it in items if not it.get("IsDir")]
    files.sort(key=lambda x: x.get("ModTime", ""))

    if not files:
        print("No files found.")
        return

    # --- Iterate with progress bar ---
    iterator = files
    pbar = None
    if not args.no_progress:
        pbar = tqdm(total=len(files), unit="file", desc="Scanning")

    considered = 0
    updated_records = 0
    skipped_unchanged = 0
    skipped_no_match = 0
    skipped_noncompliant = 0
    errors = 0

    for it in iterator:
        if considered >= args.max_files:
            break

        rel_path = it.get("Path") or it.get("Name") or ""
        filename = it.get("Name") or Path(rel_path).name
        modtime = it.get("ModTime", "")

        remote_file = f"{remote_root}/{rel_path}".replace("//", "/")
        # remote_file should be "remote:folder/path"
        # ensure it includes the remote prefix
        if not remote_file.startswith(rclone_remote):
            remote_file = f"{rclone_remote}{remote_file.lstrip('/')}"

        # Skip unchanged
        if processed.get(remote_file) == modtime:
            skipped_unchanged += 1
            if pbar:
                pbar.update(1)
            continue

        considered += 1

        audit_base = {
            "timestamp_utc": utc_now_iso(),
            "dry_run": str(args.dry_run),
            "remote_file": remote_file,
            "drive_filename": filename,
            "drive_modtime": modtime,
        }

        try:
            matched_targets = find_targets_for_filename(filename, targets, variant_groups)

            if not matched_targets:
                _, comp_nm = compliance.check(filename, args.compliance, args.compliance_category)
                audit_base["compliance"] = comp_nm
                skipped_no_match += 1
                processed[remote_file] = modtime
                audit_row(args.audit_csv, {
                    **audit_base,
                    "share_link": "",
                    "matched_targets": "",
                    "record_ids": "",
                    "action": "SKIP_NO_MATCH",
                    "details": "No Target Name match found in filename",
                    "error": "",
                })
                if args.verbose:
                    print(f"SKIP (no match): {filename}")
                if pbar:
                    pbar.update(1)
                continue

            blocked, comp = compliance.check(filename, args.compliance, args.compliance_category)
            audit_base["compliance"] = comp
            if blocked:
                skipped_noncompliant += 1
                processed[remote_file] = modtime
                audit_row(args.audit_csv, {
                    **audit_base,
                    "matched_targets": ";".join(matched_targets),
                    "action": "SKIP_NONCOMPLIANT",
                    "details": "Filename fails AGEL Data Guidelines; not attached",
                })
                if args.verbose:
                    print(f"SKIP (non-compliant name): {filename} ({comp})")
                if pbar:
                    pbar.update(1)
                continue

            # Map to record IDs
            record_ids = [target_to_record[t] for t in matched_targets if t in target_to_record]

            # Generate share link
            link = rclone_link(rclone_bin, remote_file)

            # For each record, append if missing
            per_file_updates = 0
            per_file_skips_dup = 0

            for rec_id in record_ids:
                # Fetch latest record to avoid clobber if others added attachments
                rec = at.get_record(rec_id)
                fields = rec.get("fields", {})
                existing = fields.get(attachment_field, []) or []
                updated_list, changed = append_attachment_if_missing(existing, link, filename)

                if not changed:
                    per_file_skips_dup += 1
                    continue

                if args.dry_run:
                    per_file_updates += 1
                else:
                    at.patch_record(rec_id, {attachment_field: updated_list})
                    per_file_updates += 1
                    updated_records += 1

            processed[remote_file] = modtime

            action = "DRYRUN_ATTACH" if args.dry_run else "ATTACHED"
            details = (
                f"Matched targets={matched_targets}; "
                f"records={record_ids}; "
                f"new_attachments={per_file_updates}; "
                f"duplicates_skipped={per_file_skips_dup}"
            )

            audit_row(args.audit_csv, {
                **audit_base,
                "share_link": link,
                "matched_targets": ";".join(matched_targets),
                "record_ids": ";".join(record_ids),
                "action": action if per_file_updates > 0 else "SKIP_DUPLICATE",
                "details": details,
                "error": "",
            })

            if args.verbose:
                if per_file_updates > 0:
                    print(f"{'DRY' if args.dry_run else 'OK '} attach: {filename} -> {per_file_updates} record(s)")
                else:
                    print(f"SKIP (duplicate): {filename}")

        except Exception as ex:
            errors += 1
            audit_row(args.audit_csv, {
                **audit_base,
                "share_link": "",
                "matched_targets": "",
                "record_ids": "",
                "action": "ERROR",
                "details": "",
                "error": str(ex),
            })
            if args.verbose:
                eprint(f"ERROR: {filename}: {ex}")

        if pbar:
            pbar.update(1)

    if pbar:
        pbar.close()

    state["processed"] = processed
    save_state(args.state_file, state)

    print(f"\n[{utc_now_iso()}] Sync complete")
    print(f"  Mode: {'DRY RUN' if args.dry_run else 'LIVE'}")
    print(f"  Total files in folder: {len(files)}")
    print(f"  Considered (new/changed): {considered}")
    print(f"  Skipped (unchanged): {skipped_unchanged}")
    print(f"  Skipped (no match): {skipped_no_match}")
    print(f"  Skipped (non-compliant filename): {skipped_noncompliant}")
    print(f"  Updated records: {updated_records if not args.dry_run else '(dry-run)'}")
    print(f"  Errors: {errors}")
    print(f"  Audit CSV: {args.audit_csv}")
    print(f"  State file: {args.state_file}")


if __name__ == "__main__":
    main()
