from __future__ import annotations

from datetime import datetime, time, timedelta
from typing import Iterator
from zoneinfo import ZoneInfo

from sqlalchemy import Select, String, and_, case, cast, exists, func, or_, select
from sqlalchemy.orm import Session, aliased, joinedload, load_only

from app.core.ho_pipeline import HO_HANDOVER_STAGES, HO_HR_PIPELINE_STAGES
from app.core.branding import NIPPON_TOYOTA, RIVER, brand_is_river
from app.models.candidate import Candidate
from app.models.candidate_profile import CandidateProfile
from app.models.document import Document
from app.models.enums import DocumentType, PipelineStage, UserRole
from app.models.stage_history import StageHistory
from app.models.user import User
from app.schemas.candidate_query import CandidateListQuery, CandidateSortField, SortDirection


_IST = ZoneInfo("Asia/Kolkata")


def candidate_list_load_options():
    """Load only columns needed to render the paginated candidate table.

    Candidate rows also contain workflow JSONB blobs that are not part of the
    list response. Deferring them keeps the common list query and its count
    window from transferring unnecessary data over the database connection.
    """
    return load_only(
        Candidate.id,
        Candidate.candidate_id,
        Candidate.full_name,
        Candidate.phone,
        Candidate.email,
        Candidate.source,
        Candidate.source_reference,
        Candidate.brand,
        Candidate.position_applied_for,
        Candidate.experience,
        Candidate.department,
        Candidate.pre_form_token,
        Candidate.pre_form_token_purpose,
        Candidate.pre_form_token_revoked,
        Candidate.pre_form_status,
        Candidate.pre_form_sent_at,
        Candidate.pre_form_expires_at,
        Candidate.pre_form_submitted_at,
        Candidate.current_stage,
        Candidate.branch_location,
        Candidate.visit_branch,
        Candidate.visit_date,
        Candidate.visit_time,
        Candidate.visit_maps_link,
        Candidate.visit_instructions,
        Candidate.is_duplicate_flagged,
        Candidate.duplicate_of_candidate_id,
        Candidate.assigned_hr_user_id,
        Candidate.assigned_manager_id,
        Candidate.assigned_gm_id,
        Candidate.offer_status,
        Candidate.applied_at,
        Candidate.created_at,
        Candidate.updated_at,
    )


def candidate_work_state_load_options():
    """Load only columns used to derive queue metadata for a candidate."""
    return load_only(
        Candidate.id,
        Candidate.current_stage,
        Candidate.pre_form_status,
        Candidate.offer_status,
        Candidate.salary_data,
        Candidate.created_at,
    )


def _approver_status_expr(profile_model=CandidateProfile):
    return profile_model.raw_data["approver_review"]["status"].astext


def _approver_profile_exists(statuses: tuple[str, ...]):
    profile_alias = aliased(CandidateProfile)
    return exists(
        select(profile_alias.id).where(
            profile_alias.candidate_id == Candidate.id,
            _approver_status_expr(profile_alias).in_(statuses),
        )
    )


def _role_predicate(user: User):
    if user.role in (UserRole.ADMIN, UserRole.HO_HR):
        return Candidate.current_stage.in_(HO_HR_PIPELINE_STAGES)
    if user.role == UserRole.APPROVER:
        return _approver_profile_exists(("PENDING", "APPROVED"))
    if user.role == UserRole.LOCAL_HR:
        brand_clause = (
            Candidate.brand == RIVER
            if brand_is_river(user.brand)
            else or_(Candidate.brand.is_(None), Candidate.brand == NIPPON_TOYOTA)
        )
        return and_(Candidate.branch_location == user.branch_location, brand_clause)
    return Candidate.id.is_(None)


def _utc_day_bounds(start, end):
    start_at = datetime.combine(start, time.min, tzinfo=_IST).astimezone(ZoneInfo("UTC")) if start else None
    end_at = datetime.combine(end, time.min, tzinfo=_IST).astimezone(ZoneInfo("UTC")) if end else None
    return start_at, end_at


