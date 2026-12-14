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

## Quick Start — Option 1: Google Colab (Zero Python Install Needed)

[![Open In Colab](https://colab.research.google.com/assets/colab-badge.svg)](https://colab.research.google.com/github/shaihr/centithreader/blob/main/colab_sync.ipynb)

You don't need Python installed on your laptop—[`colab_sync.ipynb`](colab_sync.ipynb) runs entirely in Google Colab and stores your private OAuth token & SQLite message cache inside your own Google Drive (`MyDrive/centithreader_private/`) so future updates take ~10 seconds.

### One-Time Checklist in Your GCP Project (`emaildownloader-439618`)

1. **Enable Gmail API:** [Open Gmail API in `emaildownloader-439618`](https://console.cloud.google.com/apis/library/gmail.googleapis.com?project=emaildownloader-439618) and make sure it says **API Enabled**.
2. **OAuth Consent / Test User:** [Open OAuth Consent Screen](https://console.cloud.google.com/apis/credentials/consent?project=emaildownloader-439618) and ensure your own Gmail address is listed under **Test users** (or the app is published).
3. **Download Desktop OAuth JSON:** [Open Credentials](https://console.cloud.google.com/apis/credentials?project=emaildownloader-439618) → if you don't already have an OAuth 2.0 Client ID of type **Desktop app**, click **+ Create Credentials → OAuth client ID → Desktop app**, then click the **Download JSON** icon (`client_secret_...json`).
4. **(Optional, for 1-click auto-publish from Colab):** Create a [GitHub Fine-Grained Personal Access Token](https://github.com/settings/personal-access-tokens/new) scoped **only** to `shaihr/centithreader` with **Repository permissions → Contents: Read and write**, and save it in Colab's left-sidebar **`🔑 Secrets`** tab as `GITHUB_TOKEN` (along with `FRIEND_EMAIL` and `CENTITHREADER_PASSPHRASE`).
5. Open [`colab_sync.ipynb`](https://colab.research.google.com/github/shaihr/centithreader/blob/main/colab_sync.ipynb) in Colab and run Steps 1–4!

---

## Quick Start — Option 2: Local Python CLI

### 1. Install the single Python dependency

```bash
pip install -r requirements.txt
```

### 2. Generate a strong shared passphrase

```bash
python3 centithread.py keygen
```

### 3. Authorize & Sync

```bash
# First time: point to the Desktop OAuth JSON downloaded from GCP project emaildownloader-439618
python3 centithread.py auth --credentials ~/Downloads/client_secret_*.json

# Sync 1-on-1 emails, encrypt docs/data/archive.enc, and push
python3 centithread.py sync --friend your.friend@gmail.com --push
```

*(Alternative without OAuth: export Mail from [Google Takeout](https://takeout.google.com/) and run `python3 centithread.py import-mbox Takeout.mbox --me you@gmail.com --friend friend@gmail.com --push`.)*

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
