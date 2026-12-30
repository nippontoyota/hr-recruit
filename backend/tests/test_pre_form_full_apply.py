"""Regression test: multipart resume/photo uploads on the combined pre-form
submission must actually be detected and saved (not silently dropped).

Starlette's Request.form() returns starlette.datastructures.UploadFile
instances, not fastapi's UploadFile subclass. Checking
`isinstance(value, fastapi.UploadFile)` against those values is always False,
so resume_file/photo_file silently stayed None while the rest of the form
still saved successfully -- data loss with no error surfaced anywhere.
"""

from datetime import UTC, datetime, timedelta
from unittest.mock import MagicMock, patch
from uuid import uuid4

from fastapi.testclient import TestClient

from app.core.database import get_db
from app.core.public_token import PURPOSE_PRE_FORM
from app.main import app
from app.models.candidate import Candidate
from app.models.enums import FormStatus, PipelineStage
from tests.test_validators import _valid_pre_form

client = TestClient(app)


def _candidate(**kwargs) -> Candidate:
    now = datetime.now(UTC)
    row = Candidate(
        id=uuid4(),
        candidate_id="NT-999",
        full_name="Rahul Kumar",
        phone="9876543210",
        source="REFERRAL",
        position_applied_for="Sales",
        current_stage=PipelineStage.CALL_LETTER,
        pre_form_status=FormStatus.SENT,
        pre_form_token="live-token",
        pre_form_token_purpose=PURPOSE_PRE_FORM,
        pre_form_token_revoked=False,
        pre_form_sent_at=now - timedelta(days=1),
        pre_form_expires_at=now + timedelta(days=2),
    )
    for key, value in kwargs.items():
        setattr(row, key, value)
    return row


def test_public_apply_full_saves_resume_and_photo():
    import json

    row = _candidate()
    db = MagicMock()
    calls = {"n": 0}

    def scalar(*_a, **_kw):
        calls["n"] += 1
        return row if calls["n"] == 1 else None

    db.scalar.side_effect = scalar

    def refresh(obj):
        if getattr(obj, "id", None) is None:
            obj.id = uuid4()
        if getattr(obj, "created_at", None) is None:
            obj.created_at = datetime.now(UTC)

    db.refresh.side_effect = refresh
    app.dependency_overrides[get_db] = lambda: db
    try:
        with (
            patch("app.services.storage.upload_object") as upload,
            patch("app.services.storage.create_signed_url", return_value="https://signed.example/x"),
            patch("app.api.v1.candidates_public.get_resume_document", return_value=MagicMock()),
        ):
            payload = _valid_pre_form()
            payload["permDistrict"] = "Ernakulam"
            payload["positionAppliedFor"] = "Sales"
            response = client.post(
                "/api/v1/candidates/public-apply-full/live-token",
                data={"data": json.dumps(payload)},
                files={
                    "resume": ("resume.pdf", b"%PDF-1.4 demo", "application/pdf"),
                    "photo": ("photo.jpg", b"\xff\xd8\xff\xe0fakejpeg", "image/jpeg"),
                },
            )
        assert response.status_code == 200, response.text
        assert upload.call_count == 2, "expected both resume and photo to reach storage.upload_object"
        assert response.json()["has_resume"] is True
    finally:
        app.dependency_overrides.clear()


def test_public_apply_full_updates_name_and_email_to_latest_submission():
    """The pre-form is filled after screening created a bare-bones candidate
    record (e.g. name "Shiva" from a WhatsApp lead). Whatever the candidate
    types into nameAadhaar/email on the form is the newest, most accurate
    value and must overwrite the old one -- not be silently ignored."""
    import json

    from app.models.candidate_profile import CandidateProfile

    row = _candidate(full_name="Shiva", email="old@example.com")
    row.profile = CandidateProfile(candidate_id=row.id, photo_url="candidates/photo.jpg")
    db = MagicMock()
    calls = {"n": 0}

    def scalar(*_a, **_kw):
        calls["n"] += 1
        return row if calls["n"] == 1 else row.profile

    db.scalar.side_effect = scalar
    app.dependency_overrides[get_db] = lambda: db
    try:
        payload = _valid_pre_form()
        payload["nameAadhaar"] = "Shiva Sajay"
        payload["emailId"] = "shiva.sajay@example.com"
        with patch("app.api.v1.candidates_public.get_resume_document", return_value=MagicMock()):
            response = client.post(
                "/api/v1/candidates/public-apply-full/live-token",
                json=payload,
            )
        assert response.status_code == 200, response.text
        assert row.full_name == "Shiva Sajay"
        assert row.email == "shiva.sajay@example.com"
    finally:
        app.dependency_overrides.clear()


