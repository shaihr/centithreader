"""Zero-dependency Gmail REST API sync (Desktop OAuth2 + PKCE) and Google Takeout .mbox importer."""

from __future__ import annotations

import base64
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
import hashlib
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import mailbox
import os
from pathlib import Path
import re
import secrets
import shutil
import threading
import time
from typing import Any
import urllib.error
import urllib.parse
import urllib.request
import webbrowser

from .parser import (
    EXCLUDED_GMAIL_LABELS,
    canonical_email,
    decode_mime_header,
    extract_addresses,
    extract_body_from_email_message,
    extract_body_from_gmail_payload,
    is_strict_one_on_one,
    parse_date_header,
)
from .storage import LocalCache

GMAIL_READONLY_SCOPE = "https://www.googleapis.com/auth/gmail.readonly"
GMAIL_API_BASE = "https://gmail.googleapis.com/gmail/v1/users/me"
DEFAULT_AUTH_URI = "https://accounts.google.com/o/oauth2/v2/auth"
DEFAULT_TOKEN_URI = "https://oauth2.googleapis.com/token"


def _write_private_json(path: Path, payload: dict[str, Any]) -> None:
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    try:
        os.chmod(tmp, 0o600)
    except OSError:
        pass
    tmp.replace(path)


def _load_oauth_client_config(state_dir: Path, credentials_arg: str | None) -> dict[str, Any]:
    stored_creds = state_dir / "credentials.json"
    if credentials_arg:
        src = Path(credentials_arg).expanduser().resolve()
        if not src.is_file():
            raise FileNotFoundError(f"Credentials file not found: {src}")
        if src != stored_creds:
            shutil.copyfile(src, stored_creds)
            try:
                os.chmod(stored_creds, 0o600)
            except OSError:
                pass

    if not stored_creds.is_file():
        raise FileNotFoundError(
            f"Missing Google OAuth Desktop credentials at {stored_creds}.\n"
            "Download your OAuth 2.0 'Desktop app' JSON from Google Cloud Console and run:\n"
            "  python3 centithread.py auth --credentials ~/Downloads/client_secret_....json"
        )

    raw = json.loads(stored_creds.read_text(encoding="utf-8"))
    block = raw.get("installed") or raw.get("web")
    if not isinstance(block, dict) or "client_id" not in block:
        raise ValueError(
            f"Invalid credentials JSON in {stored_creds}: expected an 'installed' Desktop OAuth client."
        )
    return block


def _post_form(url: str, data: dict[str, str]) -> dict[str, Any]:
    encoded = urllib.parse.urlencode(data).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=encoded,
        headers={"Content-Type": "application/x-www-form-urlencoded"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as err:
        detail = err.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"OAuth token request failed (HTTP {err.code}): {detail}") from err


