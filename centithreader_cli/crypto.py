"""AES-256-GCM + PBKDF2-SHA256 + gzip archive encryption compatible with Web Crypto API.

Binary format for `archive.enc`:
  Bytes 0..3   : Magic ASCII b"CTHR"
  Byte  4      : Format version uint8 (1)
  Bytes 5..8   : PBKDF2-SHA256 iteration count uint32 big-endian (default 600,000)
  Bytes 9..24  : Random salt (16 bytes)
  Bytes 25..36 : Random AES-GCM IV / nonce (12 bytes)
  Bytes 37..N  : AES-256-GCM ciphertext + 16-byte authentication tag
                 (AAD = Bytes 0..8, authenticating magic, version, and iteration count;
                  plaintext = gzip-compressed UTF-8 JSON archive)
"""

from __future__ import annotations

import datetime as dt
import gzip
import hashlib
import json
import os
import secrets
import struct
from typing import Any

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

MAGIC = b"CTHR"
FORMAT_VERSION = 1
DEFAULT_ITERATIONS = 600_000
SALT_LEN = 16
NONCE_LEN = 12
HEADER_STRUCT = struct.Struct(">4sBI")  # 9 bytes: magic (4), version (1), iterations (4)

# Curated unambiguous wordlist (256 memorable words -> 8 bits/word) for strong passphrases
WORDLIST: tuple[str, ...] = (
    "acorn", "agate", "alder", "amber", "anchor", "anvil", "apple", "apron",
    "arbor", "argon", "arrow", "aspen", "atlas", "attic", "autumn", "badger",
    "bakery", "balsam", "bamboo", "banjo", "barley", "basalt", "basin", "beacon",
    "beech", "velvet", "berry", "birch", "bison", "bistro", "blanket", "blossom",
    "bobcat", "bonfire", "bonsai", "border", "boulder", "bramble", "breeze", "bridge",
    "bronze", "brook", "buckle", "button", "cabin", "cactus", "cairn", "camel",
    "camera", "candle", "canyon", "canvas", "capers", "caravan", "carbon", "carol",
    "carpet", "carrot", "cashew", "castle", "cedar", "cellar", "cello", "chalet",
    "chalk", "cherry", "chess", "chime", "cider", "cinder", "cinema", "citron",
    "citrus", "cliff", "cloak", "clover", "cobalt", "cobble", "cocoa", "coffee",
    "comet", "compass", "copper", "coral", "acacia", "cosmos", "cotton", "cradle",
    "crane", "crater", "creek", "cricket", "crocus", "crown", "crystal", "curtain",
    "cypress", "dagger", "dahlia", "daisy", "dancer", "dawn", "delta", "desert",
    "dewdrop", "diadem", "dimple", "dinghy", "dolphin", "domino", "donkey", "dormer",
    "dragon", "drift", "drizzle", "drum", "dusk", "eagle", "easel", "echo",
    "eclipse", "acorn2", "ember", "emerald", "enamel", "engine", "epoch", "equinox",
    "errand", "estuary", "fable", "falcon", "feather", "fennel", "ferry", "fiddle",
    "figtree", "finch", "fjord", "flannel", "flint", "flora", "flute", "folder",
    "forest", "fossil", "fountain", "foxglove", "fresco", "frost", "gable", "galaxy",
    "galleon", "garden", "garnet", "gazebo", "gecko", "geyser", "ginger", "glacier",
    "glade", "glider", "granite", "gravel", "grove", "guitar", "harbor", "harvest",
    "hazel", "hearth", "heather", "helmet", "heron", "hibiscus", "hickory", "hilltop",
    "hollow", "honey", "horizon", "hornet", "humus", "hunter", "hyacinth", "icicle",
    "indigo", "inkwell", "island", "ivory", "jacket", "jasper", "jigsaw", "journal",
    "juniper", "kayak", "kettle", "keyhole", "kiln", "kimono", "kingdom", "kitchen",
    "koala", "lagoon", "lantern", "lapel", "larch", "lark", "lasso", "latch",
    "laurel", "lavender", "ledger", "lemon", "lentil", "letter", "library", "lichen",
    "lilac", "linen", "linnet", "locket", "locust", "lodge", "lotus", "lumber",
    "lyric", "magnet", "magpie", "mallet", "mango", "mantle", "maple", "marble",
    "marina", "market", "marmot", "meadow", "melody", "merino", "meteor", "mill",
    "mimosa", "mineral", "mint", "mirror", "mitten", "monarch", "monsoon", "mosaic",
    "moss", "muffin", "mulberry", "museum", "mustard", "myrtle", "napkin", "nebula",
)


