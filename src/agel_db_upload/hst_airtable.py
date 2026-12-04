#!/usr/bin/env python3
"""
Local HST postage stamps -> Airtable attachment field (direct upload, no Drive/rclone).

What it does
- Scans STAMPS_DIR (top level only; subfolders like archive/ and run folders are ignored)
  for files named  {objname}_{anything}.png , usually ..._image_L3_v.MM.DD.YYYY.png
- Keeps only the NEWEST file per objname: the latest v.MM.DD.YYYY date wins; a file with no
  date counts as older than any dated one; ties go to the most recently modified file.
- Matches objname to the target field (default: objname). The stamp also goes to sibling
  records of the same system (…A -> …B, …C), like the old Drive sync did; --no-variants turns
  that off. If an objname appears on more than one record, all of them get it.
- Uploads the PNG straight from disk with Airtable's uploadAttachment endpoint
  (base64, <= 5 MB per file; nothing needs a public URL).
- ONE IMAGE PER RECORD: after the upload, everything else in the attachment field is removed,
  so the field holds only the newest stamp.
- A record whose field already holds exactly that one file is skipped. If it holds that file
  plus extras, the extras are removed without re-uploading.

Safety
- --dry-run makes no writes. Add --catalog-csv <export.csv> to dry-run against a CSV export
  of the table without needing a token at all.
- The new file is uploaded BEFORE anything old is removed, so a failed upload never leaves
  a record emptier than it was.
- Every decision is written to an audit CSV.

Usage
  agel-upload-airtable --dry-run --catalog-csv Parent_Catalogue.csv
  agel-upload-airtable --dry-run
  agel-upload-airtable
"""

import argparse
import base64
import csv
import os
import re
import sys
import time
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

try:
    from dotenv import load_dotenv
except ImportError:
    load_dotenv = None


def load_env_file(explicit=None):
    """Load settings from --env-file, else .env or hst_upload.env in the current folder."""
    cwd = Path.cwd()
    candidates = [Path(explicit).expanduser()] if explicit else [
        cwd / n for n in (".env", "hst_upload.env")]
    for c in candidates:
        if c.is_file():
            if load_dotenv is None:
                sys.exit(f"Found {c} but python-dotenv isn't installed: pip install python-dotenv")
            load_dotenv(c, override=False)
            print(f"Settings loaded from {c}")
            return
    if explicit:
        sys.exit(f"--env-file not found: {explicit}")
    print("No .env or hst_upload.env found; using environment variables / command-line options only.")

from . import compliance, gui

try:
    from tqdm import tqdm
except ImportError:
    tqdm = None

STAMP_RE = re.compile(r"^(?P<obj>AGEL\d{6}[+-]\d{6}[A-Z])_(?P<rest>.+)\.png$", re.IGNORECASE)
DATE_RE = re.compile(r"_v\.(?P<m>\d{2})\.(?P<d>\d{2})\.(?P<y>\d{4})\.png$", re.IGNORECASE)
MAX_UPLOAD_BYTES = 5 * 1024 * 1024
REQUEST_GAP_S = 0.22  # Airtable allows 5 requests/sec per base


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


# ---------------------------------------------------------------- local files

def scan_stamps(stamps_dir: Path):
    """Return ({objname: newest Path}, [ignored filenames], {objname: [older filenames]})."""
    by_obj = defaultdict(list)
    ignored = []
    for p in sorted(stamps_dir.iterdir()):
        if not p.is_file() or p.name.startswith("."):
            continue
        m = STAMP_RE.match(p.name)
        if not m:
            ignored.append(p.name)
            continue
        d = DATE_RE.search(p.name)
        date = (int(d["y"]), int(d["m"]), int(d["d"])) if d else (0, 0, 0)  # undated = oldest
        by_obj[m["obj"].upper()].append((date, p.stat().st_mtime, p))
    newest, superseded = {}, {}
    for obj, items in by_obj.items():
        items.sort()
        newest[obj] = items[-1][2]
        superseded[obj] = [i[2].name for i in items[:-1]]
    return newest, ignored, superseded