_HO_STAGES = frozenset(
    {
        PipelineStage.SENT_TO_HO,
        PipelineStage.HO_INTERVIEW_INTIMATION,
        PipelineStage.HO_INTERVIEWS,
        PipelineStage.HO_HR_INTERVIEW,
        PipelineStage.HO_DEPT_INTERVIEW,
        PipelineStage.CSS,
        PipelineStage.SALARY_DETAILS,
        PipelineStage.FINAL_APPROVAL,
        PipelineStage.OFFER_RESPONSE,
        PipelineStage.HIRED,
    }
)

_OFFER_STAGES = frozenset(
    {
        PipelineStage.CSS,
        PipelineStage.SALARY_DETAILS,
        PipelineStage.FINAL_APPROVAL,
        PipelineStage.OFFER_RESPONSE,
        PipelineStage.HIRED,
    }
)


def queue_clause(queue: str, now_cutoff: datetime | None = None):
    q = (queue or "").upper().strip()
    cutoff = now_cutoff or (datetime.now(ZoneInfo("UTC")) - timedelta(days=4))
    if q == "ON_HOLD":
        return Candidate.current_stage == PipelineStage.ON_HOLD
    if q == "WAITING_FOR_HO":
        return Candidate.current_stage.in_(_HO_STAGES)
    if q == "WAITING_FOR_CANDIDATE":
        return or_(
            func.coalesce(cast(Candidate.pre_form_status, String), "").in_(("SENT", "VIEWED")),
            func.coalesce(Candidate.offer_status, "") == "SENT",
        )
    if q == "READY_FOR_OFFER":
        return and_(
            Candidate.current_stage.in_(_OFFER_STAGES),
            Candidate.salary_data.is_not(None),
            func.coalesce(Candidate.offer_status, "").notin_(("SENT", "ACCEPTED", "DECLINED")),
        )
    if q == "STALLED":
        return and_(
            Candidate.current_stage.notin_((PipelineStage.HIRED, PipelineStage.REJECTED)),
            func.coalesce(Candidate.updated_at, Candidate.created_at) <= cutoff,
        )
    if q == "NEEDS_ACTION":
        waiting_for_candidate = or_(
            and_(
                Candidate.current_stage.in_((PipelineStage.CALL_LETTER, PipelineStage.CANDIDATE_FORM)),
                func.coalesce(cast(Candidate.pre_form_status, String), "").in_(("SENT", "VIEWED")),
            ),
            func.coalesce(Candidate.offer_status, "") == "SENT",
        )
        return and_(
            Candidate.current_stage.is_not(None),
            Candidate.current_stage != PipelineStage.REJECTED,
            func.coalesce(Candidate.offer_status, "").notin_(("ACCEPTED", "DECLINED")),
            ~waiting_for_candidate,
        )
    return None


def _next_action_expression():
    return case(
        (Candidate.current_stage == PipelineStage.REJECTED, "No further action"),
        (Candidate.current_stage == PipelineStage.ON_HOLD, "Review hold"),
        (Candidate.offer_status == "SENT", "Offer sent. Awaiting candidate response"),
        (Candidate.offer_status == "ACCEPTED", "Offer accepted. Complete onboarding"),
        (Candidate.offer_status == "DECLINED", "Offer declined. No further action"),
        (and_(Candidate.current_stage.in_((PipelineStage.CALL_LETTER, PipelineStage.CANDIDATE_FORM)), Candidate.pre_form_status == "SUBMITTED"), "Review application & schedule interview"),
        (and_(Candidate.current_stage.in_((PipelineStage.CALL_LETTER, PipelineStage.CANDIDATE_FORM)), Candidate.pre_form_status.in_(("SENT", "VIEWED"))), "Call letter issued, waiting for candidate response"),
        (Candidate.current_stage.in_((PipelineStage.CALL_LETTER, PipelineStage.CANDIDATE_FORM)), "Call letter to be sent"),
        (Candidate.current_stage == PipelineStage.CSS, "Continue to offer letter"),
        (Candidate.current_stage.in_((PipelineStage.SALARY_DETAILS, PipelineStage.FINAL_APPROVAL, PipelineStage.OFFER_RESPONSE, PipelineStage.HIRED)), "Prepare offer"),
        (Candidate.current_stage == PipelineStage.APPLICATION, "Send to Head Office"),
        (Candidate.current_stage.in_((PipelineStage.SENT_TO_HO, PipelineStage.HO_INTERVIEW_INTIMATION)), "Send Head Office interview intimation"),
        (Candidate.current_stage.in_((PipelineStage.HO_INTERVIEWS, PipelineStage.HO_HR_INTERVIEW, PipelineStage.HO_DEPT_INTERVIEW)), "Complete Head Office interview"),
        (Candidate.current_stage == PipelineStage.INTERVIEWS, "Complete interviews"),
        (Candidate.current_stage == PipelineStage.TEST, "Complete technical test"),
        (Candidate.current_stage == PipelineStage.BACKGROUND_VERIFICATION, "Complete background verification"),
        else_="Advance candidate",
    )


