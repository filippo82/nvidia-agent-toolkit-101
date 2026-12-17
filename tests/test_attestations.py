"""Public attestation downloads use no GitHub credentials or live network in tests."""

import hashlib
import importlib.util
import io
import json
import sys
from pathlib import Path
from types import SimpleNamespace
from urllib.error import HTTPError

import pytest

path = Path(__file__).resolve().parents[1] / "scripts/fetch_attestations.py"
spec = importlib.util.spec_from_file_location("fetch_attestations", path)
fetcher = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fetcher)


def test_anonymous_provenance(tmp_path, monkeypatch, capsys):
    artifact = tmp_path / "SHA256SUMS"
    artifact.write_bytes(b"sample")
    digest = hashlib.sha256(artifact.read_bytes()).hexdigest()
    url = "https://storage.example/bundle.json.sn?sig=private-marker"
    inline = {"dsseEnvelope": {"payload": "first"}}
    linked = {"dsseEnvelope": {"payload": "second"}}
    monkeypatch.setenv("GH_TOKEN", "private-marker")
    monkeypatch.setenv("GITHUB_TOKEN", "private-marker")

    def respond(request, **kwargs):
        assert not request.has_header("Authorization")
        if request.full_url == url:
            return io.BytesIO(b"compressed")
        assert request.full_url == (
            f"https://api.github.com/repos/NVIDIA/NemoClaw/attestations/sha256:{digest}"
            "?predicate_type=provenance"
        )
        data = {"attestations": [{"bundle": inline}, {"bundle_url": url}]}
        return io.BytesIO(json.dumps(data).encode())

    def decompress(raw, *, max_output_size):
        assert raw == b"compressed" and max_output_size == fetcher.LIMIT
        return json.dumps(linked).encode()

    fake = SimpleNamespace(
        snappy=SimpleNamespace(decompress_raw=decompress), DecompressionError=ValueError
    )
    monkeypatch.setitem(sys.modules, "cramjam", fake)
    monkeypatch.setattr(fetcher, "urlopen", respond)
    fetcher.main(artifact)
    assert [json.loads(line) for line in capsys.readouterr().out.splitlines()] == [inline, linked]


@pytest.mark.parametrize(
    "entries",
    [[], [{}], [{"bundle": {}}], [{"bundle_url": "http://example.org/?sig=private-marker"}]],
)
def test_unusable_provenance(tmp_path, monkeypatch, entries):
    artifact = tmp_path / "artifact"
    artifact.touch()
    data = json.dumps({"attestations": entries}).encode()
    monkeypatch.setattr(fetcher, "urlopen", lambda *a, **kw: io.BytesIO(data))
    with pytest.raises(SystemExit, match="Cannot load public provenance") as exc:
        fetcher.main(artifact)
    assert "private-marker" not in str(exc.value)


def test_anonymous_rate_limit(tmp_path, monkeypatch):
    artifact = tmp_path / "artifact"
    artifact.touch()

    def exhausted(*args, **kwargs):
        headers = {"X-RateLimit-Remaining": "0", "X-RateLimit-Reset": "1797507505"}
        raise HTTPError("private-marker", 403, "quota", headers, None)

    monkeypatch.setattr(fetcher, "urlopen", exhausted)
    with pytest.raises(SystemExit, match="Retry after 2026-12-17 11:38:25 UTC") as exc:
        fetcher.main(artifact)
    assert "private-marker" not in str(exc.value)
