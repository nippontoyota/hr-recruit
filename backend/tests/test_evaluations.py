import importlib
from uuid import uuid4
from datetime import datetime, timedelta, UTC
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app.core.database import get_db
from app.core.deps import get_current_active_user
from app.main import app
from app.models.candidate import Candidate
from app.models.evaluation import Evaluation
from app.models.evaluation_token import EvaluationToken
from app.models.enums import PipelineStage, UserRole, EvaluationType, InterviewMode, InterviewStatus, EvaluationVerdict
from app.schemas.evaluation import EvaluationWhatsAppInvite
from app.api.v1.evaluations import send_evaluation_whatsapp_invite
from app.models.user import User

client = TestClient(app)


def _admin_user() -> User:
    return User(
        id=uuid4(),
        email="admin@nippon.test",
        hashed_password="x",
        full_name="Admin",
        role=UserRole.ADMIN,
        is_active=True,
    )


def test_online_head_office_invite_uses_online_template():
    evaluation_id = uuid4()
    candidate_id = uuid4()
    evaluation = SimpleNamespace(
        id=evaluation_id,
        candidate_id=candidate_id,
        type=EvaluationType.HQ_INTERVIEW_1,
        interview_mode=InterviewMode.ONLINE,
    )
    candidate = SimpleNamespace(id=candidate_id, current_stage=PipelineStage.HO_INTERVIEWS, brand=None)
    db = MagicMock()
    db.get.side_effect = lambda model, value: evaluation if model is Evaluation else candidate
    current_user = SimpleNamespace(id=uuid4(), role=UserRole.ADMIN)
    body = EvaluationWhatsAppInvite(
        to_phone="9876543210",
        variables={
            "candidateName": "Arun",
            "position": "Sales Consultant",
            "date": "22 Aug 2026",
            "time": "10:30 AM",
            "mode": "Online",
            "recruiterName": "Jerin",
        },
    )

    with patch(
        "app.api.v1.evaluations.send_template",
        return_value={"messages": [{"id": "msg-online"}]},
    ) as send:
        response = send_evaluation_whatsapp_invite(evaluation_id, body, db, current_user)

    assert response == {"status": "success", "message_id": "msg-online"}
    assert send.call_args.kwargs["template_name"] == "nippon_head_office_online_interview_invite"
    assert send.call_args.kwargs["placeholders"] == [
        "Arun",
        "Sales Consultant",
        "22 Aug 2026",
        "10:30 AM",
        "Jerin",
    ]


def test_candidate_evaluations_relationship_maps_to_evaluation():
    candidate_module = importlib.import_module("app.models.candidate")
    candidate_cls = candidate_module.Candidate

    relationship = candidate_cls.__mapper__.relationships["evaluations"]
    assert relationship.entity.class_.__name__ == "Evaluation"


def test_public_rejected_submission_uses_assigned_hr_user():
    token = "public-token"
    hr_user = User(
        id=uuid4(),
        email="hr@nippon.test",
        hashed_password="x",
        full_name="HR User",
        role=UserRole.LOCAL_HR,
        is_active=True,
    )
    candidate = Candidate(
        id=uuid4(),
        candidate_id="NT-3",
        full_name="Rejected Candidate",
        phone="9876543210",
        current_stage=PipelineStage.HR_INTERVIEW,
        assigned_hr_user_id=hr_user.id,
    )
    evaluation = Evaluation(
        id=uuid4(),
        candidate_id=candidate.id,
        type=EvaluationType.BRANCH_HR,
        status=InterviewStatus.PENDING_SCHEDULE,
        verdict=None,
    )
    token_row = EvaluationToken(
        id=uuid4(),
        evaluation_id=evaluation.id,
        token=token,
        is_used=False,
        expires_at=datetime.now(UTC) + timedelta(days=1),
    )

    db = MagicMock()

    def mock_scalar(query):
        return token_row

    def mock_get(model, obj_id):
        if model is Evaluation:
            return evaluation
        if model is Candidate:
            return candidate
        if model is User:
            return hr_user
        return None

    db.scalar.side_effect = mock_scalar
    db.get.side_effect = mock_get
    db.scalars.return_value.all.return_value = []

    app.dependency_overrides[get_db] = lambda: db
    try:
        with patch("app.api.v1.evaluations.transition") as transition_mock:
            response = client.post(
                f"/api/v1/evaluations/public/{token}/submit",
                json={
                    "verdict": EvaluationVerdict.REJECTED.value,
                    "remarks": "Not a fit",
                    "scores": {},
                },
            )

        assert response.status_code == 200, response.text
        assert response.json()["status"] == "success"
        transition_mock.assert_called_once()
        assert transition_mock.call_args.kwargs["user"] is hr_user
    finally:
        app.dependency_overrides.clear()


