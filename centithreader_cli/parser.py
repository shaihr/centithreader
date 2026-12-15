"""MIME extraction, participant filtering, and English/Hebrew quoted-reply stripping."""

from __future__ import annotations

import base64
import datetime as dt
import email.header
import email.message
import email.utils
import html
from html.parser import HTMLParser
import re
from typing import Any

EXCLUDED_GMAIL_LABELS = frozenset({"DRAFT", "TRASH", "SPAM", "CHAT"})

VOID_HTML_TAGS = frozenset({
    "area", "base", "br", "col", "embed", "hr", "img", "input",
    "link", "meta", "param", "source", "track", "wbr",
})

BLOCK_HTML_TAGS = frozenset({
    "address", "article", "aside", "blockquote", "dd", "div", "dl", "dt",
    "fieldset", "figcaption", "figure", "footer", "form", "h1", "h2", "h3",
    "h4", "h5", "h6", "header", "hr", "li", "main", "nav", "ol", "p", "pre",
    "section", "table", "tr", "ul",
})

QUOTE_CLASSES = frozenset({
    "gmail_quote",
    "gmail_quote_container",
    "yahoo_quoted",
    "moz-cite-prefix",
    "protonmail_quote",
})

QUOTE_IDS = frozenset({
    "divrplyfwdmsg",
    "mail-editor-reference-message-container",
})

# Invisible bidi controls often injected around dates/emails in Hebrew/RTL Gmail headers
BIDI_CONTROL_RE = re.compile(r"[\u200e\u200f\u202a-\u202e\u2066-\u2069]")

SUBJECT_PREFIX_RE = re.compile(
    r"^\s*(?:(?:re|fw|fwd|תשובה|הועבר|העברה)\s*(?:\[\d+\])?\s*:\s*)+",
    re.IGNORECASE,
)

# Single-line or unwrapped attribution headers (tested on normalized 1..3-line joined blocks)
ATTRIBUTION_PATTERNS: tuple[re.Pattern[str], ...] = (
    # English Gmail / Apple Mail: "On Mon, Apr 14, 2008 at 9:12 PM, Name <a@b> wrote:"
    re.compile(
        r"^On\s+.{6,160}?\bwrote\s*:\s*$",
        re.IGNORECASE | re.DOTALL,
    ),
    # Classic Gmail date-first (2006-2014): "2009/4/14 Name <user@gmail.com>:" or "2012-08-19 14:22 GMT+03:00 Name <a@b>:"
    re.compile(
        r"^\d{4}[/-]\d{1,2}[/-]\d{1,2}\s+.{3,140}?<[^>\s]+@[^>\s]+>\s*:\s*$",
        re.DOTALL,
    ),
    # Hebrew Gmail: "בתאריך יום ב׳, 14 באפר׳ 2008 ב-21:12 מאת Name <a@b>:"
    re.compile(
        r"^(?:בתאריך|ב-)\s*.{4,180}?(?:מאת|כתב(?:/ה|ה)?)\s*.{0,120}?:\s*$",
        re.DOTALL,
    ),
    # Hebrew Apple Mail / Walla: "... כתב/ה:" or "בתאריך ... Name <a@b> כתב:"
    re.compile(
        r"^.{4,160}?\b(?:כתב(?:/ה|ה)?)\s*:\s*$",
        re.DOTALL,
    ),
)

ORIGINAL_MSG_DIVIDER_RE = re.compile(
    r"^\s*(?:[-_]{3,}\s*(?:Original Message|הודעה מקורית)\s*[-_]{3,}|_{16,})\s*$",
    re.IGNORECASE,
)

HEADER_BLOCK_START_RE = re.compile(
    r"^\s*\*?(?:From|מאת)\*?\s*:\s*\S+",
    re.IGNORECASE,
)

HEADER_BLOCK_SECOND_RE = re.compile(
    r"^\s*\*?(?:Sent|Date|To|Subject|נשלח|תאריך|אל|נושא)\*?\s*:\s*",
    re.IGNORECASE,
)


def decode_mime_header(raw: str | None) -> str:
    """Decode RFC 2047 encoded email header safely to a single clean string."""
    if not raw:
        return ""
    try:
        decoded = str(email.header.make_header(email.header.decode_header(raw)))
    except Exception:
        decoded = raw
    return re.sub(r"\s+", " ", decoded).strip()