def test_public_upload_urls_batches_signed_uploads():
    import json

    row = _candidate()
    db = MagicMock()
    db.scalar.return_value = row
    app.dependency_overrides[get_db] = lambda: db
    try:
        with patch(
            "app.services.storage.create_signed_upload_url",
            side_effect=lambda path: {"signed_url": f"https://signed.example/{path}"},
        ) as sign:
            response = client.post(
                "/api/v1/candidates/public-upload-urls/live-token",
                json={
                    "files": [
                        {
                            "kind": "resume",
                            "file_name": "resume.pdf",
                            "content_type": "application/pdf",
                            "file_size": 100,
                        },
                        {
                            "kind": "photo",
                            "file_name": "photo.jpg",
                            "content_type": "image/jpeg",
                            "file_size": 100,
                        },
                    ]
                },
            )
        assert response.status_code == 200, response.text
        assert {item["kind"] for item in response.json()["files"]} == {"resume", "photo"}
        assert sign.call_count == 2
        db.commit.assert_not_called()
    finally:
        app.dependency_overrides.clear()


def test_public_upload_confirm_batches_storage_checks_and_one_commit():
    row = _candidate()
    db = MagicMock()
    db.scalar.return_value = row
    app.dependency_overrides[get_db] = lambda: db
    try:
        with (
            patch("app.services.storage.object_exists", return_value=True) as exists,
            patch("app.api.v1.candidates_public.get_resume_document", return_value=None),
        ):
            response = client.post(
                "/api/v1/candidates/public-upload-confirms/live-token",
                json={
                    "files": [
                        {
                            "kind": "resume",
                            "path": f"candidates/{row.id}/resume-upload.pdf",
                            "file_name": "resume.pdf",
                            "content_type": "application/pdf",
                            "file_size": 100,
                        },
                        {
                            "kind": "photo",
                            "path": f"candidates/{row.id}/photo-upload.jpg",
                            "file_name": "photo.jpg",
                            "content_type": "image/jpeg",
                            "file_size": 100,
                        },
                    ]
                },
            )
        assert response.status_code == 200, response.text
        assert response.json() == {"status": "ok"}
        assert exists.call_count == 2
        db.commit.assert_called_once()
    finally:
        app.dependency_overrides.clear()


def test_public_upload_confirm_rejects_path_outside_candidate_prefix():
    row = _candidate()
    db = MagicMock()
    db.scalar.return_value = row
    app.dependency_overrides[get_db] = lambda: db
    try:
        with patch("app.services.storage.object_exists") as exists:
            response = client.post(
                "/api/v1/candidates/public-upload-confirms/live-token",
                json={
                    "files": [{
                        "kind": "resume",
                        "path": "candidates/other/resume.pdf",
                        "file_name": "resume.pdf",
                        "content_type": "application/pdf",
                        "file_size": 100,
                    }]
                },
            )
        assert response.status_code == 400
        exists.assert_not_called()
        db.commit.assert_not_called()
        assert row.pre_form_status == FormStatus.SENT
    finally:
        app.dependency_overrides.clear()


def test_public_apply_full_rejects_text_without_both_files():
    row = _candidate()
    db = MagicMock()
    db.scalar.return_value = row
    app.dependency_overrides[get_db] = lambda: db
    try:
        response = client.post(
            "/api/v1/candidates/public-apply-full/live-token",
            json=_valid_pre_form(),
        )
        assert response.status_code == 400
        assert "both" in response.json()["detail"]
        assert row.pre_form_status == FormStatus.SENT
    finally:
        app.dependency_overrides.clear()


def test_unhandled_500_on_public_route_retains_cors_headers():
    db = MagicMock()
    db.scalar.side_effect = RuntimeError("transient db pool drop")
    app.dependency_overrides[get_db] = lambda: db
    safe_client = TestClient(app, raise_server_exceptions=False)
    try:
        response = safe_client.get(
            "/api/v1/candidates/public-full-status/live-token",
            headers={"Origin": "https://hr-recruit-pi.vercel.app"},
        )
        assert response.status_code == 500
        assert response.headers.get("access-control-allow-origin") == "https://hr-recruit-pi.vercel.app"
        assert "temporary server error" in response.json()["detail"].lower()
    finally:
        app.dependency_overrides.clear()


def test_public_apply_full_returns_422_with_cors_on_validation_error():
    payload = _valid_pre_form()
    payload["expectedJoiningDate"] = "2020-01-01"
    response = client.post(
        "/api/v1/candidates/public-apply-full/live-token",
        json=payload,
        headers={"Origin": "https://hr-recruit-pi.vercel.app"},
    )
    assert response.status_code == 422
    assert response.headers.get("access-control-allow-origin") == "https://hr-recruit-pi.vercel.app"


def test_storage_request_retries_once_on_transient_transport_error():
    import httpx
    from app.services import storage

    ok_response = httpx.Response(200, json={"url": "/object/upload/sign/candidate-documents/test?token=abc"})
    with patch.object(storage, "_get_client") as mock_get_client:
        mock_client = MagicMock()
        mock_client.request.side_effect = [
            httpx.ConnectError("transient ssl reset"),
            ok_response,
        ]
        mock_get_client.return_value = mock_client
        res = storage._request_with_retry("POST", "https://example.supabase.co/storage/v1/test")
        assert res.status_code == 200
        assert mock_client.request.call_count == 2
