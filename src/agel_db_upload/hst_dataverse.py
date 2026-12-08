#!/usr/bin/env python3
"""
Local HST postage stamps -> Harvard Dataverse dataset (companion to hst_airtable module).

Goal: the dataset ends up with exactly ONE stamp per target, and it is the newest local version.

Per target (objname), comparing the newest local file with the stamp(s) already in the dataset:
  - same filename already there ............ SKIP (up to date); any extra stamps for that target are deleted
  - older stamp(s) there (dated or undated) . REPLACE the newest-looking one with the local file
                                              (keeps Dataverse's file history linked), delete any extras
  - local file is byte-identical to the
    existing one but named differently ...... RENAME the existing file (Dataverse refuses identical replacements)
  - nothing there .......................... ADD
  - dataset already has a NEWER date ....... SKIP and warn
Existing files without a v.MM.DD.YYYY date count as older than any dated file.
Files in the dataset that aren't stamps (README etc.) are never touched.
Description, file path (directoryLabel), tags and restriction are copied from the replaced file,
because Dataverse's replace does not carry them over.

Everything lands in the dataset's DRAFT version. Nothing is published: review the draft in the
browser and click Publish yourself.

Settings (same env file as the Airtable script):
  STAMPS_DIR=/path/to/HST_postage_stamps
  DATAVERSE_URL=https://dataverse.harvard.edu
  DATAVERSE_API_TOKEN=xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx
  DATAVERSE_DATASET_PID=doi:10.7910/DVN/XXXXXX
  DATAVERSE_DIRECTORY_LABEL=            # optional folder for NEW files; default = where existing stamps live

Usage
  agel-upload-dataverse --dry-run
  agel-upload-dataverse --only AGEL000316-334804A
  agel-upload-dataverse
"""

import argparse
import csv
import hashlib
import json
import os
import re
import sys
import time
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

from . import compliance, gui
from .hst_airtable import DATE_RE, load_env_file, scan_stamps  # shared helpers

import requests

OBJ_RE = re.compile(r"^(?P<obj>AGEL\d{6}[+-]\d{6}[A-Z])_.+\.png$", re.IGNORECASE)
REQUEST_GAP_S = 0.5


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def file_date(name):
    d = DATE_RE.search(name or "")
    return (int(d["y"]), int(d["m"]), int(d["d"])) if d else (0, 0, 0)


def md5(path: Path):
    h = hashlib.md5()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


class Dataverse:
    def __init__(self, server, token, pid, timeout=300):
        self.server, self.pid, self.timeout = server.rstrip("/"), pid, timeout
        # Harvard Dataverse answers 403 to the default python-requests User-Agent
        self.h = {"User-Agent": "agel-db-upload", **({"X-Dataverse-key": token} if token else {})}
        self.dataset_id = None
        self._last = 0.0

    def _call(self, method, path, ok=(200, 201), **kw):
        for attempt in range(5):
            gap = time.time() - self._last
            if gap < REQUEST_GAP_S:
                time.sleep(REQUEST_GAP_S - gap)
            self._last = time.time()
            r = requests.request(method, self.server + path, headers=self.h, timeout=self.timeout, **kw)
            if r.status_code in (429, 502, 503, 504) and attempt < 4:
                time.sleep(5 * (attempt + 1))
                continue
            if r.status_code not in ok:
                raise DVError(r.status_code, r.text)
            return r.json() if r.text else {}
        raise DVError(0, "gave up after retries")

    def list_files(self, version):
        data = self._call("GET", f"/api/datasets/:persistentId/versions/{version}",
                          params={"persistentId": self.pid})["data"]
        self.dataset_id = data.get("datasetId")
        return data.get("versionState"), data.get("files", [])

    def wait_unlocked(self, max_wait=600):
        if not self.dataset_id:
            return
        t0 = time.time()
        while time.time() - t0 < max_wait:
            locks = self._call("GET", f"/api/datasets/{self.dataset_id}/locks").get("data", [])
            if not locks:
                return
            time.sleep(3)
        raise DVError(0, f"dataset still locked after {max_wait}s")

    def add(self, path: Path, meta: dict):
        self.wait_unlocked()
        with open(path, "rb") as f:
            out = self._call("POST", "/api/datasets/:persistentId/add", params={"persistentId": self.pid},
                             files={"file": (path.name, f, "image/png")}, data={"jsonData": json.dumps(meta)})
        self.wait_unlocked()
        return out

    def replace(self, file_id, path: Path, meta: dict):
        self.wait_unlocked()
        with open(path, "rb") as f:
            out = self._call("POST", f"/api/files/{file_id}/replace",
                             files={"file": (path.name, f, "image/png")},
                             data={"jsonData": json.dumps({**meta, "forceReplace": True})})
        self.wait_unlocked()
        return out

    def rename(self, file_id, new_label, meta: dict):
        self.wait_unlocked()
        return self._call("POST", f"/api/files/{file_id}/metadata",
                          files={"jsonData": (None, json.dumps(
                              {**{k: v for k, v in meta.items() if k != "tabIngest"}, "label": new_label}))})

    def delete(self, file_id):
        self.wait_unlocked()
        return self._call("DELETE", f"/api/files/{file_id}", ok=(200, 204))