def generate_passphrase(num_words: int = 6) -> str:
    """Generate a high-entropy memorable passphrase (~58 bits entropy with 6 words + 3 digits)."""
    pool = tuple(w for w in WORDLIST if w != "acorn2") + ("osprey",)
    chosen = [secrets.choice(pool) for _ in range(num_words)]
    digits = f"{secrets.randbelow(900) + 100}"
    return "-".join(chosen + [digits])


def derive_key(passphrase: str, salt: bytes, iterations: int = DEFAULT_ITERATIONS) -> bytes:
    if not passphrase or len(passphrase.strip()) < 8:
        raise ValueError("Passphrase must be at least 8 characters long.")
    return hashlib.pbkdf2_hmac(
        "sha256",
        passphrase.encode("utf-8"),
        salt,
        iterations,
        dklen=32,
    )


def encrypt_archive(
    archive: dict[str, Any],
    passphrase: str,
    iterations: int = DEFAULT_ITERATIONS,
) -> tuple[bytes, dict[str, Any]]:
    """Serialize, gzip, and AES-256-GCM encrypt an archive dict.

    Returns `(encrypted_bytes, version_manifest_dict)`.
    """
    json_bytes = json.dumps(archive, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    compressed = gzip.compress(json_bytes, compresslevel=9, mtime=0)

    salt = os.urandom(SALT_LEN)
    nonce = os.urandom(NONCE_LEN)
    key = derive_key(passphrase, salt, iterations)

    header = HEADER_STRUCT.pack(MAGIC, FORMAT_VERSION, iterations)
    ciphertext_and_tag = AESGCM(key).encrypt(nonce, compressed, header)
    blob = header + salt + nonce + ciphertext_and_tag

    digest = hashlib.sha256(blob).hexdigest()
    now_iso = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    manifest = {
        "format": FORMAT_VERSION,
        "hash": digest[:16],
        "bytes": len(blob),
        "updatedAt": now_iso,
    }
    return blob, manifest


def decrypt_archive(blob: bytes, passphrase: str) -> dict[str, Any]:
    """Decrypt and decompress an `archive.enc` blob (used for CLI verification and tests)."""
    min_len = HEADER_STRUCT.size + SALT_LEN + NONCE_LEN + 16
    if len(blob) < min_len:
        raise ValueError("Encrypted archive is truncated or invalid.")

    header = blob[: HEADER_STRUCT.size]
    magic, version, iterations = HEADER_STRUCT.unpack(header)
    if magic != MAGIC:
        raise ValueError("Invalid archive header magic.")
    if version != FORMAT_VERSION:
        raise ValueError(f"Unsupported archive format version: {version}")
    if iterations < 10_000 or iterations > 10_000_000:
        raise ValueError(f"Invalid PBKDF2 iteration count: {iterations}")

    offset = HEADER_STRUCT.size
    salt = blob[offset : offset + SALT_LEN]
    offset += SALT_LEN
    nonce = blob[offset : offset + NONCE_LEN]
    offset += NONCE_LEN
    ciphertext_and_tag = blob[offset:]

    key = derive_key(passphrase, salt, iterations)
    compressed = AESGCM(key).decrypt(nonce, ciphertext_and_tag, header)
    raw_json = gzip.decompress(compressed)
    return json.loads(raw_json.decode("utf-8"))