def canonical_email(addr: str) -> str:
    """Normalize email address (handling Gmail dots, +tags, and googlemail.com)."""
    clean = addr.strip().lower()
    if "@" not in clean:
        return clean
    local, domain = clean.rsplit("@", 1)
    if domain == "googlemail.com":
        domain = "gmail.com"
    if domain == "gmail.com":
        local = local.split("+", 1)[0].replace(".", "")
    return f"{local}@{domain}"


def extract_addresses(header_values: list[str]) -> list[tuple[str, str]]:
    """Return list of `(display_name, raw_email)` from one or more address headers."""
    decoded = [decode_mime_header(v) for v in header_values if v]
    parsed = email.utils.getaddresses(decoded)
    out: list[tuple[str, str]] = []
    for name, addr in parsed:
        addr = addr.strip()
        if addr and "@" in addr:
            out.append((name.strip().strip('"'), addr))
    return out


def is_strict_one_on_one(
    headers: dict[str, list[str]],
    my_email: str,
    friend_email: str,
) -> bool:
    """Return True iff the message is strictly between `my_email` and `friend_email`."""
    canon_me = canonical_email(my_email)
    canon_friend = canonical_email(friend_email)
    allowed = {canon_me, canon_friend}

    from_addrs = extract_addresses(headers.get("from", []))
    if len(from_addrs) != 1:
        return False
    sender_canon = canonical_email(from_addrs[0][1])
    if sender_canon not in allowed:
        return False

    recipient_headers = (
        headers.get("to", [])
        + headers.get("cc", [])
        + headers.get("bcc", [])
    )
    recip_addrs = extract_addresses(recipient_headers)
    recip_canons = {canonical_email(addr) for _, addr in recip_addrs}

    if not recip_canons:
        delivered = extract_addresses(headers.get("delivered-to", []))
        recip_canons = {canonical_email(addr) for _, addr in delivered}

    if not recip_canons:
        return False

    all_participants = {sender_canon} | recip_canons
    if not all_participants.issubset(allowed):
        return False

    # Must involve the friend (excludes self-notes from me -> me)
    return canon_friend in all_participants


def clean_subject(raw_subject: str) -> str:
    """Strip Re:/Fwd:/תשובה: prefixes for clean thread titles."""
    decoded = decode_mime_header(raw_subject)
    cleaned = SUBJECT_PREFIX_RE.sub("", decoded).strip()
    return cleaned or decoded or "(No subject)"