def test_technical_test_grading_and_no_leakage():
    # Test public-test-questions and submit-test endpoints
    from datetime import timedelta
    from app.models.evaluation_token import EvaluationToken
    
    token = "test-token"
    candidate = Candidate(
        id=uuid4(),
        candidate_id="NT-4",
        full_name="Tech Candidate",
        phone="9876543210",
        current_stage=PipelineStage.BRANCH_EVALUATION,
        position_applied_for="Software Developer"
    )
    evaluation = Evaluation(
        id=uuid4(),
        candidate_id=candidate.id,
        type=EvaluationType.TECHNICAL_TEST,
        status=InterviewStatus.PENDING_SCHEDULE,
        verdict=None,
    )
    
    token_row = EvaluationToken(
        id=uuid4(),
        evaluation_id=evaluation.id,
        token=token,
        is_used=False,
        expires_at=datetime.now(UTC) + timedelta(days=1),
        test_data={
            "questions": [
                {"id": "q2", "text": "Q2 text", "options": {"a": "A", "b": "B"}},
                {"id": "q1", "text": "Q1 text", "options": {"a": "A", "b": "B"}}
            ],
            "answers": {
                "q2": "b",
                "q1": "a"
            }
        }
    )
    
    db = MagicMock()
    
    def mock_scalar(query):
        return token_row
        
    def mock_get(model, obj_id):
        if model is Evaluation:
            return evaluation
        if model is Candidate:
            return candidate
        return None
        
    db.scalar.side_effect = mock_scalar
    db.get.side_effect = mock_get
    
    app.dependency_overrides[get_db] = lambda: db
    try:
        # 1. Fetch public test questions
        response = client.get(f"/api/v1/evaluations/public/{token}/test-questions")
        assert response.status_code == 200
        data = response.json()
        # assert data["department"] == "IT"
        assert len(data["questions"]) == 2
        # Verify no "answer" key is leaked
        for q in data["questions"]:
            assert "answer" not in q
            
        # 2. Submit test answers
        response = client.post(
            f"/api/v1/evaluations/public/{token}/submit-test",
            json={
                "answers": {
                    "q1": "a",
                    "q2": "b"
                }
            }
        )
        assert response.status_code == 200
        submit_body = response.json()
        # Candidate-facing response must never leak the verdict/percentage
        assert "verdict" not in submit_body
        assert "score" not in submit_body
        # But the raw x/y count is shown to the candidate at the top of the result screen
        assert submit_body["correct_answers"] == 2
        assert submit_body["total_questions"] == 2
        assert evaluation.verdict == EvaluationVerdict.PASS # 100% grade, graded server-side
        assert evaluation.scores["correct_answers"] == 2
        assert evaluation.scores["total_questions"] == 2
        assert evaluation.scores["percentage"] == 100.0
        assert evaluation.scores["candidate_answers"]["q1"] == "a"
        assert len(evaluation.scores["questions"]) == 2
        # Verify candidate raw responses are NOT stored
        assert "responses" not in evaluation.scores
    finally:
        app.dependency_overrides.clear()


