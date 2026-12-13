# Centithreader

A private, offline-first Progressive Web App (PWA) for reading, searching, and revisiting decades of **centithread** email correspondence between two friends.

## How It Works

1. **Local sync & quote stripping (`centithread.py`)**
   - Connects read-only to your Gmail (`gmail.readonly`) from your own computer—or imports a Google Takeout `.mbox` file.
   - Keeps strictly 1-on-1 emails between you and your friend (excluding group threads with extra `To`/`Cc` recipients, chats, drafts, spam, and trash).
   - Strips redundant quoted reply chains (English & Hebrew, plain-text & HTML) so email `#87` in a 100-email thread contains only `#87`'s actual letter and doesn't pollute word search.
   - Stores your OAuth token and local cache **outside** the repository in `~/.centithreader/` (`0700` permissions) so `git push` can never leak plaintext emails or credentials.
2. **Client-side encryption (`docs/data/archive.enc`)**
   - Compresses the entire archive with `gzip` and encrypts it with **PBKDF2-SHA256 (600,000 iterations) + random salt + AES-256-GCM**.
   - Only `docs/data/archive.enc` and `docs/data/version.json` are committed for static hosting.
3. **Offline Mobile & Desktop Reader (`docs/`)**
   - Hosted for **\$0/month** on GitHub Pages (`main` branch, `/docs` folder).
   - Installable on Android & iOS via **"Add to Home Screen"** (no Play Store required).
   - Decrypts in memory in `<150ms` via the browser's native Web Crypto API, caches offline via a Service Worker, and supports:
     - **Random Email** (`R`) — jump to a random moment across the decades and read forward/backward in context
     - **Next / Previous Email** (`←` / `→` or `k` / `j`) — flows seamlessly across thread boundaries
     - **Word & Phrase Search** (`/` or `Ctrl/Cmd+K`) — instant English & Hebrew search with highlighted snippets
     - **Date Search** — filter by Year, Month, Sender, or exact `From`–`To` date range
     - **Automatic BiDi Typography** — per-paragraph `dir="auto"` for English, Hebrew, or mixed letters, plus Light & Dark modes

---

## Quick Start

### 1. Install the single Python dependency

```bash
pip install -r requirements.txt
```

### 2. Generate a strong shared passphrase

Because `docs/data/archive.enc` will be served from static hosting, pick a high-entropy passphrase to share once with your friend:

```bash
python3 centithread.py keygen
```

Save the chosen passphrase in your password manager. When you and your friend open the web app on your phones, check **"Remember on this device"** to unlock automatically on future visits (even offline).

---

### 3. Connect Your Emails (Choose Option A or Option B)

#### Option A: Direct Incremental Gmail Sync (Recommended)

One-time Google Cloud Desktop OAuth setup (~4 minutes, free):

1. Open the [Google Cloud Console](https://console.cloud.google.com/) and create a new project (e.g. `centithreader-local`).
2. Go to **APIs & Services → Library**, search for **Gmail API**, and click **Enable**.
3. Go to **APIs & Services → OAuth consent screen**:
   - Choose **External**, fill in an app name (`Centithreader Sync`) and your email.
   - Under **Scopes**, add `https://www.googleapis.com/auth/gmail.readonly` (optional at this screen).
   - Under **Audience / Test users**, click **Add Users** and add **your own Gmail address**. (Leave the app in *Testing* mode—no Google verification required for personal Desktop scripts; note that if a Testing token ever expires, running `python3 centithread.py auth` refreshes it in one click, or clicking *Publish App* without verification keeps personal tokens long-lived for your own account.)
4. Go to **APIs & Services → Credentials → Create Credentials → OAuth client ID**:
   - Application type: **Desktop app**
   - Download the JSON file (e.g. `~/Downloads/client_secret_....json`).
5. Authorize locally (copies credentials safely into `~/.centithreader/credentials.json`):

```bash
python3 centithread.py auth --credentials ~/Downloads/client_secret_*.json
```

6. Run your first sync & encrypt `docs/data/archive.enc`:

```bash
python3 centithread.py sync --friend your.friend@gmail.com --push
```

*(Optional flags: `--my-name "Shai" --friend-name "Amir"` to customize display names.)*

#### Option B: Import from Google Takeout `.mbox` (Zero OAuth Setup)

If you prefer exporting an `.mbox` file from [Google Takeout](https://takeout.google.com/) (select **Mail** only):

```bash
python3 centithread.py import-mbox ~/Downloads/Takeout/Mail/All\ mail*.mbox \
  --me your.email@gmail.com \
  --friend your.friend@gmail.com \
  --push
```

---

### 4. Enable GitHub Pages & Install on Your Phone

1. On GitHub, open your repository **Settings → Pages**.
2. Under **Build and deployment**, set:
   - **Source:** `Deploy from a branch`
   - **Branch:** `main` and folder `/docs` → click **Save**.
3. After ~30 seconds, open `https://shaihr.github.io/centithreader/` in Chrome on your Android phone (and share the link + passphrase with your friend).
4. Tap Chrome's `⋮` menu → **Add to Home screen** (or **Install app**).

---

### 5. Updating With New Emails Later

Whenever you want to pull new emails (e.g. every few weeks or months), simply run:

```bash
python3 centithread.py sync --push
```

It remembers your friend's email address, fetches **only** messages sent since the last sync in ~2 seconds, re-encrypts `docs/data/archive.enc`, and pushes ONLY `docs/data/archive.enc` and `docs/data/version.json` to GitHub. Both phones will automatically load the updated archive next time they're online.

---

## Local Preview & Tests

```bash
# Generate the built-in sample archive (passphrase: centithread-demo)
python3 centithread.py demo

# Serve locally
python3 -m http.server 8090 --directory docs

# Run quote-stripping, 1-on-1 filtering, and Web Crypto compatibility tests
python3 -m unittest discover -s tests -v
```
