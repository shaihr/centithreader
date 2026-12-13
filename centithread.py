#!/usr/bin/env python3
"""Centithreader CLI: sync 1-on-1 Gmail correspondence and publish an AES-256-GCM encrypted PWA archive."""

from __future__ import annotations

import argparse
import getpass
import json
import os
from pathlib import Path
import subprocess
import sys
from typing import Any

from centithreader_cli.crypto import (
    DEFAULT_ITERATIONS,
    decrypt_archive,
    encrypt_archive,
    generate_passphrase,
)
from centithreader_cli.demo import build_demo_archive
from centithreader_cli.gmail_sync import (
    get_valid_access_token,
    import_from_mbox,
    sync_from_gmail,
)
from centithreader_cli.storage import LocalCache, REPO_ROOT, get_safe_state_dir

DEFAULT_DATA_DIR = REPO_ROOT / "docs" / "data"


def _prompt_passphrase(confirm: bool = False, explicit: str | None = None) -> str:
    if explicit:
        pw = explicit.strip()
    elif os.environ.get("CENTITHREADER_PASSPHRASE"):
        pw = os.environ["CENTITHREADER_PASSPHRASE"].strip()
    else:
        pw = getpass.getpass("Archive passphrase (min 8 chars): ").strip()
        if confirm:
            pw2 = getpass.getpass("Confirm archive passphrase: ").strip()
            if pw != pw2:
                raise SystemExit("Error: passphrases did not match.")

    if len(pw) < 8:
        raise SystemExit("Error: passphrase must be at least 8 characters long.")
    return pw


