"""The bucket's operations that a test can check without the network."""

from __future__ import annotations

from typing import Any

import pytest

from services.r2_storage_service import r2_storage


class _RecordingClient:
    """An S3 client that only notes the copies it is asked for."""

    def __init__(self) -> None:
        self.copies: list[dict[str, Any]] = []

    def copy_object(self, **copy: Any) -> None:
        self.copies.append(copy)


def test_an_object_is_copied_inside_the_bucket_from_its_public_address(monkeypatch: pytest.MonkeyPatch) -> None:
    client: _RecordingClient = _RecordingClient()
    monkeypatch.setattr(r2_storage, "_client_or_fail", lambda: client)
    monkeypatch.setattr(r2_storage, "bucket_name", lambda: "bucket-test")
    monkeypatch.setattr(r2_storage, "public_url", lambda key: f"https://bucket.example/{key}")

    copy_url: str = r2_storage.copy_public_object(
        "https://bucket.example/images/cases/fake/1/site-7-problem.webp", "images/cases/fake/1/kept/site-7.webp"
    )

    assert copy_url == "https://bucket.example/images/cases/fake/1/kept/site-7.webp"
    assert client.copies == [
        {
            "Bucket": "bucket-test",
            "Key": "images/cases/fake/1/kept/site-7.webp",
            "CopySource": {"Bucket": "bucket-test", "Key": "images/cases/fake/1/site-7-problem.webp"},
        }
    ]
    with pytest.raises(ValueError, match="bucket"):
        r2_storage.copy_public_object("https://elsewhere.example/site-7-problem.webp", "images/kept.webp")
