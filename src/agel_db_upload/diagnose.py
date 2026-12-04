#!/usr/bin/env python3
"""
Diagnose why writes to an Airtable attachment field fail. Changes NO data:
the write test re-saves the field with exactly the attachments it already has.

    agel-upload-diagnose AGEL000316-334804A
"""
import os
import sys
from pathlib import Path

import requests
from dotenv import load_dotenv


def main():
    for name in (".env", "hst_upload.env"):
        if (Path.cwd() / name).is_file():
            load_dotenv(Path.cwd() / name)
    try:
        pat, base, table = os.environ["AIRTABLE_PAT"], os.environ["AIRTABLE_BASE_ID"], os.environ["AIRTABLE_TABLE"]
    except KeyError as e:
        sys.exit(f"Missing environment variable {e}; create a .env file in the current folder.")
    target = os.getenv("AIRTABLE_TARGET_FIELD", "objname")
    field = os.getenv("AIRTABLE_ATTACHMENT_FIELD", "HST Imaging")
    obj = sys.argv[1] if len(sys.argv) > 1 else "AGEL000316-334804A"
    H = {"Authorization": f"Bearer {pat}", "Content-Type": "application/json"}
    T = f"https://api.airtable.com/v0/{base}/{requests.utils.quote(table, safe='')}"

    def show(label, r):
        print(f"\n[{label}] HTTP {r.status_code}")
        print("  " + r.text[:400])

    # 1. Who is the token, and what can it do?
    show("1. whoami (token owner + scopes)", requests.get("https://api.airtable.com/v0/meta/whoami", headers=H, timeout=60))

    # 2. Find the record
    r = requests.get(T, headers=H, timeout=60,
                     params={"filterByFormula": f"{{{target}}}='{obj}'", "fields[]": [target, field]})
    show("2. find record", r)
    recs = r.json().get("records", []) if r.ok else []
    if not recs:
        sys.exit("Record not found; stopping.")
    rec = recs[0]
    atts = rec["fields"].get(field) or []
    print(f"  record {rec['id']} has {len(atts)} attachment(s) in '{field}'")

    # 3. No-op write to the attachment field
    show("3. no-op write to the attachment field (normal API)",
         requests.patch(f"{T}/{rec['id']}", headers=H, timeout=60,
                        json={"fields": {field: [{"id": a["id"]} for a in atts]}}))

    # 4. No-op write to the plain-text target field
    show("4. no-op write to the target field (normal API)",
         requests.patch(f"{T}/{rec['id']}", headers=H, timeout=60,
                        json={"fields": {target: rec["fields"].get(target)}}))

    print("\nShare the output above when asking for help (it contains no secrets).")


if __name__ == "__main__":
    main()