def get_valid_access_token(
    state_dir: Path,
    *,
    credentials_arg: str | None = None,
    force_reauth: bool = False,
    manual_auth: bool = False,
) -> str:
    """Return a valid `gmail.readonly` OAuth2 access token, refreshing or authenticating as needed."""
    client = _load_oauth_client_config(state_dir, credentials_arg)
    client_id = client["client_id"]
    client_secret = client.get("client_secret", "")
    auth_uri = client.get("auth_uri", DEFAULT_AUTH_URI)
    token_uri = client.get("token_uri", DEFAULT_TOKEN_URI)

    token_path = state_dir / "token.json"
    if token_path.is_file() and not force_reauth:
        token_data = json.loads(token_path.read_text(encoding="utf-8"))
        now = time.time()
        if token_data.get("access_token") and float(token_data.get("expires_at", 0)) > now + 60:
            return str(token_data["access_token"])

        refresh_token = token_data.get("refresh_token")
        if refresh_token:
            form = {
                "client_id": client_id,
                "grant_type": "refresh_token",
                "refresh_token": refresh_token,
            }
            if client_secret:
                form["client_secret"] = client_secret
            refreshed = _post_form(token_uri, form)
            token_data["access_token"] = refreshed["access_token"]
            token_data["expires_at"] = time.time() + int(refreshed.get("expires_in", 3600))
            if "refresh_token" in refreshed:
                token_data["refresh_token"] = refreshed["refresh_token"]
            _write_private_json(token_path, token_data)
            return str(token_data["access_token"])

    # Interactive Desktop OAuth2 PKCE flow
    verifier = secrets.token_urlsafe(64)
    challenge = (
        base64.urlsafe_b64encode(hashlib.sha256(verifier.encode("ascii")).digest())
        .rstrip(b"=")
        .decode("ascii")
    )
    oauth_state = secrets.token_urlsafe(24)

    captured: dict[str, str] = {}

    class _CallbackHandler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:  # noqa: N802
            parsed = urllib.parse.urlparse(self.path)
            params = urllib.parse.parse_qs(parsed.query)
            if "error" in params:
                captured["error"] = params["error"][0]
            if "code" in params:
                captured["code"] = params["code"][0]
            if "state" in params:
                captured["state"] = params["state"][0]

            ok = "code" in captured and "error" not in captured
            status_text = (
                "Centithreader connected! You may close this browser tab and return to the terminal."
                if ok
                else f"Authorization failed: {captured.get('error', 'missing code')}"
            )
            body = (
                "<!doctype html><html><head><meta charset='utf-8'>"
                "<title>Centithreader Auth</title>"
                "<style>body{font-family:system-ui,sans-serif;max-width:480px;margin:80px auto;"
                "padding:24px;line-height:1.5;color:#1f1d1a;background:#faf7f2;border-radius:12px;"
                "border:1px solid #e5dfd5;}</style></head>"
                f"<body><h2>{'Authorized' if ok else 'Authorization Error'}</h2>"
                f"<p>{status_text}</p></body></html>"
            ).encode("utf-8")
            self.send_response(200 if ok else 400)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
            return

    server: HTTPServer | None = None
    if manual_auth:
        configured_uris = client.get("redirect_uris") or []
        local_uris = [
            u for u in configured_uris if u.startswith("http://localhost") or u.startswith("http://127.0.0.1")
        ]
        if local_uris and local_uris[0] not in {"http://localhost", "http://127.0.0.1"}:
            redirect_uri = local_uris[0]
        else:
            redirect_uri = "http://127.0.0.1:8085/"
    else:
        server = HTTPServer(("127.0.0.1", 0), _CallbackHandler)
        port = server.server_address[1]
        redirect_uri = f"http://127.0.0.1:{port}/"

    query = urllib.parse.urlencode(
        {
            "client_id": client_id,
            "redirect_uri": redirect_uri,
            "response_type": "code",
            "scope": GMAIL_READONLY_SCOPE,
            "access_type": "offline",
            "prompt": "consent",
            "state": oauth_state,
            "code_challenge": challenge,
            "code_challenge_method": "S256",
        }
    )
    full_auth_url = f"{auth_uri}?{query}"

    if manual_auth:
        print("\n1. Open this link in your browser and approve read-only Gmail access:")
        print(f"\n   {full_auth_url}\n")
        print(
            "2. After clicking Allow, your browser will redirect to a '127.0.0.1 / This site can't be reached' page.\n"
            "   (That is completely normal when running in Google Colab!)\n"
            "3. Copy the ENTIRE URL from your browser's address bar (starting with http://127.0.0.1... or http://localhost...) and paste it below:\n"
        )
        pasted = input("Paste full redirect URL here: ").strip()
        if pasted.startswith("http://") or pasted.startswith("https://"):
            qs = urllib.parse.parse_qs(urllib.parse.urlparse(pasted).query)
            if "error" in qs:
                raise RuntimeError(f"Google OAuth error: {qs['error'][0]}")
            if qs.get("state", [""])[0] != oauth_state:
                raise RuntimeError("OAuth state mismatch in pasted URL (make sure you pasted the latest link).")
            code = qs.get("code", [""])[0]
        else:
            code = pasted
    else:
        print("\nAuthorize read-only Gmail access in your browser:")
        print(f"\n  {full_auth_url}\n")
        try:
            webbrowser.open(full_auth_url)
        except Exception:
            pass
        print(f"Waiting for browser callback on {redirect_uri} (Ctrl+C to cancel)...")
        assert server is not None
        try:
            while not captured:
                server.handle_request()
        finally:
            server.server_close()

        if "error" in captured:
            raise RuntimeError(f"Google OAuth authorization denied: {captured['error']}")
        if captured.get("state") != oauth_state:
            raise RuntimeError("OAuth state mismatch.")
        code = captured.get("code", "")

    if not code:
        raise RuntimeError("Did not receive an authorization code from Google.")

    token_form = {
        "client_id": client_id,
        "code": code,
        "code_verifier": verifier,
        "grant_type": "authorization_code",
        "redirect_uri": redirect_uri,
    }
    if client_secret:
        token_form["client_secret"] = client_secret

    exchanged = _post_form(token_uri, token_form)
    saved = {
        "access_token": exchanged["access_token"],
        "refresh_token": exchanged.get("refresh_token"),
        "expires_at": time.time() + int(exchanged.get("expires_in", 3600)),
        "scope": exchanged.get("scope", GMAIL_READONLY_SCOPE),
    }
    _write_private_json(token_path, saved)
    print(f"Saved Gmail OAuth token safely to {token_path} (permissions 0600).")
    return str(saved["access_token"])


