<h1 align="center">SecureCloud</h1>

<p align="center"><b>Is this file safe to keep?</b><br>
Most storage services save whatever you upload. SecureCloud checks each file first, locks away the ones that pretend to be something else, and says why.</p>

<p align="center"><a href="https://securecloud-xur0.onrender.com"><b>Open SecureCloud</b></a> · <a href="#does-it-work">Does it work?</a> · <a href="docs/DEVELOPER_GUIDE.md">Developer guide</a> · <a href="docs/SecureCloud_Project_Overview_Guide.docx">Project overview</a> · <a href="docs/SecureCloud_Easy_SOC_Guide_With_Examples.pdf">Admin guide</a></p>

![My Files: four ordinary files marked clean, and a script named like a PDF marked as danger](docs/img/files.png)

## The problem, in four lines

- A file called `invoice.pdf.exe` looks like a bill. It is a **program**.
- A picture can hold a program inside. The name says `photo.jpg`, the contents say something else.
- Ordinary storage saves both, and lets you **share them** with others.
- When something is blocked, most tools say "threat found". They **do not say why**.

SecureCloud looks inside the file before it is stored, and gives the reason in words.

It is for students who want to see how cloud security works from start to end, for judges who want a working demo, and for developers who want a readable example.

## Open SecureCloud