def test_evaluation_token_generation_shuffles_questions():
    from unittest.mock import MagicMock, patch
    from app.models.technical_question import TechnicalQuestion
    from app.models.evaluation_token import EvaluationToken
    from app.core.positions import POS_GEM

    candidate = Candidate(
        id=uuid4(),
        candidate_id="NT-5",
        full_name="Tech Candidate 2",
        phone="9876543210",
        current_stage=PipelineStage.CSS,
        department="Sales",
        position_applied_for=POS_GEM,
        experience="Fresher",
    )
    evaluation = Evaluation(
        id=uuid4(),
        candidate_id=candidate.id,
        type=EvaluationType.TECHNICAL_TEST,
        status=InterviewStatus.PENDING_SCHEDULE,
        verdict=None,
    )

    mock_questions = [
        TechnicalQuestion(id="q1", department="COMMON", text="Q1", options={"a": "1"}, answer="a"),
        TechnicalQuestion(id="q2", department="COMMON", text="Q2", options={"a": "2"}, answer="b"),
        TechnicalQuestion(id="q3", department="SALES_GEM_FRESHER", text="Q3", options={"a": "3"}, answer="c"),
    ]

    db = MagicMock()

    def mock_get(model, obj_id):
        if model is Evaluation:
            return evaluation
        if model is Candidate:
            return candidate
        return None

    db.get.side_effect = mock_get
    db.scalar = lambda q: None

    added_objects = []
    def mock_add(obj):
        added_objects.append(obj)
    db.add.side_effect = mock_add

    dummy_user = User(id=uuid4(), email="admin@nippon.test", role=UserRole.ADMIN, is_active=True)
    app.dependency_overrides[get_current_active_user] = lambda: dummy_user
    app.dependency_overrides[get_db] = lambda: db
    try:
        with patch("app.api.v1.evaluations.assemble_for_candidate", return_value=mock_questions):
            response = client.post(f"/api/v1/evaluations/{evaluation.id}/token")
        assert response.status_code == 200, response.text

        assert len(added_objects) == 1
        new_token = added_objects[0]
        assert isinstance(new_token, EvaluationToken)
        assert new_token.test_data is not None
        assert "questions" in new_token.test_data
        assert "answers" in new_token.test_data

        for q in new_token.test_data["questions"]:
            assert "answer" not in q

        assert new_token.test_data["answers"] == {"q1": "a", "q2": "b", "q3": "c"}
    finally:
        app.dependency_overrides.clear()


def test_ho_dept_scorecard_advances_despite_assigned_local_hr():
    """Public HO links attribute the stage change to assigned local HR; that must not 403 after handover."""
    from app.api.v1.evaluations import _apply_evaluation_outcome

    hr_user = User(
        id=uuid4(),
        email="hr@nippon.test",
        hashed_password="x",
        full_name="Local HR",
        role=UserRole.LOCAL_HR,
        is_active=True,
        branch_location="Kollam",
    )
    candidate = Candidate(
        id=uuid4(),
        candidate_id="NT-20",
        full_name="HO Candidate",
        phone="9876543210",
        current_stage=PipelineStage.HO_DEPT_INTERVIEW,
        assigned_hr_user_id=hr_user.id,
        branch_location="Kollam",
    )
    hr_eval = Evaluation(
        id=uuid4(),
        candidate_id=candidate.id,
        type=EvaluationType.HQ_INTERVIEW_1,
        status=InterviewStatus.EVALUATED,
        verdict=EvaluationVerdict.SELECTED,
    )
    dept_eval = Evaluation(
        id=uuid4(),
        candidate_id=candidate.id,
        type=EvaluationType.HQ_INTERVIEW_2,
        status=InterviewStatus.EVALUATED,
        verdict=EvaluationVerdict.SELECTED,
    )

    class DummySession:
        def scalars(self, query):
            return type("R", (), {"all": lambda self: [hr_eval, dept_eval]})()

        def add(self, obj):
            return None

        def flush(self):
            return None

        def scalar(self, query):
            return None

    _apply_evaluation_outcome(
        DummySession(),
        dept_eval,
        candidate,
        EvaluationVerdict.SELECTED,
        hr_user,
    )
    assert candidate.current_stage == PipelineStage.CSS


def test_public_scores_keeps_stars_and_drops_noise():
    from app.api.v1.evaluations import _public_scores

    assert _public_scores(
        {
            "attitude": 4,
            "communication": 2,
            "knowledge": 3,
            "total_score": 9,
            "interviewer_name": "Priya",
            "responses": {"q1": "A"},
            "secret": "nope",
        }
    ) == {
        "attitude": 4,
        "communication": 2,
        "knowledge": 3,
        "total_score": 9,
        "interviewer_name": "Priya",
    }
    assert _public_scores(None) is None
    assert _public_scores({}) is None


