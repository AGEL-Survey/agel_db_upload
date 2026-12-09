#!/usr/bin/env python3
"""
Mirror the built HST bundle folder into the "AGEL HST Observations" Dataverse dataset.

Local (HST_BUNDLES_DIR, built by make_bundles.py)    Dataverse
  README.txt, AGEL_HST_target_summary.csv        ->  top level
  {obj}.tar.gz                                   ->  top level (Dataverse does not unpack .tar.gz)
  postage_stamps/*.png                           ->  postage_stamps/

One bundle per target keeps the dataset under Harvard's 1,000-file limit. Dataverse counts every file
the dataset has ever held, so a dataset that is over the limit refuses new files. Replacing a file is
allowed, so new files are uploaded as replacements for old (stale) ones.

ALWAYS RUN WITH --dry-run FIRST and check the audit CSV. Without it the run is LIVE.

  --dry-run        show the plan; change nothing locally or on Dataverse
  (no flag)        add / replace / move files in the dataset DRAFT
  --delete-stale   also remove draft files that are not in the bundle folder; when the dataset is
                   over the file limit, new files take the place of these old ones
  --stamps-only    copy the newest stamps (STAMPS_DIR) into HST_DATA_DIR/{obj}/HST/ and stop (no network)
Nothing is ever published; review the draft in the browser.

Settings (.env): HST_BUNDLES_DIR, DATAVERSE_URL, DATAVERSE_API_TOKEN, DATAVERSE_HST_DATASET_PID
                 (--stamps-only: HST_DATA_DIR, STAMPS_DIR)
"""

import argparse
import csv
import json
import os
import re
import shutil
import sys
import time
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

import requests

from . import gui
from .hst_airtable import load_env_file, scan_stamps
from .hst_dataverse import DVError, Dataverse, carry_meta, md5, now

SUMMARY = "AGEL_HST_target_summary.csv"
ROOT_FILES = ("README.txt", SUMMARY)
STAMP_DIR = "postage_stamps"
BUNDLE_SUFFIX = ".tar.gz"
FILE_LIMIT = 1000                                       # Harvard Dataverse, files per dataset
TARGET_RE = re.compile(r"^AGEL\d{6}[+-]\d{6}[A-Z]?$")


def is_stamp_copy(name, obj):
    """A postage stamp ({obj}_..._20arcs_image_L3[_v.MM.DD.YYYY].png), not the pipeline's RGB_image."""
    return bool(re.match(re.escape(obj) + r"_.*\d+arcs_image_L3(_v\.\d{2}\.\d{2}\.\d{4})?\.png$", name))


def dv_dir(path):
    """Dataverse folder names allow only letters, digits, space and _ - . /"""
    return re.sub(r"[^A-Za-z0-9_\-./ ]", "_", path)


def plan_stamps(data_dir, stamps_dir):
    """[(obj, source or None, destination, [older stamp copies])] for every target folder."""
    newest = scan_stamps(stamps_dir)[0]
    out = []
    for tdir in sorted(data_dir.iterdir()):
        if not (tdir.is_dir() and TARGET_RE.match(tdir.name)):
            continue
        src = newest.get(tdir.name.upper())
        hst = tdir / "HST"
        if src is None or not hst.is_dir():
            out.append((tdir.name, None, None, []))
            continue
        dest = hst / src.name
        old = [p for p in sorted(hst.iterdir()) if is_stamp_copy(p.name, tdir.name) and p.name != src.name]
        out.append((tdir.name, src, dest, old))
    return out


def copy_stamps(plan):
    counts = Counter()
    for obj, src, dest, old in plan:
        if src is None:
            counts["no stamp"] += 1
            continue
        if dest.exists() and md5(dest) == md5(src):
            counts["already in place"] += 1
        else:
            tmp = dest.with_name("." + dest.name + ".part")
            shutil.copyfile(src, tmp)
            os.replace(tmp, dest)
            counts["copied"] += 1
        for p in old:
            p.unlink()
            counts["older copies removed"] += 1
    return counts


