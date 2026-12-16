from datetime import UTC, datetime, timedelta
from html import escape
from uuid import UUID
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import flag_modified

from app.core.access import get_candidate_for_user
from app.core.branding import brand_is_river, brand_label, brand_setting, normalize_brand
from app.core.ho_pipeline import handed_over_to_ho
from app.core.offer_cc import ho_interview_invite_cc_emails
from app.core.database import get_db
from app.core.deps import require_roles
from app.core.security import generate_secure_token
from app.models.activity_log import ActivityLog
from app.models.candidate import Candidate
from app.models.document import Document
from app.models.enums import (
    ActivityType,
    DocumentType,
    EvaluationType,
    EvaluationVerdict,
    InterviewMode,
    InterviewStatus,
    PipelineStage,
    UserRole,
)
from app.models.evaluation import Evaluation
from app.models.evaluation_token import EvaluationToken
from app.models.user import User
from app.models.communication import Communication
from app.services.stage_emails import send_on_hold_email, send_rejection_email
from app.services.email import EmailSendError, send_email
from app.models.enums import (
    CommunicationStatus,
    CommunicationType,
    CommunicationDirection,
)
from app.schemas.evaluation import (
    EvaluationOut,
    EvaluationSchedule,
    EvaluationSubmitScorecard,
    EvaluationPublicOut,
    EvaluationPublicSubmit,
    PreviousInterviewOut,
    CandidateTestSubmit,
    EvaluationTokenOut,
    EvaluationWhatsAppInvite,
    TechnicalQuestionOut,
    EvaluationCreate,
    EvaluationTitleUpdate,
    EvaluationInterviewerUpdate,
)
from app.core.config import settings
from app.core.interviewer_packet import filter_interviewer_packet
from app.core.positions import canonical_position, department_for_position, paper_key, validate_assignment
from app.core.test_paper import assemble_for_candidate, assemble_test_questions, to_test_data
from app.services.workflow import transition
from app.services import storage
from app.services.document_service import process_photo_url
from app.services.doubletick import (
    send_template,
    DoubleTickError,
    friendly_doubletick_error,
    hr_interview_placeholders,
    online_interview_placeholders,
    interviewer_placeholders,
    technical_test_placeholders,
)


router = APIRouter(prefix="/evaluations", tags=["Evaluations"])

INTERVIEW_LINK_TYPES = frozenset(
    {
        EvaluationType.BRANCH_HR,
        EvaluationType.DEPT_HEAD,
        EvaluationType.GM_LEVEL,
        EvaluationType.HQ_INTERVIEW,
        EvaluationType.HQ_INTERVIEW_1,
        EvaluationType.HQ_INTERVIEW_2,
    }
)
INTERVIEW_TOKEN_TTL = timedelta(days=30)

PUBLIC_SCORE_KEYS = (
    "attitude",
    "communication",
    "knowledge",
    "total_score",
    "interviewer_name",
    "percentage",
    "correct_answers",
    "total_questions",
    "custom_title",
)


def _public_scores(scores: dict | None) -> dict | None:
    if not scores:
        return None
    out = {key: scores[key] for key in PUBLIC_SCORE_KEYS if key in scores and scores[key] is not None}
    return out or None


def _eval_for_write(db: Session, eval_id: UUID, user: User) -> tuple[Evaluation, Candidate]:
    evaluation = db.get(Evaluation, eval_id)
    if not evaluation:
        raise HTTPException(status_code=404, detail="Evaluation not found")
    candidate = get_candidate_for_user(db, evaluation.candidate_id, user, write=True)
    return evaluation, candidate


def _mark_eval_tokens_used(db: Session, eval_id: UUID) -> None:
    rows = db.scalars(
        select(EvaluationToken).where(
            EvaluationToken.evaluation_id == eval_id,
            EvaluationToken.is_used.is_(False),
        )
    ).all()
    for row in rows:
        row.is_used = True


def _set_score_value(evaluation: Evaluation, key: str, value: str) -> None:
    scores = dict(evaluation.scores or {})
    if value:
        scores[key] = value
    else:
        scores.pop(key, None)
    evaluation.scores = scores
    flag_modified(evaluation, "scores")


def _apply_evaluation_outcome(
    db: Session,
    evaluation: Evaluation,
    candidate: Candidate,
    verdict: EvaluationVerdict | None,
    user: User | None,
) -> None:
    if not verdict or not user:
        return

    if verdict == EvaluationVerdict.REJECTED:
        transition(
            db=db,
            candidate=candidate,
            target_stage=PipelineStage.REJECTED,
            user=user,
            remarks=f"Rejected during {evaluation.type.value.replace('_', ' ').title()} evaluation.",
            skip_handover_lock=True,
        )
        # Rejection emails are exclusively dispatched when confirmed by HO from the rejection popup
        return
    if verdict == EvaluationVerdict.ON_HOLD:
        previous_stage = candidate.current_stage
        transition(
            db=db,
            candidate=candidate,
            target_stage=PipelineStage.ON_HOLD,
            user=user,
            remarks=f"Placed on hold during {evaluation.type.value.replace('_', ' ').title()} evaluation.",
            skip_handover_lock=True,
        )
        if previous_stage != PipelineStage.ON_HOLD:
            send_on_hold_email(db, candidate, user)
        return
    if verdict != EvaluationVerdict.SELECTED:
        return

    if candidate.current_stage == PipelineStage.BRANCH_INTERVIEW:
        evals = db.scalars(
            select(Evaluation).where(
                Evaluation.candidate_id == candidate.id,
                Evaluation.type.in_([EvaluationType.BRANCH_HR, EvaluationType.DEPT_HEAD]),
            )
        ).all()
        hr_eval = next((e for e in evals if e.type == EvaluationType.BRANCH_HR), None)
        dept_eval = next((e for e in evals if e.type == EvaluationType.DEPT_HEAD), None)
        if (
            hr_eval
            and dept_eval
            and hr_eval.status == InterviewStatus.EVALUATED
            and dept_eval.status == InterviewStatus.EVALUATED
            and hr_eval.verdict == EvaluationVerdict.SELECTED
            and dept_eval.verdict == EvaluationVerdict.SELECTED
        ):
            transition(
                db=db,
                candidate=candidate,
                target_stage=PipelineStage.TEST,
                user=user,
                remarks="Branch Interview completed by both HR and Department.",
                skip_handover_lock=True,
            )

    ho_interview_stages = (
        PipelineStage.SENT_TO_HO,
        PipelineStage.HO_INTERVIEWS,
        PipelineStage.HO_HR_INTERVIEW,
        PipelineStage.HO_DEPT_INTERVIEW,
    )
    if evaluation.type == EvaluationType.HQ_INTERVIEW_1 and candidate.current_stage in ho_interview_stages:
        transition(
            db=db,
            candidate=candidate,
            target_stage=PipelineStage.CSS,
            user=user,
            remarks="HO HR interview completed. Department interview is optional. CSS ready.",
            skip_handover_lock=True,
        )
    elif evaluation.type == EvaluationType.HQ_INTERVIEW_2:
        ho_evals = db.scalars(
            select(Evaluation).where(
                Evaluation.candidate_id == candidate.id,
                Evaluation.type.in_([EvaluationType.HQ_INTERVIEW_1, EvaluationType.HQ_INTERVIEW_2]),
            )
        ).all()
        hr_eval = next((e for e in ho_evals if e.type == EvaluationType.HQ_INTERVIEW_1), None)
        dept_eval = next((e for e in ho_evals if e.type == EvaluationType.HQ_INTERVIEW_2), None)
        if (
            hr_eval
            and dept_eval
            and hr_eval.status == InterviewStatus.EVALUATED
            and dept_eval.status == InterviewStatus.EVALUATED
            and hr_eval.verdict == EvaluationVerdict.SELECTED
            and dept_eval.verdict == EvaluationVerdict.SELECTED
            and candidate.current_stage in (*ho_interview_stages, PipelineStage.HO_DEPT_INTERVIEW)
        ):
            transition(
                db=db,
                candidate=candidate,
                target_stage=PipelineStage.CSS,
                user=user,
                remarks="HO HR and department interviews completed. CSS ready.",
                skip_handover_lock=True,
            )




