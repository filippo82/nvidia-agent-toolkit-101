# /// script
# requires-python = ">=3.13,<3.14"
# dependencies = ["cramjam==2.15.0"]
# ///
"""Fetch public NemoClaw provenance as JSON Lines for gh attestation verify --bundle."""

import hashlib
import json
import sys
from datetime import UTC, datetime
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

LIMIT = 16 * 1024 * 1024
API = "https://api.github.com/repos/NVIDIA/NemoClaw/attestations"


def download(url, headers=None):
    # Signed storage URLs must stay out of command arguments and error messages.
    if not isinstance(url, str) or not url.startswith("https://"):
        raise ValueError("Invalid attestation URL")
    with urlopen(Request(url, headers=headers or {}), timeout=30) as response:
        data = response.read(LIMIT + 1)
        if len(data) > LIMIT:
            raise ValueError("Oversized attestation response")
        return data


def fetch(artifact):
    with artifact.open("rb") as source:
        digest = hashlib.file_digest(source, "sha256").hexdigest()
    response = download(
        f"{API}/sha256:{digest}?predicate_type=provenance",
        {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2026-03-10"},
    )
    entries = json.loads(response)["attestations"]
    if not isinstance(entries, list) or not entries:
        raise ValueError("Missing provenance")
    for entry in entries:
        if entry.get("bundle_url"):
            raw = download(entry["bundle_url"])
            # GitHub's blob storage uses raw Snappy blocks, not framed streams.
            if not raw.lstrip().startswith(b"{"):
                from cramjam import DecompressionError, snappy

                try:
                    raw = bytes(snappy.decompress_raw(raw, max_output_size=LIMIT))
                except DecompressionError:
                    raise ValueError("Invalid compressed bundle") from None
            bundle = json.loads(raw)
        else:
            bundle = entry["bundle"]
        if not isinstance(bundle, dict) or not bundle.get("dsseEnvelope"):
            raise ValueError("Invalid provenance bundle")
        print(json.dumps(bundle, separators=(",", ":")))


def main(artifact):
    try:
        fetch(artifact)
    except HTTPError as exc:
        reset = exc.headers.get("X-RateLimit-Reset", "")
        if exc.code in (403, 429) and exc.headers.get("X-RateLimit-Remaining") == "0":
            when = "the quota resets"
            if reset.isdigit() and len(reset) <= 10:
                when = datetime.fromtimestamp(int(reset), UTC).strftime("%Y-%m-%d %H:%M:%S UTC")
            sys.exit(f"GitHub public API rate limit reached. Retry after {when}.")
        sys.exit(
            f"HTTP {exc.code} fetching public provenance for {artifact.name}. See docs/install.md."
        )
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        sys.exit(f"Cannot load public provenance for {artifact.name}. See docs/install.md.")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
