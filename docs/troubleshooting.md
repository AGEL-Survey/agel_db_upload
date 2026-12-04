# Troubleshooting

**Airtable 401/403** – token missing scopes, not granted access to the base, or wrong base/table id. Run `agel-upload-diagnose <objname>`; it prints the token's scopes and performs harmless no-op writes.

**Uploads fail but reads work** – check the attachment field is a real *Attachment* field (not computed) and the token has `data.records:write`.

**Rate limits** – the HST tools throttle to Airtable's 5 requests/second and back off on HTTP 429.

**Attachments from drive-sync don't appear** – Airtable can't fetch the link; your Drive may block public links.

**`rclone not found`** – install it or set `RCLONE_BIN` to the full path.

**Dataverse "dataset locked"** – the tool waits for locks to clear; re-run if it times out.