def _candidate_dept_key(candidate: Candidate) -> str:
    return candidate.department or candidate.position_applied_for or ""


def _frozen_test_questions(db: Session, candidate_id: UUID) -> list[dict] | None:
    evaluation = db.scalar(
        select(Evaluation)
        .where(
            Evaluation.candidate_id == candidate_id,
            Evaluation.type == EvaluationType.TECHNICAL_TEST,
        )
        .order_by(Evaluation.created_at.desc())
    )
    if not evaluation:
        return None

    scores = evaluation.scores or {}
    snapshot = scores.get("questions") or []
    answers_key = scores.get("answer_key") or {}
    token_row = db.scalar(
        select(EvaluationToken)
        .where(EvaluationToken.evaluation_id == evaluation.id)
        .order_by(EvaluationToken.created_at.desc())
    )
    if not snapshot and token_row and token_row.test_data:
        snapshot = token_row.test_data.get("questions") or []
        answers_key = token_row.test_data.get("answers") or {}
    if not snapshot:
        return None

    candidate = db.get(Candidate, candidate_id)
    dept = _candidate_dept_key(candidate) if candidate else ""
    return [
        {
            "id": q["id"],
            "department": dept or "",
            "text": q["text"],
            "options": q.get("options") or {},
            "answer": answers_key.get(q["id"], answers_key.get(str(q["id"]), "")),
        }
        for q in snapshot
    ]