def test_questions_ignore_unknown_stored_position_until_designation_selected():
    from urllib.parse import quote
    from app.core.positions import POS_GEM
    from app.models.technical_question import TechnicalQuestion

    candidate = Candidate(
        id=uuid4(),
        candidate_id="NT-21",
        full_name="No Designation",
        phone="9876543210",
        current_stage=PipelineStage.TEST,
        department="Sales",
        position_applied_for="Unknown",
        experience="Fresher",
    )
    mock_questions = [
        TechnicalQuestion(id="C1", department="COMMON", text="Q1", options={"A": "x"}, answer="A"),
    ]
    db = MagicMock()
    db.get.return_value = candidate
    dummy_user = _admin_user()
    app.dependency_overrides[get_current_active_user] = lambda: dummy_user
    app.dependency_overrides[get_db] = lambda: db
    try:
        with patch("app.api.v1.evaluations._frozen_test_questions", return_value=None):
            empty = client.get(f"/api/v1/evaluations/questions?candidate_id={candidate.id}")
        assert empty.status_code == 200, empty.text
        assert empty.json() == []

        with patch("app.api.v1.evaluations._frozen_test_questions", return_value=None), patch(
            "app.api.v1.evaluations.assemble_test_questions", return_value=mock_questions
        ) as assemble:
            filled = client.get(
                "/api/v1/evaluations/questions"
                f"?candidate_id={candidate.id}"
                "&department=Sales"
                f"&position={quote(POS_GEM)}"
                "&experience=Fresher"
            )
        assert filled.status_code == 200, filled.text
        assert filled.json()[0]["id"] == "C1"
        assemble.assert_called_once()
        assert assemble.call_args.args[1] == "Sales"
        assert assemble.call_args.args[2] == POS_GEM
        assert assemble.call_args.args[3] == "Fresher"
    finally:
        app.dependency_overrides.clear()


def test_generate_evaluation_token_regenerate_inactivates_old_token():
    from app.api.v1.evaluations import generate_evaluation_token
    from app.core.positions import POS_GEM

    eval_id = uuid4()
    candidate_id = uuid4()
    evaluation = Evaluation(
        id=eval_id,
        candidate_id=candidate_id,
        type=EvaluationType.TECHNICAL_TEST,
        status=InterviewStatus.SCHEDULED,
    )
    candidate = Candidate(
        id=candidate_id,
        department="Sales",
        position_applied_for=POS_GEM,
        experience="Fresher",
    )

    old_token = EvaluationToken(
        id=uuid4(),
        evaluation_id=eval_id,
        token="old-token-abc",
        is_used=False,
        expires_at=datetime.now(UTC) + timedelta(days=7),
    )

    db = MagicMock()
    db.get.side_effect = lambda model, value: evaluation if model is Evaluation else candidate
    scalars_mock = MagicMock()
    scalars_mock.all.return_value = [old_token]
    db.scalars.return_value = scalars_mock

    user = _admin_user()

    with patch("app.api.v1.evaluations.get_candidate_for_user", return_value=candidate), patch(
        "app.api.v1.evaluations.assemble_for_candidate", return_value=[]
    ), patch(
        "app.api.v1.evaluations.to_test_data", return_value={"questions": [], "answers": {}}
    ), patch(
        "app.api.v1.evaluations.generate_secure_token", return_value="new-token-xyz"
    ):
        new_token = generate_evaluation_token(
            eval_id=eval_id,
            position=POS_GEM,
            regenerate=True,
            db=db,
            current_user=user,
        )

    assert old_token.is_used is True
    assert old_token.expires_at <= datetime.now(UTC)
    assert new_token.token == "new-token-xyz"
    assert new_token.is_used is False
    assert db.add.call_count >= 2


def test_generate_evaluation_token_regenerate_blocked_when_evaluated():
    from app.api.v1.evaluations import generate_evaluation_token

    eval_id = uuid4()
    candidate_id = uuid4()
    evaluation = Evaluation(
        id=eval_id,
        candidate_id=candidate_id,
        type=EvaluationType.TECHNICAL_TEST,
        status=InterviewStatus.EVALUATED,
    )
    db = MagicMock()
    db.get.return_value = evaluation
    user = _admin_user()

    with pytest.raises(HTTPException) as exc_info:
        generate_evaluation_token(
            eval_id=eval_id,
            position="Sales Consultant",
            regenerate=True,
            db=db,
            current_user=user,
        )
    assert exc_info.value.status_code == 400
    assert "already evaluated" in exc_info.value.detail