_STAGE_FILTER_ALIASES: dict[PipelineStage, tuple[PipelineStage, ...]] = {
    PipelineStage.CALL_LETTER: (PipelineStage.CALL_LETTER, PipelineStage.CANDIDATE_FORM),
    PipelineStage.CANDIDATE_FORM: (PipelineStage.CALL_LETTER, PipelineStage.CANDIDATE_FORM),
    PipelineStage.INTERVIEWS: (PipelineStage.INTERVIEWS, PipelineStage.BRANCH_INTERVIEW),
    PipelineStage.BRANCH_INTERVIEW: (PipelineStage.INTERVIEWS, PipelineStage.BRANCH_INTERVIEW),
    PipelineStage.HO_INTERVIEWS: (
        PipelineStage.HO_INTERVIEWS,
        PipelineStage.HO_HR_INTERVIEW,
        PipelineStage.HO_DEPT_INTERVIEW,
    ),
}


def build_candidate_list_query(user: User, query: CandidateListQuery) -> Select:
    statement = select(Candidate).where(_role_predicate(user))

    if query.stage:
        expanded_stages = {
            alias
            for stage in query.stage
            for alias in _STAGE_FILTER_ALIASES.get(stage, (stage,))
        }
        statement = statement.where(Candidate.current_stage.in_(expanded_stages))
    if query.offer_status:
        statement = statement.where(Candidate.offer_status.in_(query.offer_status))
    if query.approver_status:
        statuses = tuple(s.upper() for s in query.approver_status if s.strip())
        if statuses:
            statement = statement.where(_approver_profile_exists(statuses))
    if query.branch:
        statement = statement.where(Candidate.branch_location.in_(query.branch))
    if query.source:
        statement = statement.where(Candidate.source.in_(query.source))
    if query.position:
        statement = statement.where(Candidate.position_applied_for.ilike(f"%{query.position}%"))
    if query.next_action:
        statement = statement.where(_next_action_expression().in_(query.next_action))
    if query.queue:
        clause = queue_clause(query.queue)
        if clause is not None:
            statement = statement.where(clause)
    if query.search:
        term = f"%{query.search}%"
        statement = statement.where(or_(
            Candidate.full_name.ilike(term),
            Candidate.candidate_id.ilike(term),
            Candidate.phone.ilike(term),
            Candidate.email.ilike(term),
            Candidate.position_applied_for.ilike(term),
            Candidate.branch_location.ilike(term),
            Candidate.source.ilike(term),
        ))

    for field, column in (("created", Candidate.created_at), ("sent", Candidate.pre_form_sent_at)):
        start, end = _utc_day_bounds(*query.day_range(field))
        if start:
            statement = statement.where(column >= start)
        if end:
            statement = statement.where(column < end)

    sort_column = (
        _next_action_expression()
        if query.sort_by == CandidateSortField.NEXT_ACTION
        else {
            CandidateSortField.CANDIDATE: Candidate.full_name,
            CandidateSortField.POSITION: Candidate.position_applied_for,
            CandidateSortField.STAGE: Candidate.current_stage,
            CandidateSortField.OFFER_RESPONSE: Candidate.offer_status,
            CandidateSortField.BRANCH: Candidate.branch_location,
            CandidateSortField.SOURCE: Candidate.source,
            CandidateSortField.DATE_ADDED: Candidate.created_at,
            CandidateSortField.FORM_SENT: Candidate.pre_form_sent_at,
        }[query.sort_by]
    )
    order = sort_column.asc() if query.sort_direction == SortDirection.ASC else sort_column.desc()
    return statement.order_by(order.nulls_last(), Candidate.candidate_id.asc())