def build_manifest(bundles_dir, only=None):
    """({(dataverse_folder, filename): local Path}, [files left out])."""
    manifest, excluded = {}, []
    for p in sorted(bundles_dir.rglob("*")):
        rel = p.relative_to(bundles_dir)
        if not p.is_file() or any(part.startswith(".") for part in rel.parts):
            continue
        obj = None
        if len(rel.parts) == 1 and p.name.endswith(BUNDLE_SUFFIX):
            obj = p.name[:-len(BUNDLE_SUFFIX)]
        elif rel.parts[:-1] == (STAMP_DIR,) and p.suffix.lower() == ".png":
            obj = p.name.split("_")[0]
        if obj and TARGET_RE.match(obj):
            if not only or obj.upper() in only:
                manifest[("/".join(rel.parts[:-1]), p.name)] = p
        elif len(rel.parts) == 1 and p.name in ROOT_FILES:
            if not only:
                manifest[("", p.name)] = p
        else:
            excluded.append(str(rel))
    return manifest, excluded


def check_upload_set(bundles_dir):
    """Problems that mean the bundle folder is incomplete or out of date."""
    problems = [f"{name} is missing" for name in ROOT_FILES if not (bundles_dir / name).is_file()]
    problems += [f"{p.name} is unfinished (the build was interrupted)" for p in sorted(bundles_dir.glob("*.part"))]
    if (bundles_dir / SUMMARY).is_file():
        with open(bundles_dir / SUMMARY, newline="", encoding="utf-8") as f:
            listed = {row.get("bundle") for row in csv.DictReader(f)}
        found = {p.name for p in bundles_dir.glob("*" + BUNDLE_SUFFIX) if not p.name.startswith(".")}
        problems += [f"{n} is in the summary table but not in the folder" for n in sorted(listed - found - {None})]
        problems += [f"{n} is in the folder but not in the summary table" for n in sorted(found - listed)]
    return problems


def belongs_to(entry, only):
    """Whether a dataset file is one target's: its bundle, its stamp, or its old per-file folder."""
    folder, name = entry.get("directoryLabel", ""), entry.get("label", "")
    for obj in only:
        if folder.upper().split("/")[0] == dv_dir(obj).upper():
            return True
        if folder == "" and name.upper() == (obj + BUNDLE_SUFFIX).upper():
            return True
        if folder == STAMP_DIR and name.upper().startswith(obj.upper() + "_"):
            return True
    return False


def is_limit_error(ex):
    return ex.status == 400 and "maximum number of files" in ex.text


def files_after(n_remote, plan, delete_stale):
    """Number of files the draft would hold after the run."""
    counts = Counter(action for action, *_ in plan)
    return n_remote + counts["ADD"] - (counts["STALE"] if delete_stale else 0)


class MD5Cache:
    """Hashing ~22 GB is slow, so remember checksums by path, size and modification time."""

    def __init__(self, path):
        self.path = Path(path)
        self.data = json.loads(self.path.read_text()) if self.path.is_file() else {}
        self._new = 0

    def get(self, p):
        st = p.stat()
        hit = self.data.get(str(p))
        if hit and hit[:2] == [st.st_size, st.st_mtime]:
            return hit[2]
        value = md5(p)
        self.data[str(p)] = [st.st_size, st.st_mtime, value]
        self._new += 1
        if self._new % 50 == 0:
            self.save()
        return value

    def save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(self.data))


def remote_md5(entry):
    f = entry.get("dataFile", {})
    return f.get("md5") or f.get("checksum", {}).get("value")


def make_plan(manifest, remote, checksum):
    """[(action, key, local path or None, remote entry or None)].

    SKIP same path and content; REPLACE same path, new content; MOVE same content, new path
    (no re-upload); ADD new; STALE in the dataset but not local.
    Checksums are only computed when a dataset file has the same size.
    """
    unused = {}
    plan, pending = [], []
    for e in remote:
        key = (e.get("directoryLabel", ""), e.get("label", ""))
        unused[e["dataFile"]["id"]] = (key, e)
    by_key = {key: i for i, (key, _) in unused.items()}

    for key, path in sorted(manifest.items()):
        if key in by_key:
            e = unused.pop(by_key[key])[1]
            same = e["dataFile"].get("filesize") == path.stat().st_size and remote_md5(e) == checksum(path)
            plan.append(("SKIP" if same else "REPLACE", key, path, e))
        else:
            pending.append((key, path))

    by_size = defaultdict(list)
    for fid, (_, e) in unused.items():
        by_size[e["dataFile"].get("filesize")].append(fid)
    for key, path in pending:
        candidates = [i for i in by_size.get(path.stat().st_size, []) if i in unused]
        match = next((i for i in candidates if remote_md5(unused[i][1]) == checksum(path)), None)
        if match is None:
            plan.append(("ADD", key, path, None))
        else:
            plan.append(("MOVE", key, path, unused.pop(match)[1]))

    plan += [("STALE", key, None, e) for key, e in sorted(unused.values(), key=lambda v: v[0])]
    return plan