class _QuotaPacer:
    """Thread-safe token-bucket pacer keeping Gmail API usage strictly below 6,000 units/min."""

    def __init__(self, units_per_minute: float = 4200.0, max_burst: float = 100.0) -> None:
        self._rate = units_per_minute / 60.0  # 70 units/sec -> max 4,300 units in any 60s window
        self._max_burst = max_burst
        self._tokens = max_burst
        self._last_refill = time.monotonic()
        self._cooldown_until = 0.0
        self._lock = threading.Lock()

    def acquire(self, cost: float) -> None:
        while True:
            sleep_for = 0.0
            with self._lock:
                now = time.monotonic()
                if now < self._cooldown_until:
                    sleep_for = self._cooldown_until - now
                else:
                    elapsed = max(0.0, now - self._last_refill)
                    self._last_refill = now
                    self._tokens = min(self._max_burst, self._tokens + elapsed * self._rate)
                    if self._tokens >= cost:
                        self._tokens -= cost
                        return
                    sleep_for = (cost - self._tokens) / self._rate
            if sleep_for > 0:
                time.sleep(min(sleep_for, 5.0))

    def notify_rate_limited(self, pause_seconds: float) -> None:
        with self._lock:
            now = time.monotonic()
            target = now + pause_seconds
            if target > self._cooldown_until:
                self._cooldown_until = target
                self._tokens = 0.0
                self._last_refill = target
                print(
                    f"  [Gmail per-minute quota window reached — pausing {pause_seconds:.0f}s before continuing...]"
                )


def _is_gmail_rate_limit_http_error(code: int, detail: str) -> bool:
    if code == 429:
        return True
    if code == 403:
        markers = (
            "rateLimitExceeded",
            "userRateLimitExceeded",
            "RATE_LIMIT_EXCEEDED",
            "Quota exceeded",
            "total_query_cost",
        )
        return any(m in detail for m in markers)
    return False


