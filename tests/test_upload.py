"""The presigned upload sends the headers the service signed into the URL.

The service signs the object's retention tag into the presigned URL and
returns it in ``headers`` (``x-amz-tagging``), so a file that is uploaded and
never processed still expires. Storage refuses the PUT unless it carries those
headers exactly. A service that signs none returns ``headers: {}`` and the
upload must work as before.
"""
from __future__ import annotations

import asyncio
import json

import httpx
import pytest

from clichefactory import _upload

TAG = "retention=api-input"


def _run_upload(presign_headers: dict[str, str] | None) -> list[httpx.Request]:
    """Presign and upload through a fake service; return the requests sent."""
    sent: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        sent.append(request)
        if request.url.path == "/v1/uploads/presign":
            body = {
                "upload_url": "https://storage.example.com/bucket/key/invoice.pdf?X-Amz-Signature=x",
                "file_uri": "s3://bucket/key/invoice.pdf",
                "method": "PUT",
                "expires_in_s": 3600,
                "document_id": "doc_1",
            }
            if presign_headers is not None:
                body["headers"] = presign_headers
            return httpx.Response(200, json=body)
        assert request.method == "PUT"
        return httpx.Response(200)

    transport = httpx.MockTransport(handler)
    real_client = httpx.AsyncClient

    def client_with_transport(*args, **kwargs):
        return real_client(*args, transport=transport, **kwargs)

    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(_upload.httpx, "AsyncClient", client_with_transport)
        result = asyncio.run(
            _upload.presign_and_upload_bytes(
                base_url="https://api.example.com",
                api_key="cliche-test",
                tenant_id="default",
                project_id="default",
                task_id="default",
                upload_kind="document",
                filename="invoice.pdf",
                data=b"%PDF-1.4 bytes",
            )
        )
    assert result.file_uri == "s3://bucket/key/invoice.pdf"
    return sent


def test_put_sends_signed_tagging_header():
    presign, put = _run_upload({"x-amz-tagging": TAG})
    assert json.loads(presign.content)["filename"] == "invoice.pdf"
    assert put.headers["x-amz-tagging"] == TAG
    assert put.headers["content-type"] == "application/pdf"
    assert put.content == b"%PDF-1.4 bytes"
    assert "x-api-key" not in put.headers  # the URL is the credential


@pytest.mark.parametrize("headers", [{}, None], ids=["empty", "absent"])
def test_put_without_signed_headers_still_works(headers):
    """A service that does not tag at upload returns no headers."""
    _, put = _run_upload(headers)
    assert "x-amz-tagging" not in put.headers
    assert put.headers["content-type"] == "application/pdf"