class DatasetClient(Dataverse):
    def _send(self, url, path, meta, params=None):
        """Upload one file. Only 429 is retried: after a gateway error the file may already be
        there, so re-run the command (which compares with the dataset) instead."""
        self.wait_unlocked()
        for attempt in range(5):
            with open(path, "rb") as f:
                r = requests.post(self.server + url, headers=self.h, params=params, timeout=3600,
                                  files={"file": (path.name, f, "application/octet-stream")},
                                  data={"jsonData": json.dumps(meta)})
            if r.status_code == 429 and attempt < 4:
                time.sleep(30 * (attempt + 1))
                continue
            if r.status_code not in (200, 201):
                raise DVError(r.status_code, r.text)
            self.wait_unlocked()
            return

    def add_file(self, folder, path):
        meta = {"tabIngest": "false", **({"directoryLabel": folder} if folder else {})}
        self._send("/api/datasets/:persistentId/add", path, meta, params={"persistentId": self.pid})

    def replace_file(self, entry, folder, path):
        fid = entry["dataFile"]["id"]
        try:
            self._send(f"/api/files/{fid}/replace", path, {**carry_meta(entry, ""), "forceReplace": True})
        except DVError as ex:
            # files that only exist in the draft can't be "replaced": delete + add instead
            if not (ex.status == 400 and re.search(r"publish|draft|released", ex.text, re.I)):
                raise
            self.delete(fid)
            self.add_file(folder, path)

    def swap_file(self, entry, folder, path):
        """Upload path in place of an existing dataset file. Unlike adding, replacing is allowed when the
        dataset is over the file limit. The new file keeps its own name and gets the folder given here."""
        self._send(f"/api/files/{entry['dataFile']['id']}/replace", path,
                   {"forceReplace": True, "tabIngest": "false", "directoryLabel": folder})

    def move_file(self, file_id, folder, name):
        self.wait_unlocked()
        self._call("POST", f"/api/files/{file_id}/metadata",
                   files={"jsonData": (None, json.dumps({"directoryLabel": folder, "label": name}))})


def normalise_pid(pid):
    m = re.search(r"(10\.\d{4,}/[^\s&?#]+)", pid)
    return "doi:" + m.group(1) if m else pid


def stamps_only(args, only):
    data_dir = Path(args.data_dir or os.getenv("HST_DATA_DIR") or "").expanduser()
    stamps_dir = Path(args.stamps_dir or os.getenv("STAMPS_DIR") or "").expanduser()
    for label, d in (("HST_DATA_DIR", data_dir), ("STAMPS_DIR", stamps_dir)):
        if str(d) == "." or not d.is_dir():
            sys.exit(f"Set {label} to an existing folder (got {str(d)!r}).")
    stamp_plan = plan_stamps(data_dir, stamps_dir)
    if only:
        stamp_plan = [s for s in stamp_plan if s[0].upper() in only]
        if not stamp_plan:
            sys.exit("--only matched no target folder.")
    missing = [obj for obj, src, _, _ in stamp_plan if src is None]
    if missing:
        print(f"No postage stamp for: {', '.join(missing)}")
    if args.dry_run:
        pending = sum(1 for _, src, dest, _ in stamp_plan if src and not dest.exists())
        print(f"DRY RUN: {pending} stamp(s) would be copied.")
        return
    for k, v in sorted(copy_stamps(stamp_plan).items()):
        print(f"  {k}: {v}")