# ---------------------------------------------------------------- Airtable

class Airtable:
    def __init__(self, pat, base_id, table, target_field, attach_field, attach_field_id=None, timeout=120):
        import requests  # imported here so offline dry-runs don't need it
        self.rq = requests
        self.base_id, self.table = base_id, table
        self.target_field, self.attach_field = target_field, attach_field
        self.attach_field_id = attach_field_id  # fld... ; used for the upload URL if given
        self.timeout = timeout
        self.h = {"Authorization": f"Bearer {pat}", "Content-Type": "application/json"}
        self._last = 0.0

    def _call(self, method, url, **kw):
        for attempt in range(6):
            gap = time.time() - self._last
            if gap < REQUEST_GAP_S:
                time.sleep(REQUEST_GAP_S - gap)
            self._last = time.time()
            r = self.rq.request(method, url, headers=self.h, timeout=self.timeout, **kw)
            if r.status_code == 429:
                time.sleep(30)  # Airtable asks for a 30 s back-off
                continue
            if r.status_code >= 500 and attempt < 5:
                time.sleep(2 ** attempt)
                continue
            if not r.ok:
                raise RuntimeError(f"{method} {url} -> {r.status_code}: {r.text[:500]}")
            return r.json()
        raise RuntimeError(f"{method} {url} -> gave up after retries")

    def _table_url(self, suffix=""):
        t = self.rq.utils.quote(self.table, safe="")
        return f"https://api.airtable.com/v0/{self.base_id}/{t}" + (f"/{suffix}" if suffix else "")

    def list_records(self):
        out, offset = [], None
        while True:
            params = {"pageSize": 100, "fields[]": [self.target_field, self.attach_field]}
            if offset:
                params["offset"] = offset
            data = self._call("GET", self._table_url(), params=params)
            for rec in data.get("records", []):
                f = rec.get("fields", {})
                out.append({
                    "id": rec["id"],
                    "target": str(f.get(self.target_field, "")).strip(),
                    "attachments": f.get(self.attach_field) or [],
                })
            offset = data.get("offset")
            if not offset:
                return out

    def get_attachments(self, rec_id):
        f = self._call("GET", self._table_url(rec_id)).get("fields", {})
        return f.get(self.attach_field) or []

    def upload(self, rec_id, path: Path):
        field = self.attach_field_id or self.rq.utils.quote(self.attach_field, safe="")
        url = f"https://content.airtable.com/v0/{self.base_id}/{rec_id}/{field}/uploadAttachment"
        body = {
            "contentType": "image/png",
            "filename": path.name,
            "file": base64.b64encode(path.read_bytes()).decode("ascii"),
        }
        return self._call("POST", url, json=body)

    def set_attachments(self, rec_id, keep_ids):
        body = {"fields": {self.attach_field: [{"id": i} for i in keep_ids]}}
        return self._call("PATCH", self._table_url(rec_id), json=body)


def records_from_csv(csv_path, target_field, attach_field):
    """Read a CSV export of the table, for token-free dry runs."""
    recs = []
    with open(csv_path, newline="", encoding="utf-8-sig") as f:
        for i, row in enumerate(csv.DictReader(f)):
            raw = row.get(attach_field, "") or ""
            # CSV exports look like "name.png (https://...),other.png (https://...)"
            names = re.findall(r"([^,]+?\.\w+) \(https?://", raw)
            recs.append({
                "id": row.get("record-id") or f"csvrow{i + 2}",
                "target": (row.get(target_field) or "").strip(),
                "attachments": [{"id": None, "filename": n.strip()} for n in names],
            })
    return recs


# ---------------------------------------------------------------- main