def candidate_list_count(db: Session, statement: Select) -> int:
    return db.scalar(select(func.count()).select_from(statement.order_by(None).subquery())) or 0


def candidate_list_rows(db: Session, statement: Select, page: int, limit: int) -> list[Candidate]:
    return list(db.scalars(statement.offset((page - 1) * limit).limit(limit)).all())


def candidate_list_rows_with_count(
    db: Session,
    statement: Select,
    page: int,
    limit: int,
) -> tuple[list[Candidate], int]:
    """Fetch one page and its filtered total in a single database round trip."""
    counted = statement.add_columns(func.count().over().label("_total_count"))
    result = db.execute(counted.offset((page - 1) * limit).limit(limit))
    rows: list[Candidate] = []
    total_count = 0
    for candidate, row_count in result.all():
        rows.append(candidate)
        total_count = int(row_count or 0)
    return rows, total_count


def build_candidate_list_metadata_query(statement: Select) -> Select:
    """Attach list-only metadata without issuing per-page follow-up queries."""
    resolved_email = func.coalesce(
        Candidate.email,
        CandidateProfile.email,
        CandidateProfile.raw_data["emailId"].astext,
    ).label("_resolved_email")
    has_resume = exists(
        select(Document.id).where(
            Document.candidate_id == Candidate.id,
            Document.doc_type == DocumentType.RESUME,
        )
    ).label("_has_resume")
    reached_head_office = exists(
        select(StageHistory.id).where(
            StageHistory.candidate_id == Candidate.id,
            StageHistory.to_stage.in_(HO_HANDOVER_STAGES),
        )
    )
    handed_over = or_(
        Candidate.current_stage.in_(HO_HANDOVER_STAGES),
        reached_head_office,
    ).label("_handed_over")
    approver_status = _approver_status_expr().label("_approver_status")
    approver_sent_at = CandidateProfile.raw_data["approver_review"]["sent_at"].astext.label("_approver_sent_at")
    approver_approved_at = CandidateProfile.raw_data["approver_review"]["approved_at"].astext.label("_approver_approved_at")

    return (
        statement.outerjoin(CandidateProfile, CandidateProfile.candidate_id == Candidate.id)
        .add_columns(
            func.count().over().label("_total_count"),
            resolved_email,
            has_resume,
            handed_over,
            approver_status,
            approver_sent_at,
            approver_approved_at,
        )
    )


def candidate_list_rows_with_metadata(
    db: Session,
    statement: Select,
    page: int,
    limit: int,
) -> tuple[list[tuple[Candidate, str | None, bool, bool, str | None, str | None, str | None]], int]:
    """Fetch the page, total, email, resume, handover and approver flags in one query."""
    result = db.execute(
        build_candidate_list_metadata_query(statement)
        .offset((page - 1) * limit)
        .limit(limit)
    )
    rows: list[tuple[Candidate, str | None, bool, bool, str | None, str | None, str | None]] = []
    total_count = 0
    for candidate, row_count, email, has_resume, handed_over, approver_status, approver_sent_at, approver_approved_at in result.all():
        rows.append((
            candidate,
            email,
            bool(has_resume),
            bool(handed_over),
            approver_status,
            approver_sent_at,
            approver_approved_at,
        ))
        total_count = int(row_count or 0)
    return rows, total_count


def candidate_csv_rows(db: Session, statement: Select, batch_size: int = 200) -> Iterator[Candidate]:
    statement_with_profile = statement.options(joinedload(Candidate.profile))
    result = db.scalars(statement_with_profile.execution_options(yield_per=batch_size))
    if hasattr(result, "__iter__"):
        yield from result
    elif hasattr(result, "all"):
        yield from result.all()