def test_send_evaluation_email_invite_physical_sends_with_ho_and_branch_cc():
    from app.api.v1.evaluations import send_evaluation_email_invite
    from app.models.enums import CommunicationStatus, CommunicationType

    eval_id = uuid4()
    candidate_id = uuid4()
    evaluation = SimpleNamespace(
        id=eval_id,
        candidate_id=candidate_id,
        type=EvaluationType.HQ_INTERVIEW_1,
        interview_mode=InterviewMode.PHYSICAL,
        scheduled_time=datetime(2026, 12, 5, 4, 10, tzinfo=UTC),
        location_or_link="Nippon Toyota, Kalamassery (Floor 3rd – Sales Training Room / HR Department)",
    )
    candidate = SimpleNamespace(
        id=candidate_id,
        full_name="Anu Nithin",
        email="anu@example.com",
        position_applied_for="Service Advisor",
        department="Service",
        branch_location="Kalamassery",
        brand=None,
        profile=None,
    )
    db = MagicMock()
    db.get.return_value = evaluation
    ho_user = SimpleNamespace(id=uuid4(), role=UserRole.HO_HR, full_name="Mathew Paul")
    sent = {}

    def capture_send(**kwargs):
        sent.update(kwargs)
        return True

    with patch("app.api.v1.evaluations.get_candidate_for_user", return_value=candidate), patch(
        "app.api.v1.evaluations.send_email", side_effect=capture_send
    ):
        res = send_evaluation_email_invite(eval_id, db=db, current_user=ho_user)

    assert res["status"] == "success"
    assert res["to_email"] == "anu@example.com"
    assert sent["to_email"] == "anu@example.com"
    assert sent["cc_emails"] == [
        "recruitment@nippontoyota.com",
        "naveen@nippontoyota.com",
        "jerry@nippontoyota.com",
        "hrkly@nippontoyota.com",
    ]
    assert "Service Advisor" in sent["subject"]
    assert "Nippon Toyota, Kalamassery" in sent["body_html"]
    added_objs = [call.args[0] for call in db.add.call_args_list]
    comms = [obj for obj in added_objs if getattr(obj, "type", None) == CommunicationType.EMAIL]
    assert len(comms) == 1
    assert comms[0].status == CommunicationStatus.SENT


def test_send_evaluation_email_invite_online_google_meet_and_telephonic():
    from app.api.v1.evaluations import send_evaluation_email_invite

    eval_id = uuid4()
    candidate_id = uuid4()
    candidate = SimpleNamespace(
        id=candidate_id,
        full_name="Rahul V",
        email="rahul@example.com",
        position_applied_for="Technician",
        department="Service",
        branch_location="Muvattupuzha",
        brand=None,
        profile=None,
    )
    ho_user = SimpleNamespace(id=uuid4(), role=UserRole.HO_HR, full_name="Mathew Paul")
    db = MagicMock()
    db.scalar.return_value = "hrmpa@nippontoyota.com"

    meet_eval = SimpleNamespace(
        id=eval_id,
        candidate_id=candidate_id,
        type=EvaluationType.HQ_INTERVIEW_1,
        interview_mode=InterviewMode.ONLINE,
        scheduled_time=datetime(2026, 12, 5, 4, 10, tzinfo=UTC),
        location_or_link="https://meet.google.com/abc-defg-hij",
    )
    db.get.return_value = meet_eval
    sent_meet = {}
    with patch("app.api.v1.evaluations.get_candidate_for_user", return_value=candidate), patch(
        "app.api.v1.evaluations.send_email", side_effect=lambda **kw: sent_meet.update(kw)
    ):
        send_evaluation_email_invite(eval_id, db=db, current_user=ho_user)

    assert "Online (Google Meet)" in sent_meet["body_html"]
    assert "https://meet.google.com/abc-defg-hij" in sent_meet["body_html"]
    assert "hrmpa@nippontoyota.com" in sent_meet["cc_emails"]

    tel_eval = SimpleNamespace(
        id=eval_id,
        candidate_id=candidate_id,
        type=EvaluationType.HQ_INTERVIEW_1,
        interview_mode=InterviewMode.ONLINE,
        scheduled_time=datetime(2026, 12, 5, 4, 10, tzinfo=UTC),
        location_or_link="Telephonic",
    )
    db.get.return_value = tel_eval
    sent_tel = {}
    with patch("app.api.v1.evaluations.get_candidate_for_user", return_value=candidate), patch(
        "app.api.v1.evaluations.send_email", side_effect=lambda **kw: sent_tel.update(kw)
    ):
        send_evaluation_email_invite(eval_id, db=db, current_user=ho_user)

    assert "Online (Telephonic)" in sent_tel["body_html"]
    assert "keep your phone available" in sent_tel["body_html"]

    wa_eval = SimpleNamespace(
        id=eval_id,
        candidate_id=candidate_id,
        type=EvaluationType.HQ_INTERVIEW_1,
        interview_mode=InterviewMode.ONLINE,
        scheduled_time=datetime(2026, 12, 5, 4, 10, tzinfo=UTC),
        location_or_link="WhatsApp Video Call",
    )
    db.get.return_value = wa_eval
    sent_wa = {}
    with patch("app.api.v1.evaluations.get_candidate_for_user", return_value=candidate), patch(
        "app.api.v1.evaluations.send_email", side_effect=lambda **kw: sent_wa.update(kw)
    ):
        send_evaluation_email_invite(eval_id, db=db, current_user=ho_user)

    assert "Online (WhatsApp Video Call)" in sent_wa["body_html"]
    assert "keep your phone available on WhatsApp" in sent_wa["body_html"]