def _gmail_get(
    endpoint: str,
    access_token: str,
    params: dict[str, str] | None = None,
    *,
    quota_cost: int = 5,
    pacer: _QuotaPacer | None = None,
) -> dict[str, Any]:
    url = f"{GMAIL_API_BASE}/{endpoint.lstrip('/')}"
    if params:
        url = f"{url}?{urllib.parse.urlencode(params)}"

    rate_limit_waits = (20.0, 25.0, 35.0, 45.0, 45.0, 60.0, 60.0)
    transient_backoff = 1.5
    max_attempts = 8

    for attempt in range(max_attempts):
        if pacer is not None:
            pacer.acquire(float(quota_cost))

        req = urllib.request.Request(
            url,
            headers={
                "Authorization": f"Bearer {access_token}",
                "Accept": "application/json",
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=40) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as err:
            detail = err.read().decode("utf-8", errors="replace")
            if _is_gmail_rate_limit_http_error(err.code, detail) and attempt < max_attempts - 1:
                pause = rate_limit_waits[min(attempt, len(rate_limit_waits) - 1)]
                if pacer is not None:
                    pacer.notify_rate_limited(pause)
                else:
                    time.sleep(pause)
                continue
            if err.code in {500, 502, 503, 504} and attempt < max_attempts - 1:
                time.sleep(transient_backoff)
                transient_backoff = min(transient_backoff * 2.0, 20.0)
                continue
            raise RuntimeError(f"Gmail API error (HTTP {err.code}) on {endpoint}: {detail}") from err
        except urllib.error.URLError:
            if attempt < max_attempts - 1:
                time.sleep(transient_backoff)
                transient_backoff = min(transient_backoff * 2.0, 20.0)
                continue
            raise
    raise RuntimeError(f"Retries exhausted calling Gmail API: {endpoint}")


def _ingest_gmail_message_dict(
    cache: LocalCache,
    msg: dict[str, Any],
    *,
    my_email: str,
    friend_email: str,
    canon_friend: str,
) -> bool:
    """Validate, strip quotes, and upsert a single Gmail API `Message` resource.

    Returns True if kept (1-on-1), False if skipped (group/chat/draft/trash).
    """
    mid = msg["id"]
    label_ids = set(msg.get("labelIds") or [])
    if label_ids & EXCLUDED_GMAIL_LABELS:
        cache.mark_seen(mid, False)
        return False

    payload = msg.get("payload") or {}
    headers: dict[str, list[str]] = defaultdict(list)
    for h in payload.get("headers") or []:
        name = (h.get("name") or "").lower()
        val = h.get("value") or ""
        if name and val:
            headers[name].append(val)

    if not is_strict_one_on_one(headers, my_email, friend_email):
        cache.mark_seen(mid, False)
        return False

    from_addrs = extract_addresses(headers.get("from", []))
    sender_name, sender_email = from_addrs[0]
    sender_canon = canonical_email(sender_email)
    subject_raw = decode_mime_header((headers.get("subject") or [""])[0])
    rfc_msg_id = (headers.get("message-id") or [""])[0].strip()
    date_hdr = (headers.get("date") or [None])[0]
    internal_ms: int | None = None
    if msg.get("internalDate"):
        try:
            internal_ms = int(msg["internalDate"])
        except (ValueError, TypeError):
            internal_ms = None
    ts, date_iso = parse_date_header(date_hdr, internal_ms)

    body = extract_body_from_gmail_payload(payload)
    cache.upsert_message(
        gmail_id=mid,
        rfc_msg_id=rfc_msg_id,
        thread_id=msg.get("threadId") or mid,
        sender_canon=sender_canon,
        sender_name=sender_name,
        sender_email=sender_email,
        partner_canon=canon_friend,
        subject_raw=subject_raw,
        ts=ts,
        date_iso=date_iso,
        body=body,
    )
    return True


def sync_from_gmail(
    cache: LocalCache,
    *,
    access_token: str,
    friend_email: str,
    my_email_override: str | None = None,
    workers: int = 4,
    units_per_minute: float = 4200.0,
) -> tuple[str, int, int]:
    """Incrementally sync 1-on-1 emails with `friend_email` into `cache`.

    Uses `threads.get` whenever a thread has 2+ unseen messages (fetching all 100 emails
    of a centithread in 1 API call costing 10 units instead of 100 calls costing 500 units!)
    and paces requests strictly below GCP's 6,000 units/minute quota.

    Returns `(my_email, newly_downloaded_kept, skipped_group_or_other)`.
    """
    pacer = _QuotaPacer(units_per_minute=units_per_minute)
    profile = _gmail_get("profile", access_token, quota_cost=1, pacer=pacer)
    my_email = (my_email_override or profile.get("emailAddress") or "").strip()
    if not my_email:
        raise RuntimeError("Could not determine your Gmail address from profile.")

    canon_friend = canonical_email(friend_email)
    cache.set_meta("my_email", my_email)
    cache.set_meta("friend_email", friend_email.strip())

    query = f"(from:{friend_email.strip()} OR to:{friend_email.strip()}) -in:chats -in:drafts -in:trash -in:spam"
    print(f"Checking Gmail ({my_email}) for messages with {friend_email.strip()}...")

    all_items: list[tuple[str, str]] = []
    page_token: str | None = None
    while True:
        params: dict[str, str] = {"q": query, "maxResults": "500"}
        if page_token:
            params["pageToken"] = page_token
        page = _gmail_get("messages", access_token, params, quota_cost=5, pacer=pacer)
        for item in page.get("messages") or []:
            mid = item.get("id")
            if mid:
                tid = item.get("threadId") or mid
                all_items.append((mid, tid))
        page_token = page.get("nextPageToken")
        if not page_token:
            break

    seen_ids = set(cache.get_seen_gmail_ids())
    unseen_by_thread: dict[str, list[str]] = defaultdict(list)
    unseen_total = 0
    for mid, tid in all_items:
        if mid not in seen_ids:
            unseen_by_thread[tid].append(mid)
            unseen_total += 1

    if unseen_total == 0:
        print(f"Already up to date ({len(all_items)} Gmail messages checked, 0 new).")
        return my_email, 0, 0

    # Build optimal work units:
    # - 2+ unseen messages in thread -> 1 `threads.get` call (10 quota units for up to 100+ messages!)
    # - 1 unseen message in thread   -> 1 `messages.get` call (5 quota units)
    work_units: list[tuple[str, str]] = []
    for tid, mids in unseen_by_thread.items():
        if len(mids) >= 2:
            work_units.append(("thread", tid))
        else:
            work_units.append(("message", mids[0]))

    print(
        f"Found {unseen_total:,} new message(s) across {len(work_units):,} thread/message fetch(es) "
        f"(out of {len(all_items):,} total matches)..."
    )

    def fetch_unit(kind: str, target_id: str) -> list[dict[str, Any]]:
        if kind == "thread":
            t_obj = _gmail_get(
                f"threads/{target_id}",
                access_token,
                {"format": "full"},
                quota_cost=10,
                pacer=pacer,
            )
            return list(t_obj.get("messages") or [])
        m_obj = _gmail_get(
            f"messages/{target_id}",
            access_token,
            {"format": "full"},
            quota_cost=5,
            pacer=pacer,
        )
        return [m_obj]

    kept_count = 0
    skipped_count = 0
    completed_units = 0
    total_units = len(work_units)

    with ThreadPoolExecutor(max_workers=max(1, min(workers, 6))) as pool:
        futures = {pool.submit(fetch_unit, kind, tid): (kind, tid) for kind, tid in work_units}
        for fut in as_completed(futures):
            msg_list = fut.result()
            completed_units += 1

            for msg in msg_list:
                mid = msg.get("id")
                if not mid or mid in seen_ids:
                    continue
                seen_ids.add(mid)
                if _ingest_gmail_message_dict(
                    cache,
                    msg,
                    my_email=my_email,
                    friend_email=friend_email,
                    canon_friend=canon_friend,
                ):
                    kept_count += 1
                else:
                    skipped_count += 1

            if completed_units % 25 == 0 or completed_units == total_units:
                cache.commit()
                print(
                    f"  Fetched {completed_units:,}/{total_units:,} threads/batches "
                    f"(kept {kept_count:,} 1-on-1 emails, skipped {skipped_count:,} group/other)"
                )

    cache.commit()
    return my_email, kept_count, skipped_count


def import_from_mbox(
    cache: LocalCache,
    *,
    mbox_path: Path,
    my_email: str,
    friend_email: str,
) -> tuple[int, int]:
    """Import 1-on-1 messages between `my_email` and `friend_email` from a Google Takeout .mbox."""
    if not mbox_path.is_file():
        raise FileNotFoundError(f"Mbox file not found: {mbox_path}")

    canon_friend = canonical_email(friend_email)
    cache.set_meta("my_email", my_email.strip())
    cache.set_meta("friend_email", friend_email.strip())

    # Union-find for RFC Message-ID threading fallback when X-GM-THRID is absent
    parent: dict[str, str] = {}

    def find(x: str) -> str:
        while parent.get(x, x) != x:
            parent[x] = parent.get(parent[x], parent[x])
            x = parent[x]
        return x

    def union(a: str, b: str) -> None:
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[rb] = ra

    staged: list[dict[str, Any]] = []
    skipped = 0
    box = mailbox.mbox(str(mbox_path), create=False)
    try:
        for idx, msg in enumerate(box):
            gmail_labels = {
                lbl.strip().upper()
                for lbl in (decode_mime_header(msg.get("X-Gmail-Labels")) or "").split(",")
                if lbl.strip()
            }
            if gmail_labels & {"DRAFT", "DRAFTS", "TRASH", "SPAM", "CHAT", "CHATS"}:
                skipped += 1
                continue

            headers: dict[str, list[str]] = defaultdict(list)
            for k in ("From", "To", "Cc", "Bcc", "Delivered-To"):
                vals = msg.get_all(k) or []
                if vals:
                    headers[k.lower()].extend(str(v) for v in vals)

            if not is_strict_one_on_one(headers, my_email, friend_email):
                skipped += 1
                continue

            from_addrs = extract_addresses(headers.get("from", []))
            sender_name, sender_email = from_addrs[0]
            sender_canon = canonical_email(sender_email)
            subject_raw = decode_mime_header(msg.get("Subject"))
            rfc_msg_id = (msg.get("Message-ID") or "").strip()
            gm_thrid = (msg.get("X-GM-THRID") or "").strip()
            gm_msgid = (msg.get("X-GM-MSGID") or "").strip()

            refs_raw = " ".join(
                str(v) for v in ((msg.get_all("References") or []) + (msg.get_all("In-Reply-To") or []))
            )
            ref_ids = re.findall(r"<[^>]+>", refs_raw)
            if not gm_thrid and rfc_msg_id:
                parent.setdefault(rfc_msg_id, rfc_msg_id)
                for ref in ref_ids:
                    parent.setdefault(ref, ref)
                    union(ref, rfc_msg_id)

            ts, date_iso = parse_date_header(msg.get("Date"))
            body = extract_body_from_email_message(msg)
            syn_id = gm_msgid or (
                "mbox_" + hashlib.sha1(f"{rfc_msg_id}:{ts}:{idx}".encode("utf-8")).hexdigest()[:16]
            )

            staged.append(
                {
                    "gmail_id": syn_id,
                    "rfc_msg_id": rfc_msg_id,
                    "gm_thrid": gm_thrid,
                    "ref_anchor": rfc_msg_id or (ref_ids[0] if ref_ids else syn_id),
                    "sender_canon": sender_canon,
                    "sender_name": sender_name,
                    "sender_email": sender_email,
                    "subject_raw": subject_raw,
                    "ts": ts,
                    "date_iso": date_iso,
                    "body": body,
                }
            )
    finally:
        box.close()

    for item in staged:
        if item["gm_thrid"]:
            thread_id = f"gm_{item['gm_thrid']}"
        else:
            root = find(item["ref_anchor"])
            thread_id = "rfc_" + hashlib.sha1(root.encode("utf-8")).hexdigest()[:16]

        cache.upsert_message(
            gmail_id=item["gmail_id"],
            rfc_msg_id=item["rfc_msg_id"],
            thread_id=thread_id,
            sender_canon=item["sender_canon"],
            sender_name=item["sender_name"],
            sender_email=item["sender_email"],
            partner_canon=canon_friend,
            subject_raw=item["subject_raw"],
            ts=item["ts"],
            date_iso=item["date_iso"],
            body=item["body"],
        )

    cache.commit()
    return len(staged), skipped