| How | What to do |
|---|---|
| **On the web** | Open https://securecloud-xur0.onrender.com and choose **Register**. It is free |
| **On your own computer** | Windows: download this repository and double-click **`start_securecloud.bat`**. Other systems: [Run it yourself](#run-it-yourself) |
| **Your own copy online** | [Put your own copy online](#put-your-own-copy-online) |

> The website is on a free plan that sleeps when nobody uses it. The first page can take up to a minute. Your account and files are kept in a database, so they are still there afterwards. It is a demo: do not upload private files.

## Use it, step by step

The pictures use sample files and the two demo accounts of a local copy.

### 1. Upload a file

Upload any document, picture or archive. It is checked at once and marked **Clean**, **Suspicious** or **Danger**, with a score from 0 to 100.

To see it catch something, upload [`suspicious_invoice_receipt.pdf.sh`](demo_test_files/suspicious_invoice_receipt.pdf.sh) from this repository. It is harmless, but it is a script that pretends to be a PDF. It gets 96 out of 100 and goes to quarantine.

### 2. See why

An administrator opens the file's details and reads which rules matched. If it was a mistake, one button marks the file as safe.

![Security details: the file is disguised as a PDF but runs as a script](docs/img/details.png)

### 3. Open a clean file

Documents, sheets, slides, pictures and video open in the browser. Older versions and a recycle bin are kept.

![A Word file opened in the browser](docs/img/viewer.png)

### 4. Share it safely

Choose how long the link works, add a password, and allow viewing only. You can cancel the link at any time. A file in quarantine cannot be shared at all.

| Make the link | What the other person sees |
|---|---|
| ![Share window with a 24 hour limit and a password](docs/img/share.png) | ![The shared file asks for its password](docs/img/public.png) |

### 5. Lock private files

Put a file in the **Confidential** vault with a PIN of 4 to 8 digits. It is encrypted before it is saved. Too many wrong PINs lock the file.

### 6. See the admin side

On the sign-in page switch to **Admin SOC Portal**. Admins see every threat, user and sign-in, and can quarantine a file, cancel links, block an address or suspend an account.

![Admin overview: users, files, threats and storage](docs/img/admin.png)

Each user gets a risk level, with the reason behind it.

![Risk levels: one user is raised to 50% because of the blocked file](docs/img/risk.png)

## How it works

```mermaid
flowchart TB
    A[You upload a file] --> B{Known safe?<br>same fingerprint as a file<br>an admin approved}
    B -->|Yes| S[Stored]
    B -->|No| C[Look at the contents<br>what is it really?]
    C --> D[Known malware?<br>ClamAV, when connected]
    D --> E[Rules<br>double extension, hidden program,<br>hidden command, scrambled data]
    E --> F{Score 0 to 100}
    F -->|under 20| S
    F -->|20 to 49| W[Stored with a warning]
    F -->|50 and over| Q[Quarantine<br>and an alert for admins]
```

| Step | What happens | Why | Where |
|---|---|---|---|
| Fingerprint | The file's SHA-256 is compared with files an admin has approved | Only the exact same file is trusted. A matching name is not enough | `backend/app/api/files.py` |
| Real type | The first bytes are read, not only the name | A name can lie | `ml/feature_engineering.py` |
| Antivirus | ClamAV checks for known malware, if a server is connected | It knows threats that rules do not. The app says when it is missing | `scanner/clamav_scanner.py` |
| Rules | Double extensions, programs inside pictures, hidden commands, scrambled data | Each rule has a sentence that explains it | `ml/heuristic_scanner.py` |
| Verdict | A serious rule sets the score to at least 96. From 50 the file is locked away | One clear sign is enough to stop a file | `ml/predict.py` |
| Delivery | Every file leaves through one module. Web pages and scripts are shown as text or in a sandbox | A stored file must not run in your browser | `backend/app/services/content_delivery.py` |

More detail: [architecture and security](docs/DEVELOPER_GUIDE.md#architecture).

## Does it work?

We gave the scanner 14 harmless files that we made ourselves, on 25 December 2026, without ClamAV.

| Files | Result |
|---|---|
| Text, Word, Excel, picture, ZIP, web page, Python file | **7 of 7** marked clean, score 3.2 |
| `invoice.pdf.sh`, `invoice.pdf.exe`, a program named `photo.jpg`, a hidden PowerShell command, the standard antivirus test file | **5 of 5** quarantined, score 96 |
| A plain program named `setup.exe` | **Not flagged**, score 3.2. It hides nothing, so no rule matches |
| Random data, like an encrypted file | **Not flagged**, score 12.6. A rule noticed it, but that alone is not enough |

**This is a small test with our own files. It shows what the rules notice. It is not a detection rate for real malware.**

### Why the results can be trusted

- **233 automatic tests** run on every change, on SQLite and again on Postgres, the database of the live site.
- **Every admin page is tried** without signing in and as an ordinary user. Both must be refused.
- **The packed app is started** with 512 MB of memory and has to pass 20 checks.
- **The live site is checked every day.** If it fails, the owner gets an email.

### What it can't do

- **Replace an antivirus.** It never runs a file to see what it does.
- **Use its trained model yet.** One is in the repository, but it learned from generated data and marked ordinary photos and documents as suspicious. It is not part of the score. Labels in the app such as "LightGBM" and "ML" describe the plan, not today's score.
- **Know recent malware without ClamAV.** The live site has no ClamAV server.
- **Keep your vault secret from the server.** Vault files are encrypted, but the server does it. A saved PIN is sealed with a key the server holds.
- **Send codes by email on the demo.** Two-step codes are shown on the screen and marked as demo mode.
- **Hold much.** The free database has about 500 MB for everything.

## What we planned, and where it stands

| Plan | Status | Where to see it |
|---|---|---|
| Check every file before it is stored | **Met** | `tests/test_files.py` |
| Say why a file was blocked | **Met** for admins. Users see the score only | `frontend/src/components/SecurityDetailsModal.jsx` |
| Keep files and accounts after a restart | **Met** | `tests/test_storage_backends.py` |
| Links with a time limit and a password | **Met** | `tests/test_shares.py` |
| Encrypted vault with a PIN | **Met** | `tests/test_confidential.py` |
| Admin portal with risk levels and an audit log | **Met** | `tests/test_rbac_and_smoke.py` |
| Known-malware check with ClamAV | **Partly met**: built, but not connected on the live site | `scanner/clamav_scanner.py` |
| A trained model that adds to the score | **Not met** | `ml/` |
| Risk Radar window with five factors | **Partly met**: only the total comes from the scan. The factor bars are rough estimates | `frontend/src/components/FileRiskRadarModal.jsx` |
| Real email for codes | **Built, not switched on** | `SMTP_*` settings |
| Tested on real malware | **Not done** | |

## Run it yourself

**Windows, two clicks:** `start_securecloud.bat` builds the web app the first time, starts the server and opens the browser. Stop it with `stop_securecloud.bat`.

You need Python 3.11 or newer and Node 20 or newer. The Python packages have to be installed once:

```bash
git clone https://github.com/Mitun-S/SECURECLOUD.git
cd SECURECLOUD
pip install -r requirements-dev.txt
npm --prefix frontend ci
npm --prefix frontend run build
python backend/run.py
```

Open http://127.0.0.1:8000. Data stays on your computer, in `securecloud.db` and `storage/`. Two demo accounts are made for you:

| Portal | Email | Password |
|---|---|---|
| User | `analyst@securecloud.com` | `UserPass123!` |
| Admin | `admin@securecloud.com` | `AdminPass123!` |

They are for your own computer only. The live site has its own admin password.

**Tests:**

```bash
python -m pytest -q
python scripts/smoke_live.py http://127.0.0.1:8000    # checks a running copy. A local copy fails the two production checks
```

### Put your own copy online

1. Make a free project at [supabase.com](https://supabase.com). Click **Connect** and copy the **Session pooler** address, with your database password in it.
2. Fork this repository and import it in [Vercel](https://vercel.com/new).
3. Add the settings from the [developer guide](docs/DEVELOPER_GUIDE.md#one-time-setup), with your address as `DATABASE_URL`, then deploy.

Set your own `DEMO_ADMIN_PASSWORD`. Without `DATABASE_URL` everything is erased at each restart. On Vercel one file can be 4 MB at most.

## What is where

| Folder | What it holds |
|---|---|
| `backend/` | The server: sign-in, files, links, vault, admin portal |
| `frontend/` | The web app: React, Vite and Tailwind CSS |
| `scanner/` | ClamAV client, program analyser and the scan itself |
| `ml/` | Rules, scoring, and the trained model that is not in use yet |
| `demo_test_files/` | Harmless files that look suspicious |
| `tests/` | Tests for the server, the scanner and access rules |
| `docs/` | Guides and these pictures |
| `scripts/` | Live site check and file generators |
| `grafana/`, `prometheus/` | Optional monitoring |

## Data rules we follow

- **Nothing on the server's own disk.** On the live site accounts, files, versions and logs are in a Supabase Postgres database.
- **Only the server reads it.** Public access to the database is switched off for every table.
- **Passwords are never stored**, only their bcrypt hash.
- **Every admin sign-up is logged** as a serious event.
- **No keys in the repository.** They are settings of the host.

---

Released under the MIT License.