def main():
    ap = argparse.ArgumentParser(description="Upload newest local HST stamps into an Airtable attachment field.")
    ap.add_argument("--stamps-dir", default=os.getenv("STAMPS_DIR"), help="Folder of PNGs (or STAMPS_DIR in .env)")
    ap.add_argument("--dry-run", action="store_true", help="Show what would happen; write nothing.")
    ap.add_argument("--catalog-csv", help="Dry-run against a CSV export instead of the live table (no token needed).")
    ap.add_argument("--no-variants", action="store_true",
                    help="Only attach to the exact objname. By default a stamp for ...A also goes to ...B, ...C "
                         "(same lens system), matching how the table is filled now.")
    ap.add_argument("--only", nargs="*", help="Limit to these objnames (handy for a 1-2 record test).")
    ap.add_argument("--audit-csv", default=None,
                    help="Audit log path (default: audit_logs/hst_upload_<table>_<dryrun|live>_<timestamp>.csv)")
    ap.add_argument("--env-file", help="Settings file (default: .env or hst_upload.env in the current folder).")
    compliance.add_arguments(ap)
    gui.add_arguments(ap)
    args = ap.parse_args()
    load_env_file(args.env_file)
    gui.startup(args, "HST stamps -> Airtable", gui.AIRTABLE_FIELDS + gui.STAMPS_FIELD, ["AIRTABLE_PAT"], defaults=gui.HST_DEFAULTS)
    if not args.stamps_dir:
        args.stamps_dir = os.getenv("STAMPS_DIR")

    target_field = os.getenv("AIRTABLE_TARGET_FIELD", "objname")
    attach_field = os.getenv("AIRTABLE_ATTACHMENT_FIELD", "HST Imaging")
    if not args.stamps_dir:
        sys.exit("Set --stamps-dir or STAMPS_DIR.")
    stamps_dir = Path(args.stamps_dir).expanduser()
    if not stamps_dir.is_dir():
        sys.exit(f"Not a folder: {stamps_dir}")

    offline = bool(args.catalog_csv)
    dry = args.dry_run or offline
    at = None
    if offline:
        records = records_from_csv(args.catalog_csv, target_field, attach_field)
    else:
        need = ["AIRTABLE_PAT", "AIRTABLE_BASE_ID", "AIRTABLE_TABLE"]
        missing = [k for k in need if not os.getenv(k)]
        if missing:
            sys.exit("Missing in .env / environment: " + ", ".join(missing))
        at = Airtable(os.environ["AIRTABLE_PAT"], os.environ["AIRTABLE_BASE_ID"],
                      os.environ["AIRTABLE_TABLE"], target_field, attach_field,
                      attach_field_id=(os.getenv("AIRTABLE_ATTACHMENT_FIELD_ID") or "").strip() or None)
        print("Loading records from Airtable...")
        records = at.list_records()

    by_target = defaultdict(list)
    by_system = defaultdict(list)  # objname minus last letter -> records
    for r in records:
        if r["target"]:
            by_target[r["target"].upper()].append(r)
            by_system[r["target"].upper()[:-1]].append(r)

    newest, ignored, superseded = scan_stamps(stamps_dir)
    if args.only:
        wanted = {o.upper() for o in args.only}
        newest = {k: v for k, v in newest.items() if k in wanted}

    if not args.audit_csv:
        table_tag = "csv-export" if offline else re.sub(r"[^A-Za-z0-9]+", "-", os.getenv("AIRTABLE_TABLE", "table")).strip("-")
        stamp = datetime.now().strftime("%Y-%m-%d_%H%M%S")
        Path("audit_logs").mkdir(exist_ok=True)
        args.audit_csv = f"audit_logs/hst_upload_{table_tag}_{'dryrun' if dry else 'live'}_{stamp}.csv"
    print(f"[{now()}] {'DRY RUN' if dry else 'LIVE'}{' (from CSV export)' if offline else ''}")
    print(f"  Folder: {stamps_dir}")
    print(f"  Field:  '{attach_field}'  matched on '{target_field}'  mode: one image per record (newest)")
    print(f"  {len(newest)} objects with stamps; {sum(map(len, superseded.values()))} older versions skipped; "
          f"{len(ignored)} non-stamp file(s) ignored: {ignored}")

    audit_new = not Path(args.audit_csv).exists()
    audit_f = open(args.audit_csv, "a", newline="", encoding="utf-8")
    audit = csv.writer(audit_f)
    if audit_new:
        audit.writerow(["timestamp_utc", "dry_run", "objname", "file", "record_id", "action", "removed", "error", "compliance"])

    comp = ""

    def write_audit(row):
        audit.writerow(row + [comp])

    counts = defaultdict(int)
    for name in ignored:  # files that are not recognised stamps are never uploaded, but are still checked and logged
        blocked, comp = compliance.check(name, args.compliance, args.compliance_category)
        counts["skipped: not a recognised stamp name"] += 1
        write_audit([now(), dry, "", name, "", "SKIP_NONCOMPLIANT" if blocked else "SKIP_NOT_A_STAMP", "",
                     "filename does not match {objname}_*.png"])
    comp = ""
    items = sorted(newest.items())
    it = tqdm(items, unit="obj") if (tqdm and not offline) else items
    for obj, path in it:
        blocked, comp = compliance.check(path.name, args.compliance, args.compliance_category, target_name=obj)
        if comp:
            counts["filenames with compliance findings"] += 1
        if blocked:
            counts["skipped: non-compliant filename"] += 1
            write_audit([now(), dry, obj, path.name, "", "SKIP_NONCOMPLIANT", "", ""])
            continue
        recs = by_target.get(obj, [])
        if recs and not args.no_variants:
            recs = by_system.get(obj[:-1], recs)
        if not recs:
            counts["no matching record"] += 1
            write_audit([now(), dry, obj, path.name, "", "SKIP_NO_RECORD", "", ""])
            continue
        if path.stat().st_size > MAX_UPLOAD_BYTES:
            counts["too large (>5 MB)"] += 1
            write_audit([now(), dry, obj, path.name, "", "SKIP_TOO_LARGE", "", ""])
            continue
        for rec in recs:
            existing = rec["attachments"]
            same = [a for a in existing if (a.get("filename") or "") == path.name]
            others = [a for a in existing if (a.get("filename") or "") != path.name]
            removed_names = ";".join(a.get("filename", "") for a in others)
            if same and len(existing) == 1:
                counts["already up to date"] += 1
                write_audit([now(), dry, obj, path.name, rec["id"], "SKIP_UP_TO_DATE", "", ""])
                continue
            if same:
                action = "CLEANUP"      # newest already there, just drop the extras
            elif existing:
                action = "REPLACE"
            else:
                action = "ADD"
            if dry:
                counts[f"would {action.lower()}"] += 1
                write_audit([now(), True, obj, path.name, rec["id"], f"DRYRUN_{action}", removed_names, ""])
                continue
            try:
                if action != "CLEANUP":
                    at.upload(rec["id"], path)
                if existing:
                    # Re-read so we keep exactly one copy of the newest file and drop everything else
                    current = at.get_attachments(rec["id"])
                    keepers = [a for a in current if (a.get("filename") or "") == path.name]
                    keep = keepers[-1:]  # the most recent copy if somehow there are two
                    if len(current) != len(keep):
                        at.set_attachments(rec["id"], [a["id"] for a in keep])
                counts[{"ADD": "added", "REPLACE": "replaced", "CLEANUP": "cleaned up"}[action]] += 1
                write_audit([now(), False, obj, path.name, rec["id"], action, removed_names, ""])
            except Exception as ex:
                counts["errors"] += 1
                write_audit([now(), False, obj, path.name, rec["id"], "ERROR", "", str(ex)[:500]])
                print(f"\nERROR {obj}: {ex}", file=sys.stderr)
    audit_f.close()

    print("\nSummary:")
    for k, v in sorted(counts.items()):
        print(f"  {k}: {v}")
    print(f"  Audit log: {args.audit_csv}")


if __name__ == "__main__":
    main()