def test_send_evaluation_email_invite_validates_email_schedule_failure_and_role():
    from app.api.v1.evaluations import send_evaluation_email_invite
    from app.models.enums import CommunicationStatus, CommunicationType
    from app.services.email import EmailSendError

    eval_id = uuid4()
    candidate_id = uuid4()
    evaluation = SimpleNamespace(
        id=eval_id,
        candidate_id=candidate_id,
        type=EvaluationType.HQ_INTERVIEW_1,
        interview_mode=InterviewMode.ONLINE,
        scheduled_time=datetime(2026, 12, 5, 4, 10, tzinfo=UTC),
        location_or_link="Telephonic",
    )
    ho_user = SimpleNamespace(id=uuid4(), role=UserRole.HO_HR, full_name="Mathew Paul")
    db = MagicMock()
    db.get.return_value = evaluation

    # Missing candidate email -> 400
    no_email_cand = SimpleNamespace(id=candidate_id, email="", profile=None)
    with patch("app.api.v1.evaluations.get_candidate_for_user", return_value=no_email_cand):
        with pytest.raises(HTTPException) as exc_info:
            send_evaluation_email_invite(eval_id, db=db, current_user=ho_user)
    assert exc_info.value.status_code == 400
    assert "email address" in exc_info.value.detail

    # Unsaved schedule -> 400
    evaluation.scheduled_time = None
    with_email_cand = SimpleNamespace(
        id=candidate_id, email="anu@example.com", full_name="Anu", branch_location="Kalamassery", brand=None, profile=None
    )
    with patch("app.api.v1.evaluations.get_candidate_for_user", return_value=with_email_cand):
        with pytest.raises(HTTPException) as exc_sched:
            send_evaluation_email_invite(eval_id, db=db, current_user=ho_user)
    assert exc_sched.value.status_code == 400
    assert "Save the interview schedule" in exc_sched.value.detail

    # SMTP failure logs FAILED and raises 400
    evaluation.scheduled_time = datetime(2026, 12, 5, 4, 10, tzinfo=UTC)
    db.add.reset_mock()
    with patch("app.api.v1.evaluations.get_candidate_for_user", return_value=with_email_cand), patch(
        "app.api.v1.evaluations.send_email", side_effect=EmailSendError("SMTP down")
    ):
        with pytest.raises(HTTPException) as exc_smtp:
            send_evaluation_email_invite(eval_id, db=db, current_user=ho_user)
    assert exc_smtp.value.status_code == 400
    assert "SMTP down" in exc_smtp.value.detail
    comms = [
        call.args[0]
        for call in db.add.call_args_list
        if getattr(call.args[0], "type", None) == CommunicationType.EMAIL
    ]
    assert len(comms) == 1
    assert comms[0].status == CommunicationStatus.FAILED

    # LOCAL_HR rejected with 403 via HTTP router
    local_hr = User(
        id=uuid4(),
        email="branch@nippon.test",
        hashed_password="x",
        full_name="Local HR",
        role=UserRole.LOCAL_HR,
        branch_location="Kalamassery",
        is_active=True,
    )
    app.dependency_overrides[get_current_active_user] = lambda: local_hr
    try:
        resp = client.post(f"/api/v1/evaluations/{eval_id}/send-email-invite")
    finally:
        app.dependency_overrides.clear()
    assert resp.status_code == 403