class _HTMLToTextParser(HTMLParser):
    """Extract clean readable plain text from HTML email while skipping quote containers."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._chunks: list[str] = []
        self._skip_depth = 0
        self._truncate_rest = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        tag_l = tag.lower()
        if self._truncate_rest:
            return

        attr_map = {k.lower(): (v or "") for k, v in attrs}
        elem_id = attr_map.get("id", "").strip().lower()
        # Outlook Web inserts `<div id="appendonsend"></div>` immediately above the quoted history
        if elem_id == "appendonsend":
            self._truncate_rest = True
            return

        if self._skip_depth > 0:
            if tag_l not in VOID_HTML_TAGS:
                self._skip_depth += 1
            return

        classes = set(attr_map.get("class", "").lower().split())
        is_quote_container = (
            tag_l in {"script", "style", "head", "title", "noscript"}
            or bool(classes & QUOTE_CLASSES)
            or elem_id in QUOTE_IDS
            or (tag_l == "blockquote" and attr_map.get("type", "").lower() == "cite")
        )
        if is_quote_container:
            if tag_l not in VOID_HTML_TAGS:
                self._skip_depth = 1
            return

        if tag_l == "br":
            self._chunks.append("\n")
        elif tag_l == "li":
            self._chunks.append("\n• ")
        elif tag_l in BLOCK_HTML_TAGS:
            self._chunks.append("\n")

    def handle_endtag(self, tag: str) -> None:
        tag_l = tag.lower()
        if self._truncate_rest or tag_l in VOID_HTML_TAGS:
            return
        if self._skip_depth > 0:
            self._skip_depth -= 1
            return
        if tag_l in {"p", "div", "tr", "blockquote", "h1", "h2", "h3", "h4", "ul", "ol"}:
            self._chunks.append("\n")

    def handle_data(self, data: str) -> None:
        if self._truncate_rest or self._skip_depth > 0:
            return
        self._chunks.append(data)

    def get_text(self) -> str:
        raw = html.unescape("".join(self._chunks))
        raw = raw.replace("\xa0", " ")
        return raw


def html_to_clean_text(raw_html: str) -> str:
    parser = _HTMLToTextParser()
    try:
        parser.feed(raw_html)
        parser.close()
        return parser.get_text()
    except Exception:
        # Fallback for severely malformed legacy SGML/HTML declarations
        stripped = re.sub(r"(?is)<(script|style|head).*?>.*?</\1>", " ", raw_html)
        stripped = re.sub(r"(?i)<br\s*/?>|</p>|</div>|</tr>|</li>", "\n", stripped)
        stripped = re.sub(r"<[^>]+>", "", stripped)
        return html.unescape(stripped).replace("\xa0", " ")


def _normalize_for_match(s: str) -> str:
    return BIDI_CONTROL_RE.sub("", s).strip()


def _is_attribution_block(joined: str) -> bool:
    norm = _normalize_for_match(joined)
    if not norm or not norm.endswith(":"):
        return False
    for pat in ATTRIBUTION_PATTERNS:
        if pat.match(norm):
            return True
    return False


def strip_quoted_replies(raw_text: str) -> str:
    """Strip quoted reply tails (English & Hebrew) while keeping original text intact."""
    if not raw_text:
        return ""

    text = raw_text.replace("\r\n", "\n").replace("\r", "\n")
    lines = [line.rstrip() for line in text.split("\n")]

    cut_idx: int | None = None
    n = len(lines)

    for i in range(n):
        stripped = _normalize_for_match(lines[i])
        if not stripped:
            continue

        # 1. Explicit "--- Original Message ---" / Outlook divider
        if ORIGINAL_MSG_DIVIDER_RE.match(stripped):
            cut_idx = i
            break

        # 2. Outlook / Apple Mail "From: ... \n Sent:/Date: ..." header block
        if HEADER_BLOCK_START_RE.match(stripped) and i + 1 < n:
            next_non_empty = ""
            for j in range(i + 1, min(i + 4, n)):
                cand = _normalize_for_match(lines[j])
                if cand:
                    next_non_empty = cand
                    break
            if next_non_empty and HEADER_BLOCK_SECOND_RE.match(next_non_empty):
                cut_idx = i
                break

        # 3. Single-line or wrapped (up to 3 lines) "On ... wrote:" / "בתאריך ... מאת ...:"
        # Verify either a ">" quote line follows soon after, or it contains an email/date marker
        for span in (1, 2, 3):
            if i + span > n:
                break
            chunk_lines = [lines[k].strip() for k in range(i, i + span)]
            if span > 1 and any(not cl or cl.startswith(">") for cl in chunk_lines):
                break
            joined = " ".join(chunk_lines)
            if _is_attribution_block(joined):
                cut_idx = i
                break
        if cut_idx is not None:
            break

    if cut_idx is not None:
        kept = lines[:cut_idx]
    else:
        kept = list(lines)

    # 4. Strip trailing `>` quoted blocks at the bottom of the message
    idx = len(kept) - 1
    while idx >= 0 and not kept[idx].strip():
        idx -= 1

    saw_trailing_quote = False
    while idx >= 0:
        s = kept[idx].lstrip()
        if s.startswith(">"):
            saw_trailing_quote = True
            idx -= 1
        elif saw_trailing_quote and not s:
            # Check if there are still more `>` lines right above a blank quoted line
            probe = idx - 1
            while probe >= 0 and not kept[probe].strip():
                probe -= 1
            if probe >= 0 and kept[probe].lstrip().startswith(">"):
                idx = probe
            else:
                break
        else:
            break

    if saw_trailing_quote:
        # Also remove an attribution line ending in ':' directly above the `>` block
        while idx >= 0 and not kept[idx].strip():
            idx -= 1
        if idx >= 0 and _normalize_for_match(kept[idx]).endswith(":"):
            idx -= 1
        kept = kept[: idx + 1]

    # Collapse 3+ consecutive blank lines down to 2 for clean typography
    cleaned = "\n".join(kept).strip()
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)

    # Safety fallback: never wipe out a non-empty message completely if the whole body
    # looked like a quote (e.g. a forwarded poem or ">" styled message)
    if not cleaned and raw_text.strip():
        fallback = re.sub(r"\n{3,}", "\n\n", text.strip())
        return fallback

    return cleaned


def _decode_gmail_b64(data: str) -> bytes:
    cleaned = re.sub(r"\s+", "", data)
    padded = cleaned + "=" * (-len(cleaned) % 4)
    try:
        return base64.urlsafe_b64decode(padded)
    except Exception:
        return base64.b64decode(padded.replace("-", "+").replace("_", "/"), validate=False)


def extract_body_from_gmail_payload(payload: dict[str, Any]) -> str:
    """Walk a Gmail API `message.payload` MIME tree and return cleaned message text."""
    plain_parts: list[str] = []
    html_parts: list[str] = []

    def walk(part: dict[str, Any]) -> None:
        mime_type = (part.get("mimeType") or "").lower()
        filename = part.get("filename") or ""
        headers = {
            (h.get("name") or "").lower(): (h.get("value") or "")
            for h in (part.get("headers") or [])
        }
        disp = headers.get("content-disposition", "").lower()
        if filename or disp.startswith("attachment"):
            return

        parts = part.get("parts")
        if parts:
            for sub in parts:
                walk(sub)
            return

        body_data = (part.get("body") or {}).get("data")
        if not body_data:
            return
        raw_bytes = _decode_gmail_b64(body_data)

        # Detect charset from Content-Type if specified, defaulting to utf-8
        charset = "utf-8"
        ct = headers.get("content-type", "")
        m = re.search(r'charset=["\']?([a-zA-Z0-9._-]+)', ct, re.IGNORECASE)
        if m:
            charset = m.group(1)
        try:
            decoded = raw_bytes.decode(charset, errors="replace")
        except LookupError:
            decoded = raw_bytes.decode("utf-8", errors="replace")

        if mime_type == "text/plain":
            plain_parts.append(decoded)
        elif mime_type == "text/html":
            html_parts.append(decoded)

    walk(payload)

    plain_stripped = ""
    if plain_parts:
        plain_stripped = strip_quoted_replies("\n\n".join(plain_parts))

    html_stripped = ""
    if html_parts:
        html_text = html_to_clean_text("\n\n".join(html_parts))
        html_stripped = strip_quoted_replies(html_text)

    if plain_stripped and html_stripped:
        # If HTML had an explicit `.gmail_quote` container that stripped cleanly while
        # plain-text missed an unusual localized attribution header, HTML will be notably
        # shorter while matching the opening text. Prefer plain-text formatting unless
        # plain-text retained >40% extra trailing quoted text.
        if len(html_stripped) >= 15 and len(plain_stripped) > len(html_stripped) * 1.6 + 120:
            return html_stripped
        return plain_stripped

    return plain_stripped or html_stripped


def extract_body_from_email_message(msg: email.message.Message) -> str:
    """Extract cleaned message text from a Python stdlib `email.message.Message` (.mbox)."""
    plain_parts: list[str] = []
    html_parts: list[str] = []

    for part in msg.walk():
        if part.is_multipart():
            continue
        disp = (part.get("Content-Disposition") or "").lower()
        if part.get_filename() or disp.startswith("attachment"):
            continue
        ctype = part.get_content_type().lower()
        if ctype not in {"text/plain", "text/html"}:
            continue
        payload = part.get_payload(decode=True)
        if not isinstance(payload, bytes):
            continue
        charset = part.get_content_charset() or "utf-8"
        try:
            decoded = payload.decode(charset, errors="replace")
        except LookupError:
            decoded = payload.decode("utf-8", errors="replace")
        if ctype == "text/plain":
            plain_parts.append(decoded)
        else:
            html_parts.append(decoded)

    plain_stripped = strip_quoted_replies("\n\n".join(plain_parts)) if plain_parts else ""
    html_stripped = (
        strip_quoted_replies(html_to_clean_text("\n\n".join(html_parts)))
        if html_parts
        else ""
    )
    if plain_stripped and html_stripped:
        if len(html_stripped) >= 15 and len(plain_stripped) > len(html_stripped) * 1.6 + 120:
            return html_stripped
        return plain_stripped
    return plain_stripped or html_stripped


def parse_date_header(date_hdr: str | None, fallback_epoch_ms: int | None = None) -> tuple[int, str]:
    """Return `(unix_ts_seconds, iso8601_with_original_offset)`."""
    if date_hdr:
        try:
            parsed_dt = email.utils.parsedate_to_datetime(decode_mime_header(date_hdr))
            if parsed_dt.tzinfo is None:
                parsed_dt = parsed_dt.replace(tzinfo=dt.timezone.utc)
            return int(parsed_dt.timestamp()), parsed_dt.isoformat(timespec="seconds")
        except Exception:
            pass
    if fallback_epoch_ms is not None:
        ts = int(fallback_epoch_ms) // 1000
        parsed_dt = dt.datetime.fromtimestamp(ts, tz=dt.timezone.utc)
        return ts, parsed_dt.isoformat(timespec="seconds")
    now = dt.datetime.now(dt.timezone.utc)
    return int(now.timestamp()), now.isoformat(timespec="seconds")