def _write_encrypted_bundle(
    archive: dict[str, Any],
    passphrase: str,
    out_dir: Path,
    iterations: int = DEFAULT_ITERATIONS,
) -> tuple[Path, Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    blob, manifest = encrypt_archive(archive, passphrase, iterations=iterations)

    # Round-trip self-check before writing to disk
    verified = decrypt_archive(blob, passphrase)
    if verified.get("stats", {}).get("messageCount") != archive.get("stats", {}).get("messageCount"):
        raise RuntimeError("Encryption round-trip verification failed!")

    enc_path = out_dir / "archive.enc"
    ver_path = out_dir / "version.json"

    tmp_enc = enc_path.with_suffix(".enc.tmp")
    tmp_enc.write_bytes(blob)
    tmp_enc.replace(enc_path)

    tmp_ver = ver_path.with_suffix(".json.tmp")
    tmp_ver.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    tmp_ver.replace(ver_path)

    stats = archive["stats"]
    kb = len(blob) / 1024.0
    print(
        f"\nEncrypted {stats['messageCount']} emails across {stats['threadCount']} threads "
        f"-> {enc_path.relative_to(REPO_ROOT) if enc_path.is_relative_to(REPO_ROOT) else enc_path} "
        f"({kb:.1f} KB, AES-256-GCM, PBKDF2 {iterations:,} iterations)"
    )
    return enc_path, ver_path


def _git_push_encrypted_data(enc_path: Path, ver_path: Path) -> None:
    """Stage ONLY the encrypted archive and version manifest, commit, and push."""
    rel_enc = str(enc_path.relative_to(REPO_ROOT))
    rel_ver = str(ver_path.relative_to(REPO_ROOT))

    subprocess.run(["git", "add", "--", rel_enc, rel_ver], cwd=REPO_ROOT, check=True)
    diff = subprocess.run(
        ["git", "diff", "--cached", "--quiet", "--", rel_enc, rel_ver],
        cwd=REPO_ROOT,
        check=False,
    )
    if diff.returncode == 0:
        print("Git: encrypted archive unchanged, nothing to commit.")
        return

    subprocess.run(
        ["git", "commit", "--only", rel_enc, rel_ver, "-m", "Update encrypted centithread archive"],
        cwd=REPO_ROOT,
        check=True,
    )
    subprocess.run(["git", "push"], cwd=REPO_ROOT, check=True)
    print("Pushed updated encrypted archive to GitHub!")


def cmd_keygen(args: argparse.Namespace) -> int:
    print("\nSuggested high-entropy memorable passphrases (pick one to share with your friend):\n")
    for _ in range(3):
        print(f"  {generate_passphrase(args.words)}")
    print("\nTip: Store it in your password manager; your phone browser can remember it after unlocking once.")
    return 0


def cmd_auth(args: argparse.Namespace) -> int:
    state_dir = get_safe_state_dir(args.state_dir)
    get_valid_access_token(
        state_dir,
        credentials_arg=args.credentials,
        force_reauth=True,
        manual_auth=args.manual_auth,
    )
    print("Gmail read-only authentication succeeded!")
    return 0


def cmd_sync(args: argparse.Namespace) -> int:
    state_dir = get_safe_state_dir(args.state_dir)
    cache = LocalCache(state_dir / "cache.sqlite")
    try:
        friend_email = (args.friend or cache.get_meta("friend_email") or "").strip()
        if not friend_email or "@" not in friend_email:
            raise SystemExit(
                "Error: please specify your friend's email address with --friend friend@gmail.com "
                "(remembered automatically on subsequent runs)."
            )

        token = get_valid_access_token(
            state_dir,
            credentials_arg=args.credentials,
            manual_auth=args.manual_auth,
        )
        my_email, kept, _ = sync_from_gmail(
            cache,
            access_token=token,
            friend_email=friend_email,
            my_email_override=args.me,
            workers=args.workers,
        )

        if args.my_name:
            cache.set_meta("my_name", args.my_name.strip())
        if args.friend_name:
            cache.set_meta("friend_name", args.friend_name.strip())

        archive = cache.build_archive(
            my_email=my_email,
            friend_email=friend_email,
            my_name_override=args.my_name or cache.get_meta("my_name"),
            friend_name_override=args.friend_name or cache.get_meta("friend_name"),
        )
        if archive["stats"]["messageCount"] == 0:
            print("Warning: 0 matching 1-on-1 emails found. Archive not written.")
            return 1

        is_first_write = not (Path(args.out_dir) / "archive.enc").exists()
        passphrase = _prompt_passphrase(confirm=is_first_write, explicit=args.passphrase)
        enc_path, ver_path = _write_encrypted_bundle(
            archive,
            passphrase,
            Path(args.out_dir).resolve(),
            iterations=args.iterations,
        )
        if args.push:
            _git_push_encrypted_data(enc_path, ver_path)
        elif kept > 0:
            print("Run with --push (or commit docs/data/archive.enc & docs/data/version.json) to publish.")
        return 0
    finally:
        cache.close()


def cmd_import_mbox(args: argparse.Namespace) -> int:
    state_dir = get_safe_state_dir(args.state_dir)
    cache = LocalCache(state_dir / "cache.sqlite")
    try:
        kept, skipped = import_from_mbox(
            cache,
            mbox_path=Path(args.mbox).expanduser().resolve(),
            my_email=args.me,
            friend_email=args.friend,
        )
        print(f"Imported {kept} 1-on-1 messages from .mbox (skipped {skipped} non-matching messages).")
        if args.my_name:
            cache.set_meta("my_name", args.my_name.strip())
        if args.friend_name:
            cache.set_meta("friend_name", args.friend_name.strip())

        archive = cache.build_archive(
            my_email=args.me,
            friend_email=args.friend,
            my_name_override=args.my_name or cache.get_meta("my_name"),
            friend_name_override=args.friend_name or cache.get_meta("friend_name"),
        )
        if archive["stats"]["messageCount"] == 0:
            print("Warning: 0 matching 1-on-1 emails found in .mbox.")
            return 1

        passphrase = _prompt_passphrase(confirm=False, explicit=args.passphrase)
        enc_path, ver_path = _write_encrypted_bundle(
            archive,
            passphrase,
            Path(args.out_dir).resolve(),
            iterations=args.iterations,
        )
        if args.push:
            _git_push_encrypted_data(enc_path, ver_path)
        return 0
    finally:
        cache.close()


def cmd_pack(args: argparse.Namespace) -> int:
    state_dir = get_safe_state_dir(args.state_dir)
    cache = LocalCache(state_dir / "cache.sqlite")
    try:
        my_email = (args.me or cache.get_meta("my_email") or "").strip()
        friend_email = (args.friend or cache.get_meta("friend_email") or "").strip()
        if not my_email or not friend_email:
            raise SystemExit("Error: no cached sync metadata found; run `sync` or `import-mbox` first.")

        archive = cache.build_archive(
            my_email=my_email,
            friend_email=friend_email,
            my_name_override=args.my_name or cache.get_meta("my_name"),
            friend_name_override=args.friend_name or cache.get_meta("friend_name"),
        )
        if archive["stats"]["messageCount"] == 0:
            raise SystemExit("Error: local cache has 0 messages for this friend.")

        passphrase = _prompt_passphrase(confirm=True, explicit=args.passphrase)
        enc_path, ver_path = _write_encrypted_bundle(
            archive,
            passphrase,
            Path(args.out_dir).resolve(),
            iterations=args.iterations,
        )
        if args.push:
            _git_push_encrypted_data(enc_path, ver_path)
        return 0
    finally:
        cache.close()


def cmd_demo(args: argparse.Namespace) -> int:
    archive = build_demo_archive()
    passphrase = (args.passphrase or "centithread-demo").strip()
    _write_encrypted_bundle(
        archive,
        passphrase,
        Path(args.out_dir).resolve(),
        iterations=args.iterations,
    )
    print(f"Demo archive ready! Unlock in the browser with passphrase: {passphrase}")
    return 0


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="centithread.py",
        description="Sync 1-on-1 Gmail centithreads and encrypt them into a static offline PWA archive.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_key = sub.add_parser("keygen", help="Generate strong memorable passphrases")
    p_key.add_argument("--words", type=int, default=5, help="Number of words (default: 5)")
    p_key.set_defaults(func=cmd_keygen)

    p_auth = sub.add_parser("auth", help="Authorize read-only Gmail Desktop OAuth access")
    p_auth.add_argument("--credentials", help="Path to Google Cloud Desktop OAuth credentials JSON")
    p_auth.add_argument("--manual-auth", action="store_true", help="Copy/paste redirect URL manually (for SSH)")
    p_auth.add_argument("--state-dir", help="Custom private state dir outside repo (default: ~/.centithreader)")
    p_auth.set_defaults(func=cmd_auth)

    p_sync = sub.add_parser("sync", help="Incrementally sync Gmail threads and encrypt docs/data/archive.enc")
    p_sync.add_argument("--friend", help="Friend's email address (saved after first run)")
    p_sync.add_argument("--me", help="Override your own email address (auto-detected from Gmail profile)")
    p_sync.add_argument("--my-name", help="Display name override for you")
    p_sync.add_argument("--friend-name", help="Display name override for your friend")
    p_sync.add_argument("--credentials", help="Path to Google Cloud Desktop OAuth credentials JSON")
    p_sync.add_argument("--manual-auth", action="store_true", help="Copy/paste redirect URL manually")
    p_sync.add_argument("--passphrase", help="Passphrase (prefer interactive prompt or CENTITHREADER_PASSPHRASE)")
    p_sync.add_argument("--iterations", type=int, default=DEFAULT_ITERATIONS, help="PBKDF2 iterations")
    p_sync.add_argument("--workers", type=int, default=8, help="Concurrent Gmail fetch workers (default: 8)")
    p_sync.add_argument("--out-dir", default=str(DEFAULT_DATA_DIR), help="Encrypted output directory")
    p_sync.add_argument("--state-dir", help="Custom private state dir outside repo (default: ~/.centithreader)")
    p_sync.add_argument("--push", action="store_true", help="Git commit & push archive.enc + version.json")
    p_sync.set_defaults(func=cmd_sync)

    p_mbox = sub.add_parser("import-mbox", help="Import from a Google Takeout .mbox file and encrypt")
    p_mbox.add_argument("mbox", help="Path to .mbox file")
    p_mbox.add_argument("--me", required=True, help="Your email address")
    p_mbox.add_argument("--friend", required=True, help="Friend's email address")
    p_mbox.add_argument("--my-name", help="Display name override for you")
    p_mbox.add_argument("--friend-name", help="Display name override for your friend")
    p_mbox.add_argument("--passphrase", help="Passphrase (prefer interactive prompt)")
    p_mbox.add_argument("--iterations", type=int, default=DEFAULT_ITERATIONS, help="PBKDF2 iterations")
    p_mbox.add_argument("--out-dir", default=str(DEFAULT_DATA_DIR), help="Encrypted output directory")
    p_mbox.add_argument("--state-dir", help="Custom private state dir outside repo (default: ~/.centithreader)")
    p_mbox.add_argument("--push", action="store_true", help="Git commit & push archive.enc + version.json")
    p_mbox.set_defaults(func=cmd_import_mbox)

    p_pack = sub.add_parser("pack", help="Re-encrypt from local SQLite cache (e.g. to rotate passphrase)")
    p_pack.add_argument("--me", help="Your email address")
    p_pack.add_argument("--friend", help="Friend's email address")
    p_pack.add_argument("--my-name", help="Display name override for you")
    p_pack.add_argument("--friend-name", help="Display name override for your friend")
    p_pack.add_argument("--passphrase", help="New passphrase (prefer interactive prompt)")
    p_pack.add_argument("--iterations", type=int, default=DEFAULT_ITERATIONS, help="PBKDF2 iterations")
    p_pack.add_argument("--out-dir", default=str(DEFAULT_DATA_DIR), help="Encrypted output directory")
    p_pack.add_argument("--state-dir", help="Custom private state dir outside repo (default: ~/.centithreader)")
    p_pack.add_argument("--push", action="store_true", help="Git commit & push archive.enc + version.json")
    p_pack.set_defaults(func=cmd_pack)

    p_demo = sub.add_parser("demo", help="Generate a sample encrypted archive for UI testing")
    p_demo.add_argument("--passphrase", default="centithread-demo", help="Demo passphrase")
    p_demo.add_argument("--iterations", type=int, default=DEFAULT_ITERATIONS, help="PBKDF2 iterations")
    p_demo.add_argument("--out-dir", default=str(DEFAULT_DATA_DIR), help="Encrypted output directory")
    p_demo.set_defaults(func=cmd_demo)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_arg_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    sys.exit(main())