def _parse_utc_datetime(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def _ensure_test_deadline(token_row: EvaluationToken, db: Session) -> datetime:
    """Start the 8-minute test window on first open; return the submission deadline."""
    now = datetime.now(UTC)
    test_data = dict(token_row.test_data or {})
    deadline_str = test_data.get("deadline_at")
    if deadline_str:
        deadline = _parse_utc_datetime(deadline_str)
        if deadline <= now:
            raise HTTPException(status_code=400, detail="Test time has expired")
        return deadline

    started_at = now
    deadline = started_at + timedelta(minutes=settings.technical_test_duration_minutes)
    test_data["started_at"] = started_at.isoformat()
    test_data["deadline_at"] = deadline.isoformat()
    token_row.test_data = test_data
    db.add(token_row)
    db.commit()
    db.refresh(token_row)
    return deadline


def _assert_test_not_expired(token_row: EvaluationToken) -> None:
    test_data = token_row.test_data or {}
    deadline_str = test_data.get("deadline_at")
    if not deadline_str:
        return
    if _parse_utc_datetime(deadline_str) <= datetime.now(UTC):
        raise HTTPException(status_code=400, detail="Test time has expired")


@router.get("/questions", response_model=list[TechnicalQuestionOut])
def get_department_questions(
    department: str | None = None,
    position: str | None = None,
    experience: str | None = None,
    candidate_id: UUID | None = None,
    db: Session = Depends(get_db),
    current_user=Depends(require_roles(UserRole.ADMIN, UserRole.HO_HR, UserRole.LOCAL_HR, UserRole.APPROVER)),
):
    if candidate_id:
        candidate = get_candidate_for_user(db, candidate_id, current_user)
        frozen = _frozen_test_questions(db, candidate_id)
        if frozen:
            return frozen
        department = department or candidate.department
        position = position or candidate.position_applied_for
        if experience is None:
            experience = candidate.experience
    if not department or not position:
        raise HTTPException(
            status_code=400,
            detail="Provide candidate_id, or department and position.",
        )
    position = canonical_position(department, position) or position
    dept = department_for_position(position) or department
    if not paper_key(dept, position, experience):
        return []
    return assemble_test_questions(
        db,
        dept,
        position,
        experience,
        brand=normalize_brand(candidate.brand) if candidate_id else None,
    )




@router.get("/candidate/{candidate_id}", response_model=list[EvaluationOut])
def get_candidate_evaluations(
    candidate_id: UUID,
    db: Session = Depends(get_db),
    current_user=Depends(require_roles(UserRole.ADMIN, UserRole.HO_HR, UserRole.LOCAL_HR, UserRole.APPROVER)),
):
    candidate = get_candidate_for_user(db, candidate_id, current_user)

    # Auto-initialize evaluations based on current stage for backward compatibility
    stage_to_types = {
        PipelineStage.BRANCH_INTERVIEW: [EvaluationType.BRANCH_HR, EvaluationType.DEPT_HEAD],
        PipelineStage.TEST: [EvaluationType.TECHNICAL_TEST],
        PipelineStage.SENT_TO_HO: [EvaluationType.HQ_INTERVIEW_1, EvaluationType.HQ_INTERVIEW_2],
        PipelineStage.HO_INTERVIEW_INTIMATION: [EvaluationType.HQ_INTERVIEW_1, EvaluationType.HQ_INTERVIEW_2],
        PipelineStage.HO_INTERVIEWS: [EvaluationType.HQ_INTERVIEW_1, EvaluationType.HQ_INTERVIEW_2],
        PipelineStage.HO_HR_INTERVIEW: [EvaluationType.HQ_INTERVIEW_1, EvaluationType.HQ_INTERVIEW_2],
        PipelineStage.HO_DEPT_INTERVIEW: [EvaluationType.HQ_INTERVIEW_1, EvaluationType.HQ_INTERVIEW_2],
        PipelineStage.CSS: [EvaluationType.HQ_INTERVIEW_1, EvaluationType.HQ_INTERVIEW_2],
        PipelineStage.SALARY_DETAILS: [EvaluationType.HQ_INTERVIEW_1, EvaluationType.HQ_INTERVIEW_2],
        PipelineStage.FINAL_APPROVAL: [EvaluationType.HQ_INTERVIEW_1, EvaluationType.HQ_INTERVIEW_2],
    }
    
    req_types = stage_to_types.get(candidate.current_stage, [])
    skip_auto = (
        current_user.role == UserRole.APPROVER
        or (current_user.role == UserRole.LOCAL_HR and handed_over_to_ho(candidate, db))
    )
    if req_types and not skip_auto:
        existing_types = {e.type for e in db.scalars(
            select(Evaluation).where(Evaluation.candidate_id == candidate_id)
        ).all()}
        for t in req_types:
            if t not in existing_types:
                db.add(Evaluation(
                    candidate_id=candidate_id,
                    type=t,
                    status=InterviewStatus.PENDING_SCHEDULE
                ))
        db.commit()

    evals = db.scalars(
        select(Evaluation)
        .where(Evaluation.candidate_id == candidate_id)
        .order_by(Evaluation.created_at.asc(), Evaluation.type.asc())
    ).all()
    return evals

@router.post("/candidate/{candidate_id}", response_model=EvaluationOut)
def create_evaluation(
    candidate_id: UUID,
    body: EvaluationCreate,
    db: Session = Depends(get_db),
    current_user=Depends(require_roles(UserRole.ADMIN, UserRole.HO_HR, UserRole.LOCAL_HR)),
):
    candidate = get_candidate_for_user(db, candidate_id, current_user, write=True)

    # Prevent duplicate TECHNICAL_TEST evaluations per candidate
    if body.type == EvaluationType.TECHNICAL_TEST:
        existing = db.scalar(
            select(Evaluation).where(
                Evaluation.candidate_id == candidate_id,
                Evaluation.type == EvaluationType.TECHNICAL_TEST,
            )
        )
        if existing:
            return existing
        
    scores = {}
    if body.interviewer_name:
        scores["interviewer_name"] = body.interviewer_name
    if body.interviewer_designation:
        scores["interviewer_designation"] = body.interviewer_designation
        
    evaluation = Evaluation(
        candidate_id=candidate_id,
        type=body.type,
        status=InterviewStatus.PENDING_SCHEDULE,
        scores=scores if scores else None
    )
    db.add(evaluation)
    db.commit()
    db.refresh(evaluation)
    return evaluation


@router.patch("/{eval_id}/title", response_model=EvaluationOut)
def update_evaluation_title(
    eval_id: UUID,
    body: EvaluationTitleUpdate,
    db: Session = Depends(get_db),
    current_user=Depends(require_roles(UserRole.ADMIN, UserRole.HO_HR, UserRole.LOCAL_HR)),
):
    evaluation, _candidate = _eval_for_write(db, eval_id, current_user)
    if evaluation.type not in (EvaluationType.DEPT_HEAD, EvaluationType.HQ_INTERVIEW_2):
        raise HTTPException(status_code=400, detail="Only department interviews can be renamed.")

    title = (body.title or "").strip()
    if len(title) > 80:
        raise HTTPException(status_code=400, detail="Title must be 80 characters or fewer.")

    scores = dict(evaluation.scores or {})
    if title:
        scores["custom_title"] = title
    else:
        scores.pop("custom_title", None)
    evaluation.scores = scores
    flag_modified(evaluation, "scores")
    db.commit()
    db.refresh(evaluation)
    return evaluation


@router.patch("/{eval_id}/interviewer", response_model=EvaluationOut)
def update_evaluation_interviewer(
    eval_id: UUID,
    body: EvaluationInterviewerUpdate,
    db: Session = Depends(get_db),
    current_user=Depends(require_roles(UserRole.ADMIN, UserRole.HO_HR, UserRole.LOCAL_HR)),
):
    evaluation, _candidate = _eval_for_write(db, eval_id, current_user)
    name = (body.interviewer_name or "").strip()
    _set_score_value(evaluation, "interviewer_name", name)
    db.commit()
    db.refresh(evaluation)
    return evaluation


@router.delete("/{eval_id}")
def delete_evaluation(
    eval_id: UUID,
    db: Session = Depends(get_db),
    current_user=Depends(require_roles(UserRole.ADMIN, UserRole.HO_HR, UserRole.LOCAL_HR)),
):
    evaluation, _candidate = _eval_for_write(db, eval_id, current_user)
        
    if evaluation.type in (EvaluationType.BRANCH_HR, EvaluationType.HQ_INTERVIEW_1):
        raise HTTPException(status_code=400, detail="Cannot delete HR interview")

    if evaluation.type in (EvaluationType.DEPT_HEAD, EvaluationType.HQ_INTERVIEW_2):
        count = db.query(Evaluation).filter(
            Evaluation.candidate_id == evaluation.candidate_id,
            Evaluation.type == evaluation.type,
        ).count()
        if count <= 1:
            raise HTTPException(status_code=400, detail="Cannot delete the mandatory department interview")
        
    db.delete(evaluation)
    db.commit()
    return {"status": "success"}


@router.post("/{eval_id}/schedule", response_model=EvaluationOut)
def schedule_evaluation(
    eval_id: UUID,
    body: EvaluationSchedule,
    db: Session = Depends(get_db),
    current_user=Depends(require_roles(UserRole.ADMIN, UserRole.HO_HR, UserRole.LOCAL_HR)),
):
    evaluation, _candidate = _eval_for_write(db, eval_id, current_user)
        
    evaluation.interview_mode = body.interview_mode
    evaluation.scheduled_time = body.scheduled_time
    evaluation.location_or_link = body.location_or_link
    
    if body.interviewer_id:
        from sqlalchemy.orm.attributes import flag_modified
        candidate = db.get(Candidate, evaluation.candidate_id)
        if not candidate:
            raise HTTPException(status_code=404, detail="Candidate not found")
        assignments = candidate.interviewer_assignments or {}
        assignments[evaluation.type.value] = str(body.interviewer_id)
        candidate.interviewer_assignments = assignments
        flag_modified(candidate, "interviewer_assignments")
    
    if body.interview_mode or body.scheduled_time or body.location_or_link:
        evaluation.status = InterviewStatus.SCHEDULED
    elif evaluation.status == InterviewStatus.SCHEDULED:
        evaluation.status = InterviewStatus.PENDING_SCHEDULE
        
    db.commit()
    db.refresh(evaluation)
    return evaluation


def _assign_test_position(candidate: Candidate, position: str | None) -> None:
    if position:
        dept = department_for_position(position) or candidate.department
        if not dept:
            raise HTTPException(status_code=400, detail="Set a department on the candidate first.")
        try:
            validate_assignment(dept, position, candidate.experience)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        candidate.department = dept
        candidate.position_applied_for = canonical_position(dept, position) or position
    if not paper_key(candidate.department, candidate.position_applied_for, candidate.experience):
        raise HTTPException(
            status_code=400,
            detail="Select a designation before generating the technical test.",
        )


@router.post("/{eval_id}/token", response_model=EvaluationTokenOut)
def generate_evaluation_token(
    eval_id: UUID,
    position: str | None = None,
    regenerate: bool = Query(False),
    db: Session = Depends(get_db),
    current_user=Depends(require_roles(UserRole.ADMIN, UserRole.HO_HR, UserRole.LOCAL_HR)),
):
    evaluation = db.get(Evaluation, eval_id)
    if not evaluation:
        raise HTTPException(status_code=404, detail="Evaluation not found")

    if regenerate and evaluation.status == InterviewStatus.EVALUATED:
        raise HTTPException(status_code=400, detail="Cannot regenerate link for an already evaluated test")

    candidate = None
    candidate = get_candidate_for_user(db, evaluation.candidate_id, current_user, write=True)
    if evaluation.type == EvaluationType.TECHNICAL_TEST:
        _assign_test_position(candidate, position)

    if not regenerate:
        unused = select(EvaluationToken).where(
            EvaluationToken.evaluation_id == eval_id,
            EvaluationToken.is_used.is_(False),
        )
        if evaluation.type == EvaluationType.TECHNICAL_TEST:
            unused = unused.where(EvaluationToken.expires_at > datetime.now(UTC))
        existing_token = db.scalar(unused)
        if existing_token:
            if evaluation.type in INTERVIEW_LINK_TYPES:
                existing_token.expires_at = datetime.now(UTC) + INTERVIEW_TOKEN_TTL
            elif evaluation.type == EvaluationType.TECHNICAL_TEST and candidate:
                test_data = dict(existing_token.test_data or {})
                if not test_data.get("deadline_at"):
                    fresh = to_test_data(assemble_for_candidate(db, candidate))
                    test_data["questions"] = fresh["questions"]
                    test_data["answers"] = fresh["answers"]
                    existing_token.test_data = test_data
                    flag_modified(existing_token, "test_data")
            db.commit()
            db.refresh(existing_token)
            return existing_token
    else:
        active_tokens = db.scalars(
            select(EvaluationToken).where(
                EvaluationToken.evaluation_id == eval_id,
                EvaluationToken.is_used.is_(False),
            )
        ).all()
        for tok in active_tokens:
            tok.is_used = True
            tok.expires_at = datetime.now(UTC)

    token_str = generate_secure_token()
    
    test_data = None
    if evaluation.type == EvaluationType.TECHNICAL_TEST:
        test_data = to_test_data(assemble_for_candidate(db, candidate))

    new_token = EvaluationToken(
        evaluation_id=eval_id,
        token=token_str,
        is_used=False,
        expires_at=(
            datetime.now(UTC) + timedelta(days=settings.technical_test_link_expire_days)
            if evaluation.type == EvaluationType.TECHNICAL_TEST
            else datetime.now(UTC) + INTERVIEW_TOKEN_TTL
        ),
        test_data=test_data
    )
    db.add(new_token)
    if regenerate and candidate:
        user_name = getattr(current_user, "full_name", None) or "HR"
        db.add(
            ActivityLog(
                candidate_id=candidate.id,
                activity_type=ActivityType.SYSTEM,
                title="Technical Test Link Regenerated",
                description=f"Technical test link regenerated by {user_name}.",
                created_by_user_id=getattr(current_user, "id", None),
            )
        )
    db.commit()
    db.refresh(new_token)
    return new_token


@router.post("/{eval_id}/submit-scorecard", response_model=EvaluationOut)
def submit_scorecard(
    eval_id: UUID,
    body: EvaluationSubmitScorecard,
    db: Session = Depends(get_db),
    current_user=Depends(require_roles(UserRole.ADMIN, UserRole.HO_HR, UserRole.LOCAL_HR)),
):
    evaluation, _candidate = _eval_for_write(db, eval_id, current_user)
        
    if body.verdict:
        evaluation.verdict = body.verdict
    if body.remarks:
        evaluation.remarks = body.remarks
    if body.scores:
        if evaluation.type in (
            EvaluationType.BRANCH_HR,
            EvaluationType.DEPT_HEAD,
            EvaluationType.HQ_INTERVIEW,
            EvaluationType.HQ_INTERVIEW_1,
            EvaluationType.HQ_INTERVIEW_2,
        ):
            name = str(body.scores.get("interviewer_name") or "").strip()
            if not name:
                raise HTTPException(
                    status_code=400,
                    detail="Interviewer name is required for this interview.",
                )
        evaluation.scores = body.scores
        
    evaluation.status = InterviewStatus.EVALUATED
    _mark_eval_tokens_used(db, evaluation.id)

    candidate = db.get(Candidate, evaluation.candidate_id)

    db.add(ActivityLog(
        candidate_id=candidate.id,
        activity_type=ActivityType.CALL,
        title=f"{evaluation.type.value.replace('_', ' ').title()} Scorecard Submitted",
        description=f"Verdict: {body.verdict.value if body.verdict else 'None'}. Remarks: {body.remarks or 'None'}",
        created_by_user_id=current_user.id
    ))
    _apply_evaluation_outcome(db, evaluation, candidate, body.verdict, current_user)
    db.commit()
    db.refresh(evaluation)
    return evaluation


@router.get("/public/{token}", response_model=EvaluationPublicOut)
def get_public_evaluation_details(
    token: str,
    db: Session = Depends(get_db),
):
    token_row = db.scalar(select(EvaluationToken).where(EvaluationToken.token == token))
    if not token_row:
        raise HTTPException(status_code=404, detail="Token not found, expired, or already used")

    evaluation = db.get(Evaluation, token_row.evaluation_id)
    if not evaluation:
        raise HTTPException(status_code=404, detail="Evaluation scorecard not found")

    expires = token_row.expires_at
    if expires.tzinfo is None:
        expires = expires.replace(tzinfo=UTC)
    if expires <= datetime.now(UTC) and not token_row.is_used:
        raise HTTPException(status_code=404, detail="Token not found, expired, or already used")

    candidate = db.get(Candidate, evaluation.candidate_id)
    if not candidate:
        raise HTTPException(status_code=404, detail="Candidate not found")
    
    # Get resume signed URL safely
    resume_url = None
    try:
        resume_doc = db.scalar(
            select(Document).where(
                Document.candidate_id == candidate.id,
                Document.doc_type == DocumentType.RESUME
            )
        )
        if resume_doc:
            resume_url = storage.create_signed_url(resume_doc.storage_path)
    except Exception:
        pass
    
    # Retrieve previous remarks safely
    prior_evals = db.scalars(
        select(Evaluation)
        .where(
            Evaluation.candidate_id == candidate.id,
            Evaluation.status == InterviewStatus.EVALUATED,
            Evaluation.id != evaluation.id,
        )
        .order_by(Evaluation.created_at.asc())
    ).all()

    previous_remarks: list[PreviousInterviewOut] = []

    from app.models.candidate_screening import CandidateScreening
    screening = db.scalar(
        select(CandidateScreening).where(CandidateScreening.candidate_id == candidate.id)
    )
    if screening and screening.remarks:
        previous_remarks.append(
            PreviousInterviewOut(
                type="HR_SCREENING",
                verdict=screening.status.value if hasattr(screening.status, "value") else screening.status,
                remarks=screening.remarks,
            )
        )

    for pe in prior_evals:
        scores = _public_scores(pe.scores)
        previous_remarks.append(
            PreviousInterviewOut(
                type=pe.type.value if hasattr(pe.type, "value") else (pe.type or "EVALUATION"),
                verdict=pe.verdict.value if hasattr(pe.verdict, "value") else pe.verdict,
                remarks=pe.remarks or "",
                interviewer_name=str((scores or {}).get("interviewer_name") or "").strip() or None,
                scores=scores,
            )
        )
        
    is_already_submitted = token_row.is_used or evaluation.status == InterviewStatus.EVALUATED
    raw = candidate.profile.raw_data if candidate.profile else None
    photo_url = None
    if candidate.profile and candidate.profile.photo_url:
        try:
            photo_url = process_photo_url(candidate.profile.photo_url)
        except Exception:
            photo_url = None

    return EvaluationPublicOut(
        id=evaluation.id,
        type=evaluation.type,
        candidate_name=candidate.full_name,
        candidate_position=candidate.position_applied_for or candidate.department or "Unknown",
        brand=normalize_brand(candidate.brand),
        candidate_resume_url=resume_url,
        candidate_photo_url=photo_url,
        candidate_experience=candidate.profile.total_experience if candidate.profile else None,
        candidate_education=(raw or {}).get("highestQual", "") if raw else "",
        candidate_location=candidate.branch_location,
        candidate_skills=(raw or {}).get("skills", "") if raw else "",
        # Compensation and notice-period data are intentionally withheld from public links.
        candidate_current_salary=None,
        candidate_expected_salary=None,
        candidate_notice_period=None,
        interviewer_name=str((evaluation.scores or {}).get("interviewer_name") or "").strip() or None,
        candidate_raw_data=filter_interviewer_packet(raw),
        previous_remarks=previous_remarks,
        is_already_submitted=is_already_submitted
    )


@router.post("/public/{token}/submit")
def submit_public_evaluation(
    token: str,
    body: EvaluationPublicSubmit,
    db: Session = Depends(get_db),
):
    token_row = db.scalar(
        select(EvaluationToken).where(
            EvaluationToken.token == token,
            EvaluationToken.is_used.is_(False),
        ).with_for_update()
    )
    if not token_row:
        raise HTTPException(status_code=404, detail="Token not found, expired, or already used")

    evaluation = db.get(Evaluation, token_row.evaluation_id)
    if not evaluation:
        raise HTTPException(status_code=404, detail="Evaluation scorecard not found")
    if evaluation.status == InterviewStatus.EVALUATED:
        raise HTTPException(status_code=404, detail="Token not found, expired, or already used")

    expires = token_row.expires_at
    if expires.tzinfo is None:
        expires = expires.replace(tzinfo=UTC)
    if expires <= datetime.now(UTC):
        raise HTTPException(status_code=404, detail="Token not found, expired, or already used")

    candidate = db.get(Candidate, evaluation.candidate_id)

    evaluation.verdict = body.verdict
    evaluation.remarks = body.remarks
    scores = dict(evaluation.scores or {})
    if body.scores:
        scores.update(body.scores)
    evaluation.scores = scores
    flag_modified(evaluation, "scores")
    evaluation.status = InterviewStatus.EVALUATED
    token_row.is_used = True
    _mark_eval_tokens_used(db, evaluation.id)

    db.add(ActivityLog(
        candidate_id=candidate.id,
        activity_type=ActivityType.CALL,
        title=f"{evaluation.type.value.replace('_', ' ').title()} Scorecard Submitted (via Link)",
        description=f"Verdict: {body.verdict.value}. Remarks: {body.remarks or 'None'}",
        created_by_user_id=None
    ))
    actor = db.get(User, candidate.assigned_hr_user_id) if candidate.assigned_hr_user_id else None
    _apply_evaluation_outcome(db, evaluation, candidate, body.verdict, actor)
    db.commit()
    return {"status": "success", "message": "Evaluation scorecard submitted"}


@router.get("/public/{token}/test-preview")
def get_public_test_preview(
    token: str,
    db: Session = Depends(get_db),
):
    """Read-only lookup for the pre-test start screen. Never starts the timer."""
    token_row = db.scalar(
        select(EvaluationToken).where(
            EvaluationToken.token == token,
            EvaluationToken.is_used.is_(False),
            EvaluationToken.expires_at > datetime.now(UTC)
        )
    )
    if not token_row:
        raise HTTPException(status_code=404, detail="Token not found, expired, or already used")

    evaluation = db.get(Evaluation, token_row.evaluation_id)
    if evaluation.type != EvaluationType.TECHNICAL_TEST:
        raise HTTPException(status_code=400, detail="This evaluation is not a technical test")

    candidate = db.get(Candidate, evaluation.candidate_id)
    dept = _candidate_dept_key(candidate)

    if token_row.test_data and "questions" in token_row.test_data:
        question_count = len(token_row.test_data["questions"])
    else:
        question_count = len(assemble_for_candidate(db, candidate))

    already_started = bool(token_row.test_data and token_row.test_data.get("deadline_at"))

    return {
        "department": dept,
        "question_count": question_count,
        "duration_seconds": settings.technical_test_duration_minutes * 60,
        "already_started": already_started,
        "brand": normalize_brand(candidate.brand),
    }


@router.get("/public/{token}/test-questions")
def get_public_test_questions(
    token: str,
    db: Session = Depends(get_db),
):
    token_row = db.scalar(
        select(EvaluationToken).where(
            EvaluationToken.token == token,
            EvaluationToken.is_used.is_(False),
            EvaluationToken.expires_at > datetime.now(UTC)
        )
    )
    if not token_row:
        raise HTTPException(status_code=404, detail="Token not found, expired, or already used")

    evaluation = db.get(Evaluation, token_row.evaluation_id)
    if evaluation.type != EvaluationType.TECHNICAL_TEST:
         raise HTTPException(status_code=400, detail="This evaluation is not a technical test")

    candidate = db.get(Candidate, evaluation.candidate_id)
    dept = _candidate_dept_key(candidate)

    deadline = _ensure_test_deadline(token_row, db)
    
    if token_row.test_data and "questions" in token_row.test_data:
        public_questions = token_row.test_data["questions"]
    else:
        q_rows = assemble_for_candidate(db, candidate)
        public_questions = [
            {"id": q.id, "text": q.text, "options": q.options}
            for q in q_rows
        ]
        
    return {
        "department": dept,
        "questions": public_questions,
        "expires_at": deadline.isoformat(),
        "duration_seconds": settings.technical_test_duration_minutes * 60,
        "brand": normalize_brand(candidate.brand),
    }


@router.post("/public/{token}/submit-test")
def submit_public_test(
    token: str,
    body: CandidateTestSubmit,
    db: Session = Depends(get_db),
):
    token_row = db.scalar(
        select(EvaluationToken).where(
            EvaluationToken.token == token,
            EvaluationToken.is_used.is_(False),
            EvaluationToken.expires_at > datetime.now(UTC)
        )
    )
    if not token_row:
        raise HTTPException(status_code=404, detail="Token not found, expired, or already used")

    _assert_test_not_expired(token_row)
        
    evaluation = db.get(Evaluation, token_row.evaluation_id)
    if evaluation.type != EvaluationType.TECHNICAL_TEST:
         raise HTTPException(status_code=400, detail="This evaluation is not a technical test")
         
    candidate = db.get(Candidate, evaluation.candidate_id)
    dept = _candidate_dept_key(candidate)
    
    answers_map = token_row.test_data.get("answers", {})
    correct_count = 0
    total_count = len(answers_map) if answers_map else 0
    question_scores = {}
    
    for q_id, correct_ans in answers_map.items():
        cand_ans = body.answers.get(q_id)
        if cand_ans is None:
            cand_ans = body.answers.get(str(q_id))
        if cand_ans and str(cand_ans).strip().upper() == str(correct_ans).strip().upper():
            correct_count += 1
            question_scores[str(q_id)] = 1
        else:
            question_scores[str(q_id)] = 0
            
    percentage = int((correct_count / total_count) * 100) if total_count > 0 else 0
    
    evaluation.scores = {
        "candidate_answers": body.answers,
        "question_scores": question_scores,
        "correct_answers": correct_count,
        "total_questions": total_count,
        "percentage": percentage,
        "questions": (token_row.test_data or {}).get("questions") or [],
        "answer_key": answers_map,
    }
    
    evaluation.status = InterviewStatus.EVALUATED
    evaluation.verdict = EvaluationVerdict.PASS if percentage >= 50 else EvaluationVerdict.FAIL
    
    token_row.is_used = True
    
    db.add(ActivityLog(
        candidate_id=candidate.id,
        activity_type=ActivityType.FORM,
        title="Technical Test Auto-Evaluated",
        description=f"Candidate scored {percentage}% ({correct_count}/{total_count}). System auto-assigned {evaluation.verdict.value} verdict.",
        created_by_user_id=None
    ))
    
    db.commit()
    return {
        "status": "success",
        "message": "Technical test submitted and graded.",
        "correct_answers": correct_count,
        "total_questions": total_count,
    }


@router.post("/{eval_id}/send-whatsapp-invite")
def send_evaluation_whatsapp_invite(
    eval_id: UUID,
    body: EvaluationWhatsAppInvite,
    db: Session = Depends(get_db),
    current_user=Depends(require_roles(UserRole.ADMIN, UserRole.HO_HR, UserRole.LOCAL_HR)),
):
    evaluation = db.get(Evaluation, eval_id)
    if not evaluation:
        raise HTTPException(status_code=404, detail="Evaluation not found")
        
    candidate = get_candidate_for_user(db, evaluation.candidate_id, current_user, write=True)
        
    vars_map = body.variables or {}
    if body.recipient_type == "INTERVIEWER":
        template_name = brand_setting(
            candidate.brand,
            settings.whatsapp_interviewer_template_name,
            settings.whatsapp_river_interviewer_template_name,
        )
        placeholders = interviewer_placeholders(vars_map)
    elif evaluation.type == EvaluationType.TECHNICAL_TEST:
        template_name = brand_setting(
            candidate.brand,
            settings.whatsapp_technical_test_template_name,
            settings.whatsapp_river_technical_test_template_name,
        )
        placeholders = technical_test_placeholders(vars_map)
    elif evaluation.type in {
        EvaluationType.HQ_INTERVIEW,
        EvaluationType.HQ_INTERVIEW_1,
        EvaluationType.HQ_INTERVIEW_2,
    }:
        if evaluation.interview_mode == InterviewMode.ONLINE:
            template_name = brand_setting(
                candidate.brand,
                settings.whatsapp_ho_online_interview_template_name,
                settings.whatsapp_river_ho_online_interview_template_name,
            )
            placeholders = online_interview_placeholders(vars_map)
        else:
            template_name = brand_setting(
                candidate.brand,
                settings.whatsapp_ho_interview_template_name,
                settings.whatsapp_river_ho_interview_template_name,
            )
            placeholders = hr_interview_placeholders(vars_map)
    else:
        template_name = brand_setting(
            candidate.brand,
            settings.whatsapp_hr_interview_template_name,
            settings.whatsapp_river_hr_interview_template_name,
        )
        placeholders = hr_interview_placeholders(vars_map)

    external_message_id = None
    try:
        res = send_template(
            to_phone=body.to_phone,
            template_name=template_name,
            placeholders=placeholders,
        )
        messages = res.get("messages", [])
        if messages:
            external_message_id = messages[0].get("id")

        status_comm = CommunicationStatus.SENT
        err_msg = None
    except DoubleTickError as e:
        status_comm = CommunicationStatus.FAILED
        err_msg = e.user_message
    except Exception as e:
        status_comm = CommunicationStatus.FAILED
        err_msg = friendly_doubletick_error(str(e))

    content_lines = [
        f"Template: {template_name}",
        f"To: {body.to_phone}",
    ]
    for key, val in vars_map.items():
        content_lines.append(f"{key}: {val}")
        
    # Write to communications table
    comm = Communication(
        candidate_id=candidate.id,
        type=CommunicationType.WHATSAPP,
        direction=CommunicationDirection.OUTGOING,
        status=status_comm,
        subject="Interview WhatsApp Invitation",
        content_preview="\n".join(content_lines),
        external_message_id=external_message_id,
        created_by=current_user.id
    )
    db.add(comm)
    
    # Write Activity Log
    act = ActivityLog(
        candidate_id=candidate.id,
        activity_type=ActivityType.WHATSAPP,
        title="Interview Invite Sent (WhatsApp)",
        description=f"Invite sent to {body.to_phone}. Status: {status_comm.value}" + (f" Error: {err_msg}" if err_msg else ""),
        created_by_user_id=current_user.id
    )
    db.add(act)
    db.commit()
    
    if status_comm == CommunicationStatus.FAILED:
        raise HTTPException(status_code=500, detail=f"Failed to send invite: {err_msg}")
        
    return {"status": "success", "message_id": external_message_id}


_IST = ZoneInfo("Asia/Kolkata")
_UNSET_INVITE_ROLES = {"", "unknown", "unknown position", "the applied"}


def _invite_role_label(candidate: Candidate) -> str:
    for raw in (getattr(candidate, "position_applied_for", None), getattr(candidate, "department", None)):
        text = str(raw or "").strip()
        if text and text.casefold() not in _UNSET_INVITE_ROLES:
            return text
    return "the applied role"


def _format_invite_datetime(scheduled_time: datetime) -> tuple[str, str]:
    dt = scheduled_time if scheduled_time.tzinfo is not None else scheduled_time.replace(tzinfo=UTC)
    local_dt = dt.astimezone(_IST)
    date_label = local_dt.strftime("%d/%m/%Y")
    time_label = local_dt.strftime("%I:%M %p").lower()
    return date_label, time_label


def _ho_interview_invite_email_content(
    evaluation: Evaluation,
    candidate: Candidate,
    recruiter_name: str,
) -> tuple[str, str, str]:
    from app.api.v1.settings import KALAMASSERY_MAPS

    brand = brand_label(getattr(candidate, "brand", None))
    is_river = brand_is_river(getattr(candidate, "brand", None))
    name = escape(getattr(candidate, "full_name", None) or "Candidate")
    role = _invite_role_label(candidate)
    safe_role = escape(role)
    safe_recruiter = escape(recruiter_name or "Head Office HR")
    date_label, time_label = _format_invite_datetime(evaluation.scheduled_time)
    safe_date = escape(date_label)
    safe_time = escape(time_label)
    loc = (evaluation.location_or_link or "").strip()
    is_online = evaluation.interview_mode == InterviewMode.ONLINE

    subject = (
        f"Head Office Interview Invitation – {role} at {brand}"
        if role != "the applied role"
        else f"Head Office Interview Invitation – {brand}"
    )

    if is_online:
        is_telephonic = loc.casefold() == "telephonic"
        is_whatsapp_video = loc.casefold() == "whatsapp video call"
        has_custom_link = bool(
            loc and loc.casefold() not in {"telephonic", "google meet", "whatsapp video call"}
        )
        if is_telephonic:
            mode_text = "Online (Telephonic)"
            details_html = (
                f"<p>Our {escape(brand)} Head Office team will call you on your registered phone number at the scheduled time.</p>"
                "<p>Please keep your phone available.</p>"
            )
            preview_extra = "Mode: Online (Telephonic). Candidate asked to keep phone available."
        elif is_whatsapp_video:
            mode_text = "Online (WhatsApp Video Call)"
            details_html = (
                f"<p>Our {escape(brand)} Head Office team will connect with you via WhatsApp Video Call on your registered phone number at the scheduled time.</p>"
                "<p>Please keep your phone available on WhatsApp with a stable internet connection.</p>"
            )
            preview_extra = "Mode: Online (WhatsApp Video Call). Candidate asked to keep WhatsApp available."
        elif has_custom_link:
            mode_text = "Online (Google Meet)"
            safe_link = escape(loc)
            details_html = (
                f'<p><strong>Google Meet Link:</strong> <a href="{safe_link}" style="color: #0369a1; word-break: break-all;">{safe_link}</a></p>'
                "<p>Please join on time and ensure a stable internet connection.</p>"
            )
            preview_extra = f"Mode: Online (Google Meet). Link: {loc}"
        else:
            mode_text = "Online (Google Meet)"
            details_html = (
                "<p>More details about the Google Meet interview, including the joining link, will be shared with you shortly.</p>"
                "<p>Please be ready at the scheduled time and keep your phone available for the joining details.</p>"
            )
            preview_extra = "Mode: Online (Google Meet). Joining link will be shared shortly."

        body_html = f"""
        <html>
          <body style="font-family: Arial, sans-serif; color: #1f2937; line-height: 1.55;">
            <p>Dear {name},</p>
            <p>Your Head Office interview for <strong>{safe_role}</strong> at {escape(brand)} is scheduled.</p>
            <p>
              <strong>Date:</strong> {safe_date}<br>
              <strong>Reporting Time:</strong> {safe_time}<br>
              <strong>Mode:</strong> {escape(mode_text)}
            </p>
            {details_html}
            <p>Regards,<br>{safe_recruiter}<br>Talent Acquisition Team<br>{escape(brand)} HR</p>
          </body>
        </html>
        """
    else:
        default_meeting_point = (
            "River HR desk"
            if is_river
            else "Nippon Toyota, Kalamassery (Floor 3rd – Sales Training Room / HR Department)"
        )
        meeting_point = loc or default_meeting_point
        safe_meeting_point = escape(meeting_point)
        if is_river:
            venue_html = (
                f"<p>This is to inform you that, pertaining to your application for <strong>{safe_role}</strong>, "
                f"we have scheduled a direct interview on <strong>{safe_date}</strong> at {escape(brand)}.</p>"
                f"<p><strong>Reporting Time:</strong> {safe_time}<br>"
                "<strong>Mode:</strong> Walk-in<br>"
                "<strong>Dress Code:</strong> Formal Wear with Proper Grooming (Mandatory)<br>"
                f"<strong>Meeting Point:</strong> {safe_meeting_point}<br>"
                "<strong>Touch Point 1:</strong> River Talent Acquisition</p>"
            )
            footer_contact = f"{escape(brand)}"
        else:
            safe_maps = escape(KALAMASSERY_MAPS)
            venue_html = (
                f"<p>This is to inform you that, pertaining to your application for <strong>{safe_role}</strong>, "
                f"we have scheduled a Direct interview on <strong>{safe_date}</strong> at Nippon Toyota, Kalamassery.</p>"
                f"<p><strong>Reporting Time:</strong> {safe_time}<br>"
                "<strong>Mode:</strong> Walk-in at Head Office<br>"
                "<strong>Dress Code:</strong> Formal Wear with Proper Grooming (Mandatory)<br>"
                f"<strong>Meeting Point:</strong> {safe_meeting_point}<br>"
                "<strong>Touch Point 1:</strong> Sreehari (HRD) 8606986060<br>"
                "<strong>Touch Point 2:</strong> Mathew (HRD) 9544286099</p>"
                f'<p><strong>Location Link:</strong> <a href="{safe_maps}" style="color: #0369a1; word-break: break-all;">{safe_maps}</a></p>'
            )
            footer_contact = "Nippon Toyota<br>9544286099"

        preview_extra = f"Mode: Walk-in. Venue: {meeting_point}"
        body_html = f"""
        <html>
          <body style="font-family: Arial, sans-serif; color: #1f2937; line-height: 1.55;">
            <p>Dear {name},</p>
            <p>&ldquo;Greetings from {escape(brand)} HRD&rdquo;</p>
            {venue_html}
            <p>Please bring an updated bio-data and a passport size photo.</p>
            <p>Regards,<br>{safe_recruiter}<br>Talent Acquisition Team<br>{footer_contact}</p>
          </body>
        </html>
        """

    preview = (
        f"Head Office interview invitation for {role} on {date_label} at {time_label}. "
        f"{preview_extra}"
    )
    return subject, body_html, preview


@router.post("/{eval_id}/send-email-invite")
def send_evaluation_email_invite(
    eval_id: UUID,
    db: Session = Depends(get_db),
    current_user=Depends(require_roles(UserRole.ADMIN, UserRole.HO_HR)),
):
    evaluation = db.get(Evaluation, eval_id)
    if not evaluation:
        raise HTTPException(status_code=404, detail="Evaluation not found")

    candidate = get_candidate_for_user(db, evaluation.candidate_id, current_user, write=True)
    candidate_email = (getattr(candidate, "email", None) or "").strip()
    if not candidate_email:
        raise HTTPException(status_code=400, detail="Candidate does not have an email address on file.")
    if not evaluation.scheduled_time or not evaluation.interview_mode:
        raise HTTPException(status_code=400, detail="Save the interview schedule before sending the email invitation.")
    if evaluation.interview_mode == InterviewMode.PHYSICAL and not (evaluation.location_or_link or "").strip():
        raise HTTPException(status_code=400, detail="Set the Head Office location before sending the email invitation.")

    subject, body_html, preview = _ho_interview_invite_email_content(
        evaluation,
        candidate,
        getattr(current_user, "full_name", None) or "Head Office HR",
    )
    cc_emails = [
        email
        for email in ho_interview_invite_cc_emails(db, candidate)
        if email.casefold() != candidate_email.casefold()
    ]
    from_name = f"{brand_label(getattr(candidate, 'brand', None))} HR"

    err_msg = None
    try:
        send_email(
            to_email=candidate_email,
            subject=subject,
            body_html=body_html,
            cc_emails=cc_emails,
            from_name=from_name,
        )
        status_comm = CommunicationStatus.SENT
    except EmailSendError as e:
        status_comm = CommunicationStatus.FAILED
        err_msg = str(e)

    comm = Communication(
        candidate_id=candidate.id,
        type=CommunicationType.EMAIL,
        direction=CommunicationDirection.OUTGOING,
        status=status_comm,
        subject=subject,
        content_preview=(f"Email failed: {err_msg}" if err_msg else preview)[:255],
        created_by=current_user.id,
    )
    db.add(comm)

    act = ActivityLog(
        candidate_id=candidate.id,
        activity_type=ActivityType.EMAIL,
        title=(
            "Interview Invite Sent (Email)"
            if status_comm == CommunicationStatus.SENT
            else "Interview Invite Failed (Email)"
        ),
        description=(
            f"Invite emailed to {candidate_email}"
            + (f" (CC: {', '.join(cc_emails)})" if cc_emails else "")
            + (f". Error: {err_msg}" if err_msg else ".")
        ),
        created_by_user_id=current_user.id,
    )
    db.add(act)
    db.commit()

    if status_comm == CommunicationStatus.FAILED:
        raise HTTPException(status_code=400, detail=err_msg)

    return {"status": "success", "to_email": candidate_email, "cc_emails": cc_emails}



