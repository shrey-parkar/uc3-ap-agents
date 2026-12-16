# Phases 4 and 5: sign-in, users, mock systems, upload page, intake gate

## What was built

| Part | Where | What it does |
|---|---|---|
| Sign-in | `services/api/app/security.py`, `routes.py` | bcrypt passwords (12+ characters), lockout after 5 failures for 15 minutes, 8-hour signed sessions (JWT), the same answer for unknown users and wrong passwords, every attempt in `audit.audit_events` |
| Users (admin) | `routes.py`, web page **Users** | set a password (also activates the account), deactivate, unlock |
| Roles | `require(...)` in `security.py` | staff upload for their own outlet only; admin uploads for a chosen outlet; accountants and owner see files, cannot upload; only admin manages users |
| Intake gate | `services/api/app/gate.py` | 14 checks by content, not by file name (table below) |
| Intake | `services/api/app/intake.py` | hash claim, duplicates, blob written once, queue message |
| Mock accounting | `services/mock/` (`/suppliers`, `/suppliers/{id}`, `/suppliers/match`, `/suppliers/by-trn/{trn}`, `/suppliers/{id}/invoices`, `/suppliers/{id}/payments`) | read-only, internal only |
| Mock stock | `services/mock/` (`/grns?supplier_id=&from=&to=`) | GRNs with their lines, internal only |
| Website | `services/web/app/` (React + Vite), served by nginx | Sign in · Upload · Uploaded files · Users · My account. nginx passes `/api/…` to ap-api, so the browser only talks to one address |
| Settings | `db/migrations/V010__phase4_settings.sql` | `login_max_failed`, `login_lock_minutes`, `session_hours` (still 20 tables) |

## The intake gate

| # | Check | Result |
|---|---|---|
| 1 | System file (Thumbs.db, .DS_Store …) | ignored (`junk`) |
| 2 | Empty file | `empty_or_too_small` |
| 3 | Over 10 MB | `too_large` |
| 4 | Content is not PDF / JPEG / PNG / TIFF / HEIC | `unsupported_type`, or `type_mismatch` when the name pretends |
| 5 | PDF cannot be opened | `damaged` |
| 6 | PDF needs a password | `password_protected` |
| 7 | PDF over 30 pages | `page_count` |
| 8 | PDF with JavaScript, launch actions or attachments | `active_content` |
| 9 | PDF with no text and no images | `blank` |
| 10 | Image cannot be decoded | `damaged` |
| 11 | Image side under 500 px | `resolution` |
| 12 | Image over 50 megapixels | `too_large` |
| 13 | Valid but under 2 KB | `empty_or_too_small` |
| 14 | Upload over 500 files or 1 GB | `upload_limit` |

Then duplicates: same outlet already has the bytes → **already uploaded** (row, no blob); another
outlet has them → **copy of another outlet's file** (row, no blob, a queue message so the Invoice
Agent flags it); two outlets at the same moment → the unique index decides, the loser becomes the
copy. iPhone photos (HEIC) are stored as JPEG. Limits come from `core.settings`.

Tested on all 265 generated files: every result matches `data/generated/manifest.csv` (250 accepted,
2 cross-outlet copies, 1 already uploaded, 10 rejected, 2 ignored).

## Where things land

- Blob: `documents/<outlet_id>/<yyyy-mm>/<UPL-code>/<F-code>.<ext>` (original name in the blob's
  metadata and in SQL, never in the path). Written once, never overwritten.
- SQL: one `intake.files` row per file, whatever the result (rejected files too).
- Queue `new-documents`: one message per accepted file and per cross-outlet copy
  (`docs/CONTRACT.md` section 1). Until Phase 6, the placeholder Invoice job reads and logs these
  messages; files stay "Waiting for the Invoice Agent".

## Trying it live (after deploying 0.5.0)

1. Open the website, sign in as `admin@uc3-demo.test` (the password you set with
   `set-admin-password.sh`).
2. **Users** → `staff.outlet01@uc3-demo.test` → **Set password** (12+ characters). Sign out.
3. Sign in as `staff.outlet01@uc3-demo.test` → **Upload** → choose files or a folder (for example a
   few files from `data/generated/uploads/outlet-01/`, plus a .docx to see a rejection) → **Upload**.
4. Each file shows its result. **Uploaded files** lists them.
5. Azure portal → storage account → container `documents` → `outlet-01/<month>/<UPL-code>/`: the
   accepted files are there.
6. Upload the same file again: "Already uploaded". Sign in as outlet 2 staff and upload it: "Copy
   of another outlet's file".
