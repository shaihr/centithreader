"""Unit tests for quote stripping, 1-on-1 filtering, .mbox threading, and Web Crypto compatibility."""

from __future__ import annotations

import base64
import email.message
import io
import json
import mailbox
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest import mock
import urllib.error

from centithreader_cli.crypto import decrypt_archive, encrypt_archive, generate_passphrase
from centithreader_cli.gmail_sync import (
    _is_gmail_rate_limit_http_error,
    import_from_mbox,
    sync_from_gmail,
)
from centithreader_cli.parser import (
    canonical_email,
    clean_subject,
    html_to_clean_text,
    is_strict_one_on_one,
    strip_quoted_replies,
)
from centithreader_cli.storage import LocalCache


class ParserAndCryptoTests(unittest.TestCase):
    def test_canonical_email_gmail_variants(self) -> None:
        self.assertEqual(
            canonical_email("Shai.HR+centi@googlemail.com"),
            "shaihr@gmail.com",
        )
        self.assertEqual(
            canonical_email("friend.name@custom-domain.co.il"),
            "friend.name@custom-domain.co.il",
        )

    def test_strict_one_on_one_filtering(self) -> None:
        me = "shai@gmail.com"
        friend = "amir@gmail.com"

        self.assertTrue(
            is_strict_one_on_one(
                {"from": ["Shai <s.hai+tag@googlemail.com>"], "to": ["Amir <amir@gmail.com>"]},
                me,
                friend,
            )
        )
        # Group email with 3rd party in CC must be rejected
        self.assertFalse(
            is_strict_one_on_one(
                {
                    "from": ["Shai <shai@gmail.com>"],
                    "to": ["Amir <amir@gmail.com>"],
                    "cc": ["Someone Else <other@gmail.com>"],
                },
                me,
                friend,
            )
        )
        # Self-email (me -> me) must be rejected
        self.assertFalse(
            is_strict_one_on_one(
                {"from": ["shai@gmail.com"], "to": ["shai+notes@gmail.com"]},
                me,
                friend,
            )
        )

    def test_clean_subject_english_and_hebrew(self) -> None:
        self.assertEqual(clean_subject("Re: Fwd: תשובה: Centithread #12"), "Centithread #12")

    def test_strip_wrapped_english_gmail_quote(self) -> None:
        raw = (
            "Loved that concert last night.\n\n"
            "Let's grab coffee next Tuesday.\n\n"
            "On Wed, May 14, 2014 at 10:42 PM, Amir Cohen\n"
            "<amir@example.com> wrote:\n"
            "> Are you going to the show downtown?\n"
            "> Let me know!"
        )
        self.assertEqual(
            strip_quoted_replies(raw),
            "Loved that concert last night.\n\nLet's grab coffee next Tuesday.",
        )

    def test_strip_hebrew_gmail_quote_with_bidi_marks(self) -> None:
        raw = (
            "רעיון מעולה, נדבר מחר בבוקר.\n\n"
            "\u200fבתאריך יום ה׳, 10 בנוב׳ 2016 ב-21:15 מאת אמיר כהן\n"
            "\u200e<amir@example.com>:\u200f\n"
            "> מה דעתך לצאת מוקדם בשישי?\n"
            "> יש מזג אוויר מצוין."
        )
        self.assertEqual(
            strip_quoted_replies(raw),
            "רעיון מעולה, נדבר מחר בבוקר.",
        )

    def test_strip_classic_date_first_and_outlook_headers(self) -> None:
        raw1 = (
            "Count me in!\n\n"
            "2009/4/14 Amir <amir@gmail.com>:\n"
            "> Checking if this reaches #100 before Pesach"
        )
        self.assertEqual(strip_quoted_replies(raw1), "Count me in!")

        raw2 = (
            "Got the tickets.\n\n"
            "-----Original Message-----\n"
            "From: Amir\n"
            "Sent: Monday, June 02, 2008 4:12 PM\n"
            "To: Shai\n"
            "Subject: Re: Centithread\n\n"
            "Did you manage to book?"
        )
        self.assertEqual(strip_quoted_replies(raw2), "Got the tickets.")

    def test_html_gmail_quote_container_removal(self) -> None:
        raw_html = (
            "<div dir='auto'>First paragraph.<br><br>Second paragraph.</div>"
            "<div class='gmail_extra'><br><div class='gmail_quote'>"
            "<div dir='ltr' class='gmail_attr'>On Mon, Jan 1, 2018, Amir wrote:<br></div>"
            "<blockquote class='gmail_quote'>Old quoted message that should vanish.</blockquote>"
            "</div></div>"
        )
        extracted = strip_quoted_replies(html_to_clean_text(raw_html))
        self.assertEqual(extracted, "First paragraph.\n\nSecond paragraph.")

    def test_mbox_import_and_webcrypto_decryption(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            mbox_file = tmp_path / "sample.mbox"
            box = mailbox.mbox(str(mbox_file), create=True)

            m1 = email.message.EmailMessage()
            m1["From"] = "Shai <shai@gmail.com>"
            m1["To"] = "Amir <amir@gmail.com>"
            m1["Subject"] = "Centithread Alpha"
            m1["Date"] = "Mon, 14 Apr 2008 09:15:00 +0300"
            m1["Message-ID"] = "<msg1@gmail.com>"
            m1["X-GM-THRID"] = "999111"
            m1.set_content("Opening email number one!")
            box.add(m1)

            m2 = email.message.EmailMessage()
            m2["From"] = "Amir <amir@gmail.com>"
            m2["To"] = "Shai <shai@gmail.com>"
            m2["Subject"] = "Re: Centithread Alpha"
            m2["Date"] = "Tue, 15 Apr 2008 21:30:00 +0300"
            m2["Message-ID"] = "<msg2@gmail.com>"
            m2["In-Reply-To"] = "<msg1@gmail.com>"
            m2["X-GM-THRID"] = "999111"
            m2.set_content(
                "Reply number two!\n\nOn Mon, Apr 14, 2008 at 9:15 AM, Shai <shai@gmail.com> wrote:\n> Opening email number one!"
            )
            box.add(m2)

            # Group message that should be excluded
            m3 = email.message.EmailMessage()
            m3["From"] = "Shai <shai@gmail.com>"
            m3["To"] = "Amir <amir@gmail.com>, Third <third@gmail.com>"
            m3["Subject"] = "Group lunch"
            m3["Date"] = "Wed, 16 Apr 2008 12:00:00 +0300"
            m3["Message-ID"] = "<msg3@gmail.com>"
            m3.set_content("Where should everyone eat?")
            box.add(m3)
            box.flush()
            box.close()

            cache = LocalCache(tmp_path / "cache.sqlite")
            try:
                kept, skipped = import_from_mbox(
                    cache,
                    mbox_path=mbox_file,
                    my_email="shai@gmail.com",
                    friend_email="amir@gmail.com",
                )
                self.assertEqual(kept, 2)
                self.assertEqual(skipped, 1)
                archive = cache.build_archive(
                    my_email="shai@gmail.com",
                    friend_email="amir@gmail.com",
                )
            finally:
                cache.close()

            self.assertEqual(archive["stats"]["threadCount"], 1)
            self.assertEqual(archive["stats"]["messageCount"], 2)
            self.assertEqual(archive["threads"][0]["messages"][1]["body"], "Reply number two!")

            pw = generate_passphrase(5)
            blob, _ = encrypt_archive(archive, pw, iterations=25_000)
            roundtrip = decrypt_archive(blob, pw)
            self.assertEqual(roundtrip["threads"][0]["messages"][0]["body"], "Opening email number one!")

            # Verify Node.js Web Crypto API + DecompressionStream('gzip') decrypts identically
            enc_file = tmp_path / "archive.enc"
            enc_file.write_bytes(blob)
            node_script = """
            const fs = require('fs');
            const { webcrypto } = require('crypto');
            const subtle = webcrypto.subtle;

            (async () => {
              const buf = fs.readFileSync(process.argv[1]);
              const pw = process.argv[2];
              const bytes = new Uint8Array(buf.buffer, buf.byteOffset, buf.byteLength);
              const magic = new TextDecoder().decode(bytes.slice(0, 4));
              if (magic !== 'CTHR') throw new Error('Bad magic');
              const view = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
              const version = view.getUint8(4);
              const iterations = view.getUint32(5, false);
              const header = bytes.slice(0, 9);
              const salt = bytes.slice(9, 25);
              const iv = bytes.slice(25, 37);
              const ciphertext = bytes.slice(37);

              const baseKey = await subtle.importKey(
                'raw',
                new TextEncoder().encode(pw),
                'PBKDF2',
                false,
                ['deriveKey']
              );
              const aesKey = await subtle.deriveKey(
                { name: 'PBKDF2', salt, iterations, hash: 'SHA-256' },
                baseKey,
                { name: 'AES-GCM', length: 256 },
                false,
                ['decrypt']
              );
              const compressed = await subtle.decrypt(
                { name: 'AES-GCM', iv, additionalData: header, tagLength: 128 },
                aesKey,
                ciphertext
              );
              const ds = new DecompressionStream('gzip');
              const decompressedStream = new Blob([compressed]).stream().pipeThrough(ds);
              const text = await new Response(decompressedStream).text();
              const parsed = JSON.parse(text);
              console.log(JSON.stringify({
                count: parsed.stats.messageCount,
                secondBody: parsed.threads[0].messages[1].body
              }));
            })();
            """
            proc = subprocess.run(
                ["node", "-e", node_script, str(enc_file), pw],
                capture_output=True,
                text=True,
                check=True,
            )
            self.assertIn('"count":2', proc.stdout)
            self.assertIn('"secondBody":"Reply number two!"', proc.stdout)

            # Verify Drive-free stateless seeding from decrypted archive
            ephemeral_cache = LocalCache(tmp_path / "ephemeral.sqlite")
            try:
                seeded = ephemeral_cache.seed_from_archive(roundtrip)
                self.assertEqual(seeded, 2)
                self.assertEqual(len(ephemeral_cache.get_seen_gmail_ids()), 2)
                rebuilt = ephemeral_cache.build_archive(
                    my_email="shai@gmail.com",
                    friend_email="amir@gmail.com",
                )
                self.assertEqual(rebuilt["stats"]["messageCount"], 2)
                self.assertEqual(rebuilt["threads"][0]["messages"][1]["body"], "Reply number two!")
            finally:
                ephemeral_cache.close()

    def test_gmail_threads_batching_and_403_quota_retry(self) -> None:
        exact_403_body = json.dumps(
            {
                "error": {
                    "code": 403,
                    "message": "Quota exceeded for quota metric 'Total Query Cost' and limit 'Units per minute per user'",
                    "errors": [{"reason": "rateLimitExceeded"}],
                    "status": "PERMISSION_DENIED",
                }
            }
        )
        self.assertTrue(_is_gmail_rate_limit_http_error(403, exact_403_body))
        self.assertFalse(_is_gmail_rate_limit_http_error(403, '{"error":{"message":"Invalid scope"}}'))

        def b64(text: str) -> str:
            return base64.urlsafe_b64encode(text.encode("utf-8")).decode("ascii")

        called_urls: list[str] = []
        threw_403_once = {"done": False}

        def fake_urlopen(req: object, timeout: float = 40) -> object:
            url = getattr(req, "full_url")
            called_urls.append(url)
            if "/profile" in url:
                payload = {"emailAddress": "shai@gmail.com"}
            elif "/messages?" in url:
                # 3 messages in the same centithread -> must batch into 1 `threads/t100` call!
                payload = {
                    "messages": [
                        {"id": "m1", "threadId": "t100"},
                        {"id": "m2", "threadId": "t100"},
                        {"id": "m3", "threadId": "t100"},
                    ]
                }
            elif "/threads/t100" in url:
                if not threw_403_once["done"]:
                    threw_403_once["done"] = True
                    raise urllib.error.HTTPError(
                        url,
                        403,
                        "Forbidden",
                        hdrs=None,  # type: ignore[arg-type]
                        fp=io.BytesIO(exact_403_body.encode("utf-8")),
                    )
                payload = {
                    "id": "t100",
                    "messages": [
                        {
                            "id": f"m{i}",
                            "threadId": "t100",
                            "internalDate": str((1500000000 + i * 3600) * 1000),
                            "payload": {
                                "mimeType": "text/plain",
                                "headers": [
                                    {"name": "From", "value": "Shai <shai@gmail.com>" if i % 2 else "Amir <amir@gmail.com>"},
                                    {"name": "To", "value": "Amir <amir@gmail.com>" if i % 2 else "Shai <shai@gmail.com>"},
                                    {"name": "Subject", "value": "Centithread #99"},
                                    {"name": "Message-ID", "value": f"<m{i}@gmail.com>"},
                                ],
                                "body": {"data": b64(f"Hello from email #{i}")},
                            },
                        }
                        for i in (1, 2, 3)
                    ],
                }
            else:
                raise AssertionError(f"Unexpected URL called: {url}")

            resp = mock.MagicMock()
            resp.read.return_value = json.dumps(payload).encode("utf-8")
            resp.__enter__.return_value = resp
            return resp

        with tempfile.TemporaryDirectory() as tmp:
            cache = LocalCache(Path(tmp) / "cache.sqlite")
            try:
                with (
                    mock.patch("urllib.request.urlopen", side_effect=fake_urlopen),
                    mock.patch("centithreader_cli.gmail_sync._QuotaPacer.notify_rate_limited"),
                ):
                    my_email, kept, skipped = sync_from_gmail(
                        cache,
                        access_token="fake_token",
                        friend_email="amir@gmail.com",
                    )
                self.assertEqual(my_email, "shai@gmail.com")
                self.assertEqual(kept, 3)
                self.assertEqual(skipped, 0)
                # Verify it fetched `threads/t100` (with 1 retry after 403) and NEVER `messages/m1..m3`
                self.assertTrue(any("/threads/t100" in u for u in called_urls))
                self.assertFalse(any("/messages/m" in u for u in called_urls))
            finally:
                cache.close()


if __name__ == "__main__":
    unittest.main()