class DVError(Exception):
    def __init__(self, status, text):
        super().__init__(f"HTTP {status}: {text[:400]}")
        self.status, self.text = status, text or ""


def carry_meta(entry, default_dir):
    """Metadata to keep when replacing/adding (Dataverse's replace drops it otherwise)."""
    meta = {"tabIngest": "false"}
    if entry:
        if entry.get("description"):
            meta["description"] = entry["description"]
        if entry.get("directoryLabel"):
            meta["directoryLabel"] = entry["directoryLabel"]
        if entry.get("categories"):
            meta["categories"] = entry["categories"]
        meta["restrict"] = "true" if entry.get("restricted") else "false"
    elif default_dir:
        meta["directoryLabel"] = default_dir
    return meta


def main():
    ap = argparse.ArgumentParser(description="Keep one newest HST stamp per target in a Dataverse dataset.")
    ap.add_argument("--dry-run", action="store_true", help="Show the plan; change nothing.")
    ap.add_argument("--only", nargs="*", help="Limit to these objnames (for a 1-2 target test).")
    ap.add_argument("--stamps-dir")
    ap.add_argument("--env-file", help="Settings file (default: .env or hst_upload.env in the current folder).")
    ap.add_argument("--audit-csv")
    compliance.add_arguments(ap)
    gui.add_arguments(ap)
    args = ap.parse_args()
    load_env_file(args.env_file)
    gui.startup(args, "HST stamps -> Dataverse", gui.DATAVERSE_FIELDS + gui.STAMPS_FIELD, ["DATAVERSE_API_TOKEN"], defaults=gui.HST_DEFAULTS)

    stamps_dir = Path(args.stamps_dir or os.getenv("STAMPS_DIR", "")).expanduser()
    server = os.getenv("DATAVERSE_URL", "https://dataverse.harvard.edu")
    token = (os.getenv("DATAVERSE_API_TOKEN") or "").strip()
    pid = (os.getenv("DATAVERSE_DATASET_PID") or "").strip()
    # Accept "https://doi.org/10.7910/DVN/X", "10.7910/DVN/X", a dataset page URL, or "doi:10.7910/DVN/X"
    m = re.search(r"(10\.\d{4,}/[^\s&?#]+)", pid)
    if m:
        pid = "doi:" + m.group(1)
    elif re.fullmatch(r"DVN/\w+", pid) and "dataverse.harvard.edu" in server:
        pid = "doi:10.7910/" + pid  # Harvard Dataverse's DOI prefix
    if not pid.startswith(("doi:", "hdl:")):
        sys.exit(f"DATAVERSE_DATASET_PID doesn't look like a DOI: {pid!r} (expected doi:10.7910/DVN/XXXXXX)")
    if not stamps_dir.is_dir():
        sys.exit(f"STAMPS_DIR is not a folder: {stamps_dir}")
    if not pid:
        sys.exit("Set DATAVERSE_DATASET_PID (e.g. doi:10.7910/DVN/XXXXXX) in hst_upload.env")
    if not token and not args.dry_run:
        sys.exit("Set DATAVERSE_API_TOKEN in hst_upload.env (a dry run works without it, against the published version).")

    dv = Dataverse(server, token, pid)
    version = ":latest" if token else ":latest-published"
    state, files = dv.list_files(version)

    # Group existing stamps in the dataset by objname
    existing = defaultdict(list)
    for e in files:
        m = OBJ_RE.match(e.get("label", ""))
        if m:
            existing[m["obj"].upper()].append(e)
    dirs = Counter(e.get("directoryLabel", "") for v in existing.values() for e in v)
    default_dir = os.getenv("DATAVERSE_DIRECTORY_LABEL") or (dirs.most_common(1)[0][0] if dirs else "")

    newest, ignored, superseded = scan_stamps(stamps_dir)
    if args.only:
        wanted = {o.upper() for o in args.only}
        newest = {k: v for k, v in newest.items() if k in wanted}

    dry = args.dry_run
    if not args.audit_csv:
        Path("audit_logs").mkdir(exist_ok=True)
        args.audit_csv = f"audit_logs/dataverse_{'dryrun' if dry else 'live'}_{datetime.now():%Y-%m-%d_%H%M%S}.csv"

    print(f"[{now()}] {'DRY RUN' if dry else 'LIVE'}  dataset {pid} ({version}, state {state})")
    print(f"  Folder: {stamps_dir}")
    print(f"  {len(newest)} local targets (newest version each); {len(existing)} targets already in dataset; "
          f"default file path for new files: '{default_dir or '(top level)'}'")

    counts = Counter()
    orphans = []
    with open(args.audit_csv, "w", newline="", encoding="utf-8") as fh:
        audit = csv.writer(fh)
        comp = ""

        def write_audit(row):
            audit.writerow(row + [comp])

        audit.writerow(["timestamp_utc", "dry_run", "objname", "local_file", "action",
                        "dataset_file_before", "removed_extras", "error", "compliance"])
        for name in ignored:  # files that are not recognised stamps are never uploaded, but are still checked and logged
            blocked, comp = compliance.check(name, args.compliance, args.compliance_category)
            counts["skipped: not a recognised stamp name"] += 1
            write_audit([now(), dry, "", name, "SKIP_NONCOMPLIANT" if blocked else "SKIP_NOT_A_STAMP", "", "",
                         "filename does not match {objname}_*.png"])
        comp = ""
        for obj, path in sorted(newest.items()):
            blocked, comp = compliance.check(path.name, args.compliance, args.compliance_category, target_name=obj)
            if comp:
                counts["filenames with compliance findings"] += 1
            if blocked:
                counts["skipped: non-compliant filename"] += 1
                write_audit([now(), dry, obj, path.name, "SKIP_NONCOMPLIANT", "", "", ""])
                print(f"  NON-COMPLIANT {obj}: {path.name} ({comp}); skipped")
                continue
            have = sorted(existing.get(obj, []), key=lambda e: file_date(e.get("label")))
            local_date = file_date(path.name)
            same = [e for e in have if e.get("label") == path.name]
            newer = [e for e in have if file_date(e.get("label")) > local_date]

            if newer and not same:
                action, keep = "SKIP_DATASET_NEWER", None
            elif same:
                keep = same[-1]
                action = "SKIP_UP_TO_DATE" if len(have) == 1 else "CLEANUP_EXTRAS"
            elif have:
                keep = have[-1]  # newest-looking existing stamp gets replaced; the rest are extras
                local_md5 = md5(path)
                existing_md5 = (keep.get("dataFile", {}).get("md5")
                                or keep.get("dataFile", {}).get("checksum", {}).get("value"))
                action = "RENAME_IDENTICAL" if existing_md5 == local_md5 else "REPLACE"
            else:
                action, keep = "ADD", None

            extras = [e for e in have if keep is not None and e is not keep] if action != "SKIP_DATASET_NEWER" else []
            before = ";".join(e.get("label", "") for e in have)
            extra_names = ";".join(e.get("label", "") for e in extras)

            if action == "SKIP_DATASET_NEWER":
                print(f"  WARNING {obj}: dataset has a newer stamp than local ({before}); left alone")
            if dry or action in ("SKIP_UP_TO_DATE", "SKIP_DATASET_NEWER"):
                counts[("would " if dry and not action.startswith("SKIP") else "") + action.lower()] += 1
                write_audit([now(), dry, obj, path.name, action, before, extra_names, ""])
                continue

            try:
                fid = keep["dataFile"]["id"] if keep else None
                meta = carry_meta(keep, default_dir)
                if action == "ADD":
                    dv.add(path, meta)
                elif action == "REPLACE":
                    try:
                        dv.replace(fid, path, meta)
                    except DVError as ex:
                        # Files that only exist in the draft can't be "replaced": delete + add instead
                        if ex.status == 400 and re.search(r"publish|draft|released", ex.text, re.I):
                            dv.delete(fid)
                            dv.add(path, meta)
                            action = "REPLACE_VIA_DELETE_ADD"
                        else:
                            raise
                elif action == "RENAME_IDENTICAL":
                    dv.rename(fid, path.name, meta)
                for e in extras:
                    dv.delete(e["dataFile"]["id"])
                counts[action.lower()] += 1
                write_audit([now(), False, obj, path.name, action, before, extra_names, ""])
            except Exception as ex:
                counts["errors"] += 1
                write_audit([now(), False, obj, path.name, "ERROR", before, extra_names, str(ex)[:500]])
                print(f"  ERROR {obj}: {ex}", file=sys.stderr)

        # Report dataset stamps with no local counterpart (left untouched)
        comp = ""
        orphans = sorted(set(existing) - set(newest)) if not args.only else []
        for obj in orphans:
            write_audit([now(), dry, obj, "", "NOT_IN_LOCAL_FOLDER",
                            ";".join(e.get("label", "") for e in existing[obj]), "", ""])

    print("\nSummary:")
    for k, v in sorted(counts.items()):
        print(f"  {k}: {v}")
    if orphans:
        print(f"  in dataset but not in local folder (left alone): {len(orphans)}")
    print(f"  Audit log: {args.audit_csv}")
    if not dry and sum(v for k, v in counts.items() if not k.startswith("skip")):
        print("\nChanges are in the dataset's DRAFT. Review it on Dataverse, then click Publish.")


if __name__ == "__main__":
    main()