def main():
    ap = argparse.ArgumentParser(
        description="Mirror the built HST bundle folder into a Dataverse dataset (draft only).",
        epilog="IMPORTANT: run with --dry-run first and check the audit CSV. Without --dry-run the run is "
               "LIVE: it changes the Dataverse draft.")
    ap.add_argument("--dry-run", action="store_true",
                    help="RUN THIS FIRST. Show what would happen; change nothing.")
    ap.add_argument("--delete-stale", action="store_true",
                    help="Also remove draft files that are not in the bundle folder (before uploading).")
    ap.add_argument("--only", nargs="+", help="Limit to these target names (for a test).")
    ap.add_argument("--bundles-dir", help="Override HST_BUNDLES_DIR.")
    ap.add_argument("--stamps-only", action="store_true",
                    help="Only copy stamps into HST_DATA_DIR/{obj}/HST/; do not contact Dataverse.")
    ap.add_argument("--data-dir", help="Override HST_DATA_DIR (--stamps-only).")
    ap.add_argument("--stamps-dir", help="Override STAMPS_DIR (--stamps-only).")
    ap.add_argument("--env-file", help="Settings file (default: .env or hst_upload.env in the current folder).")
    gui.add_arguments(ap)
    args = ap.parse_args()
    load_env_file(args.env_file)

    if args.stamps_only:
        fields, secrets = [("HST_DATA_DIR", "HST data folder", "dir", True)] + gui.STAMPS_FIELD, []
        if args.data_dir:
            os.environ["HST_DATA_DIR"] = args.data_dir
    else:
        fields = [("HST_BUNDLES_DIR", "HST bundle folder", "dir", True),
                  ("DATAVERSE_URL", "Dataverse server URL", "text", True),
                  ("DATAVERSE_HST_DATASET_PID", "HST dataset DOI (doi:10.7910/DVN/...)", "text", True)]
        secrets = ["DATAVERSE_API_TOKEN"]
        if args.bundles_dir:
            os.environ["HST_BUNDLES_DIR"] = args.bundles_dir
    gui.startup(args, "HST bundles -> Dataverse", fields, secrets,
                note="--delete-stale: draft files not in the bundle folder will be DELETED"
                if args.delete_stale and not args.stamps_only else None)
    only = {o.upper() for o in args.only} if args.only else None
    if args.stamps_only:
        args.data_dir = os.getenv("HST_DATA_DIR")
        stamps_only(args, only)
        return

    given = os.getenv("HST_BUNDLES_DIR")
    bundles_dir = Path(given or "").expanduser()
    if not given or not bundles_dir.is_dir():
        sys.exit(f"Set HST_BUNDLES_DIR to an existing folder (got {given!r}).")
    live = not args.dry_run
    manifest, excluded = build_manifest(bundles_dir, only)
    if only and not manifest:
        sys.exit("--only matched no bundle.")
    problems = check_upload_set(bundles_dir)
    if problems:
        print("Bundle folder problems:\n  " + "\n  ".join(problems[:20]), file=sys.stderr)
        if live:
            sys.exit("Rebuild with make_bundles.py before a live run. Nothing was changed.")

    token = (os.getenv("DATAVERSE_API_TOKEN") or "").strip()
    pid = normalise_pid((os.getenv("DATAVERSE_HST_DATASET_PID") or "").strip())
    if not pid.startswith(("doi:", "hdl:")):
        sys.exit("Set DATAVERSE_HST_DATASET_PID (e.g. doi:10.7910/DVN/XXXXXX).")
    if live and not token:
        sys.exit("A live run needs DATAVERSE_API_TOKEN (or use --dry-run).")
    dv = DatasetClient(os.getenv("DATAVERSE_URL") or "https://dataverse.harvard.edu", token, pid)
    version = ":latest" if token else ":latest-published"
    state, remote = dv.list_files(version)
    n_remote = len(remote)
    if only:
        remote = [e for e in remote if belongs_to(e, only)]

    total = sum(p.stat().st_size for p in manifest.values())
    print(f"[{now()}] {'LIVE' if live else 'DRY RUN'}  {pid} ({version}, state {state})")
    print(f"  local: {len(manifest)} files, {total / 1e9:.1f} GB    dataset: {n_remote} files")
    print("  Comparing (checksums are computed where sizes match)...")
    Path("audit_logs").mkdir(exist_ok=True)
    cache = MD5Cache("audit_logs/md5_cache.json")
    plan = make_plan(manifest, remote, cache.get)
    cache.save()

    after = files_after(n_remote, plan, args.delete_stale)
    over = after > FILE_LIMIT
    n_add = sum(1 for a in plan if a[0] == "ADD")
    swap_mode = args.delete_stale and n_remote + n_add > FILE_LIMIT
    spare = [entry for action, _, _, entry in plan if action == "STALE"] if args.delete_stale else []
    swapped = set()
    if over:
        print(f"  WARNING: the draft would hold {after} files; the limit is {FILE_LIMIT}. "
              + ("Use --delete-stale on a full run." if not args.delete_stale or only else "Check the plan."),
              file=sys.stderr)
    else:
        print(f"  The draft would hold {after} files (limit {FILE_LIMIT}).")
    if swap_mode:
        print(f"  The dataset is over the limit now, so up to {min(n_add, len(spare))} new files will be "
              "uploaded as replacements for stale files (the rest of the stale files are deleted).")

    audit_path = f"audit_logs/hst_dataset_{'live' if live else 'dryrun'}_{datetime.now():%Y-%m-%d_%H%M%S}.csv"
    counts, errors = Counter(), 0
    with open(audit_path, "w", newline="", encoding="utf-8") as fh:
        audit = csv.writer(fh)
        audit.writerow(["timestamp_utc", "action", "dataset_path", "previous_path", "local_file", "bytes", "result"])
        for rel in excluded:
            audit.writerow([now(), "EXCLUDED", "", "", rel, "", ""])
        order = {"SKIP": 0, "MOVE": 1, "REPLACE": 2, "ADD": 3, "STALE": 4}   # deletions last
        for i, (action, (folder, name), path, entry) in enumerate(sorted(plan, key=lambda a: order[a[0]]), 1):
            size = path.stat().st_size if path else entry["dataFile"].get("filesize", 0)
            before = f"{entry.get('directoryLabel', '')}/{entry.get('label', '')}".lstrip("/") if entry else ""
            result = "planned"
            if action == "SKIP":
                result = "unchanged"
            elif live and action == "STALE" and not args.delete_stale:
                result = "kept (no --delete-stale)"
            elif live and over:
                result = "not run (over the file limit)"
            elif live and action == "STALE" and entry["dataFile"]["id"] in swapped:
                result = "replaced by a new file"
            elif live:
                try:
                    if action == "ADD":
                        done = False
                        if not swap_mode:
                            try:
                                dv.add_file(folder, path)
                                done = True
                            except DVError as ex:
                                if not (is_limit_error(ex) and spare):
                                    raise
                                swap_mode = True   # only the first file is uploaded for nothing
                        if not done:
                            if not spare:
                                raise DVError(400, "no stale file left to replace; the dataset is over the file limit")
                            old = spare.pop()
                            dv.swap_file(old, folder, path)
                            swapped.add(old["dataFile"]["id"])
                            before = f"{old.get('directoryLabel', '')}/{old.get('label', '')}".lstrip("/")
                    elif action == "REPLACE":
                        dv.replace_file(entry, folder, path)
                    elif action == "MOVE":
                        dv.move_file(entry["dataFile"]["id"], folder, name)
                    else:
                        dv.delete(entry["dataFile"]["id"])
                    result = "done"
                    print(f"  [{i}/{len(plan)}] {action} {folder}/{name}", flush=True)
                except (DVError, requests.RequestException, OSError) as ex:
                    errors += 1
                    result = f"ERROR {str(ex)[:300]}"
                    print(f"  ERROR {folder}/{name}: {ex}", file=sys.stderr)
            counts[action] += 1
            counts[action + "_bytes"] += size
            audit.writerow([now(), action, f"{folder}/{name}".lstrip("/"), before, str(path or ""), size, result])
            fh.flush()

    print("\nSummary:")
    for a in ("SKIP", "MOVE", "REPLACE", "ADD", "STALE"):
        print(f"  {a:<8} {counts[a]:6d} files {counts[a + '_bytes'] / 1e9:8.1f} GB")
    if swapped:
        print(f"  {len(swapped)} of the added files took the place of stale files (counted under STALE too)")
    print(f"  left out locally: {len(excluded)}; errors: {errors}")
    print(f"  Audit log: {audit_path}")
    if live and over:
        sys.exit("Nothing was changed: the result would exceed the file limit.")
    if live:
        print("\nChanges are in the DRAFT. Review it on Dataverse, then Publish yourself.")
        if errors:
            sys.exit("Some files failed; run the same command again to retry them.")


if __name__ == "__main__":
    main()
