"""Tests for the optional, non-blocking Jerry (APPROVER) approval workflow."""

from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient

from app.core.access import assert_candidate_access, can_view_salary
from app.core.compat import role_for_frontend
from app.core.database import get_db
from app.core.deps import get_current_active_user
from app.main import app
from app.models.activity_log import ActivityLog
from app.models.candidate import Candidate
from app.models.candidate_profile import CandidateProfile
from app.models.enums import ActivityType, FormStatus, PipelineStage, UserRole
from app.models.user import User
from app.schemas.candidate_query import CandidateListQuery
from app.services.candidate_list_query import build_candidate_list_metadata_query, build_candidate_list_query
from app.services.candidate_service import merge_hr_application_raw_data, to_candidate_out
from app.services.email import EmailSendError
from scripts.seed_users import PASSWORD, SEED_USERS

client = TestClient(app)


def _user(role: UserRole, email: str = "user@nippontoyota.com", full_name: str = "Test User") -> User:
    return User(
        id=uuid4(),
        email=email,
        hashed_password="x",
        full_name=full_name,
        role=role,
        is_active=True,
    )


def _candidate(stage: PipelineStage = PipelineStage.CSS, approver_review: dict | None = None) -> Candidate:
    now = datetime.now(timezone.utc)
    cand_id = uuid4()
    profile = CandidateProfile(
        id=uuid4(),
        candidate_id=cand_id,
        version=1,
        raw_data={"approver_review": approver_review} if approver_review is not None else {},
        created_at=now,
        updated_at=now,
    )
    cand = Candidate(
        id=cand_id,
        candidate_id="NT-2026-99",
        full_name="Aarav Nair",
        phone="9876543210",
        email="aarav@example.com",
        source="WALK_IN",
        position_applied_for="Service Advisor",
        experience="Experienced",
        department="Service",
        branch_location="Cochin",
        current_stage=stage,
        pre_form_status=FormStatus.SUBMITTED,
        is_duplicate_flagged=False,
        salary_data={"Gross Salary": 32000},
        applied_at=now,
        created_at=now,
        updated_at=now,
    )
    cand.profile = profile
    return cand


class _FakeSession:
    def __init__(self, cand: Candidate | None):
        self.cand = cand
        self.added = []
        self.committed = False

    def scalar(self, _stmt):
        text = str(_stmt)
        if "users" in text.lower():
            return None
        return self.cand

    def scalars(self, _stmt):
        class _R:
            def all(self):
                return []
        return _R()

    def add(self, obj):
        self.added.append(obj)

    def commit(self):
        self.committed = True

    def refresh(self, _obj):
        pass


def test_seed_includes_jerry_with_default_password():
    jerry = next((u for u in SEED_USERS if u["email"] == "jerry@nippontoyota.com"), None)
    assert jerry is not None
    assert jerry["role"] == UserRole.APPROVER
    assert PASSWORD == "nippon2026"
    assert role_for_frontend(UserRole.APPROVER) == "APPROVER"


def test_approver_cannot_view_salary_and_sees_only_sent_candidates():
    from fastapi import HTTPException

    jerry = _user(UserRole.APPROVER, "jerry@nippontoyota.com", "Jerry")
    assert can_view_salary(jerry) is False

    not_sent = _candidate(PipelineStage.CSS, approver_review=None)
    try:
        assert_candidate_access(jerry, not_sent)
        raise AssertionError("Expected 403 for unsent candidate")
    except HTTPException as exc:
        assert exc.status_code == 403

    sent = _candidate(PipelineStage.SALARY_DETAILS, approver_review={"status": "PENDING"})
    assert_candidate_access(jerry, sent)

    out = to_candidate_out(sent, has_resume=True, db=None, viewer=jerry)
    assert out.salary_data is None
    assert out.approver_status == "PENDING"


def test_approver_list_query_compiles_with_status_filter():
    jerry = SimpleNamespace(role=UserRole.APPROVER, brand=None, branch_location=None)
    q = CandidateListQuery(approver_status=["PENDING"])
    sql = str(build_candidate_list_metadata_query(build_candidate_list_query(jerry, q)).compile())
    assert "candidate_profiles" in sql
    assert "_approver_status" in sql
    assert "EXISTS" in sql


def test_approver_queue_counts():
    from unittest.mock import Mock
    from app.api.v1.candidates_core import candidate_queue_counts

    mock_db = Mock()
    mock_db.execute.return_value.one.return_value = (12, 7, 5)
    jerry = _user(UserRole.APPROVER, "jerry@nippontoyota.com", "Jerry")
    result = candidate_queue_counts(query=CandidateListQuery(), db=mock_db, user=jerry)
    assert result == {"OVERVIEW": 12, "APPROVAL_PENDING": 7, "APPROVAL_APPROVED": 5}


def test_merge_raw_data_preserves_approver_review():
    existing = {"fullName": "Aarav", "approver_review": {"status": "APPROVED", "interview_notes": "Good"}}
    merged = merge_hr_application_raw_data(existing, {"fullName": "Aarav Nair"})
    assert merged["fullName"] == "Aarav Nair"
    assert merged["approver_review"] == {"status": "APPROVED", "interview_notes": "Good"}


