"""Candidate photo download endpoint tests (no live Supabase required)."""

from types import SimpleNamespace
from unittest.mock import MagicMock, patch
from uuid import uuid4

from fastapi.testclient import TestClient

from app.core.database import get_db
from app.core.deps import get_current_active_user
from app.main import app
from app.models.enums import PipelineStage, UserRole
from app.models.user import User

client = TestClient(app)


def _ho_user() -> User:
    return User(
        id=uuid4(),
        email="ho@nippon.test",
        hashed_password="x",
        full_name="HO HR",
        role=UserRole.HO_HR,
        is_active=True,
    )


def _candidate(candidate_id, user_id, *, full_name: str, cand_code: str, photo_url: str | None):
    return SimpleNamespace(
        id=candidate_id,
        full_name=full_name,
        candidate_id=cand_code,
        assigned_hr_user_id=user_id,
        branch_location=None,
        brand="NIPPON_TOYOTA",
        current_stage=PipelineStage.SENT_TO_HO,
        profile=SimpleNamespace(photo_url=photo_url) if photo_url is not None else None,
    )


def test_get_photo_file_requires_auth():
    response = client.get(f"/api/v1/candidates/{uuid4()}/photo/file")
    assert response.status_code == 401


def test_get_photo_file_returns_404_when_missing():
    user = _ho_user()
    candidate = _candidate(uuid4(), user.id, full_name="Adarsh M", cand_code="NT-287", photo_url=None)
    db = MagicMock()
    db.get.return_value = candidate

    app.dependency_overrides[get_current_active_user] = lambda: user
    app.dependency_overrides[get_db] = lambda: db
    try:
        response = client.get(f"/api/v1/candidates/{candidate.id}/photo/file")
        assert response.status_code == 404
    finally:
        app.dependency_overrides.clear()


def test_get_photo_file_streams_attachment_with_candidate_name():
    user = _ho_user()
    candidate_id = uuid4()
    candidate = _candidate(
        candidate_id,
        user.id,
        full_name="Adarsh M",
        cand_code="NT-287",
        photo_url=f"candidates/{candidate_id}/photo-abc.png",
    )
    db = MagicMock()
    db.get.return_value = candidate

    app.dependency_overrides[get_current_active_user] = lambda: user
    app.dependency_overrides[get_db] = lambda: db
    try:
        with patch(
            "app.api.v1.candidates_actions.storage.download_object",
            return_value=(b"\x89PNG\r\n\x1a\n", "image/png"),
        ) as mock_dl:
            response = client.get(f"/api/v1/candidates/{candidate_id}/photo/file")
            assert response.status_code == 200
            assert response.content == b"\x89PNG\r\n\x1a\n"
            assert response.headers["content-type"] == "image/png"
            assert response.headers["content-disposition"] == 'attachment; filename="Adarsh_M.png"'
            mock_dl.assert_called_once_with(f"candidates/{candidate_id}/photo-abc.png")
    finally:
        app.dependency_overrides.clear()


def test_get_photo_file_handles_data_uri():
    user = _ho_user()
    candidate_id = uuid4()
    candidate = _candidate(
        candidate_id,
        user.id,
        full_name="Riswan A M",
        cand_code="NT-268",
        photo_url="data:image/jpeg;base64,/9j/4AAQ",
    )
    db = MagicMock()
    db.get.return_value = candidate

    app.dependency_overrides[get_current_active_user] = lambda: user
    app.dependency_overrides[get_db] = lambda: db
    try:
        response = client.get(f"/api/v1/candidates/{candidate_id}/photo/file")
        assert response.status_code == 200
        assert response.headers["content-type"] == "image/jpeg"
        assert response.headers["content-disposition"] == 'attachment; filename="Riswan_A_M.jpg"'
    finally:
        app.dependency_overrides.clear()