def test_send_for_approval_works_from_any_ho_stage_including_before_css():
    ho_hr = _user(UserRole.HO_HR, "recruitment@nippontoyota.com", "Head Office HR")
    early_ho = _candidate(PipelineStage.SENT_TO_HO)
    early_ho.branch_location = "Kalamassery"
    db = _FakeSession(early_ho)
    app.dependency_overrides[get_current_active_user] = lambda: ho_hr
    app.dependency_overrides[get_db] = lambda: db
    try:
        with patch("app.services.approval_service.send_email") as mock_email:
            res = client.post(f"/api/v1/candidates/{early_ho.id}/send-for-approval")
            assert res.status_code == 200
            data = res.json()
            assert data["approver_status"] == "PENDING"
            assert data["current_stage"] == "SENT_TO_HO"
            mock_email.assert_called_once()
    finally:
        app.dependency_overrides.clear()

    salary_stage_cand = _candidate(PipelineStage.SALARY_DETAILS)
    salary_stage_cand.branch_location = "Kalamassery"
    db2 = _FakeSession(salary_stage_cand)
    app.dependency_overrides[get_current_active_user] = lambda: ho_hr
    app.dependency_overrides[get_db] = lambda: db2
    try:
        with patch("app.services.approval_service.send_email") as mock_email:
            res = client.post(f"/api/v1/candidates/{salary_stage_cand.id}/send-for-approval")
            assert res.status_code == 200
            data = res.json()
            assert data["approver_status"] == "PENDING"
            assert data["current_stage"] == "SALARY_DETAILS"
            assert data["salary_data"] == {"Gross Salary": 32000}
            mock_email.assert_called_once()
            assert mock_email.call_args.kwargs["to_email"] == "jerry@nippontoyota.com"
            assert mock_email.call_args.kwargs["cc_emails"] == [
                "recruitment@nippontoyota.com",
                "hrkly@nippontoyota.com",
            ]
    finally:
        app.dependency_overrides.clear()


def test_approver_approval_sends_to_recruitment_and_ccs_naveen_and_branch():
    jerry = _user(UserRole.APPROVER, "jerry@nippontoyota.com", "Jerry")
    cand = _candidate(
        PipelineStage.CSS,
        approver_review={"status": "PENDING", "sent_at": datetime.now(timezone.utc).isoformat()},
    )
    cand.branch_location = "Kalamassery"
    db = _FakeSession(cand)
    app.dependency_overrides[get_current_active_user] = lambda: jerry
    app.dependency_overrides[get_db] = lambda: db
    try:
        with patch("app.services.approval_service.send_email") as mock_email:
            res = client.post(
                f"/api/v1/candidates/{cand.id}/approver-decision",
                json={"action": "APPROVE", "interview_notes": "Recommended for hiring."},
            )
            assert res.status_code == 200
            mock_email.assert_called_once()
            assert mock_email.call_args.kwargs["to_email"] == "recruitment@nippontoyota.com"
            assert mock_email.call_args.kwargs["cc_emails"] == [
                "naveen@nippontoyota.com",
                "hrkly@nippontoyota.com",
            ]
    finally:
        app.dependency_overrides.clear()


def test_approver_can_save_notes_and_approve_even_if_email_fails():
    jerry = _user(UserRole.APPROVER, "jerry@nippontoyota.com", "Jerry")
    cand = _candidate(
        PipelineStage.CSS,
        approver_review={"status": "PENDING", "sent_at": datetime.now(timezone.utc).isoformat()},
    )
    db = _FakeSession(cand)
    app.dependency_overrides[get_current_active_user] = lambda: jerry
    app.dependency_overrides[get_db] = lambda: db
    try:
        with patch("app.services.approval_service.send_email", side_effect=EmailSendError("SMTP down")):
            res = client.post(
                f"/api/v1/candidates/{cand.id}/approver-decision",
                json={"action": "APPROVE", "interview_notes": "Strong technical knowledge, good fit."},
            )
            assert res.status_code == 200
            data = res.json()
            assert data["approver_status"] == "APPROVED"
            assert data["approver_notes"] == "Strong technical knowledge, good fit."
            assert data["approver_reviewed_by"] == "Jerry"
            assert data["salary_data"] is None
            assert data["current_stage"] == "CSS"
    finally:
        app.dependency_overrides.clear()


def test_local_hr_and_ho_hr_cannot_call_approver_decision():
    ho_hr = _user(UserRole.HO_HR, "recruitment@nippontoyota.com", "Head Office HR")
    cand = _candidate(PipelineStage.CSS, approver_review={"status": "PENDING"})
    db = _FakeSession(cand)
    app.dependency_overrides[get_current_active_user] = lambda: ho_hr
    app.dependency_overrides[get_db] = lambda: db
    try:
        res = client.post(
            f"/api/v1/candidates/{cand.id}/approver-decision",
            json={"action": "APPROVE", "interview_notes": "x"},
        )
        assert res.status_code == 403
    finally:
        app.dependency_overrides.clear()


def test_send_for_approval_via_whatsapp_queues_without_sending_email():
    ho_hr = _user(UserRole.HO_HR, "recruitment@nippontoyota.com", "Head Office HR")
    cand = _candidate(PipelineStage.CSS)
    db = _FakeSession(cand)
    app.dependency_overrides[get_current_active_user] = lambda: ho_hr
    app.dependency_overrides[get_db] = lambda: db
    try:
        with patch("app.services.approval_service.send_email") as mock_email:
            res = client.post(
                f"/api/v1/candidates/{cand.id}/send-for-approval?send_email=false&channel=WHATSAPP"
            )
            assert res.status_code == 200
            data = res.json()
            assert data["approver_status"] == "PENDING"
            assert data["current_stage"] == "CSS"
            mock_email.assert_not_called()
            wa_logs = [
                obj for obj in db.added
                if isinstance(obj, ActivityLog) and obj.activity_type == ActivityType.WHATSAPP
            ]
            assert len(wa_logs) == 1
            assert wa_logs[0].title == "Sent for Jerry's Approval (WhatsApp)"
    finally:
        app.dependency_overrides.clear()
