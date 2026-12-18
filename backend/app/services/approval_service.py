"""Optional, non-blocking approver workflow (Jerry's review add-on)."""

from __future__ import annotations

from datetime import UTC, datetime
from html import escape
import logging
from typing import Any

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.branding import brand_label
from app.core.config import settings
from app.core.offer_cc import approver_decision_cc_emails, approver_send_cc_emails
from app.models.activity_log import ActivityLog
from app.models.candidate import Candidate
from app.models.candidate_profile import CandidateProfile
from app.models.communication import Communication
from app.models.enums import (
    ActivityType,
    CommunicationDirection,
    CommunicationStatus,
    CommunicationType,
    PipelineStage,
    UserRole,
)
from app.models.user import User
from app.services.email import EmailSendError, send_email

logger = logging.getLogger(__name__)

APPROVER_FALLBACK_EMAIL = "jerry@nippontoyota.com"
HO_HR_FALLBACK_EMAIL = "recruitment@nippontoyota.com"
NAVEEN_FALLBACK_EMAIL = "naveen@nippontoyota.com"
APPROVER_VISIBLE_STATUSES = ("PENDING", "APPROVED")

APPROVER_ELIGIBLE_STAGES = frozenset(
    {
        PipelineStage.CSS,
        PipelineStage.SALARY_DETAILS,
        PipelineStage.FINAL_APPROVAL,
        PipelineStage.OFFER_RESPONSE,
        PipelineStage.HIRED,
    }
)


def _raw_data(candidate: Candidate) -> dict[str, Any]:
    profile = getattr(candidate, "profile", None)
    raw = getattr(profile, "raw_data", None) if profile else None
    return dict(raw) if isinstance(raw, dict) else {}


def get_approver_review(candidate: Candidate) -> dict[str, Any]:
    review = _raw_data(candidate).get("approver_review")
    return dict(review) if isinstance(review, dict) else {}


def _parse_iso(value: Any) -> datetime | None:
    if isinstance(value, datetime):
        return value
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        return datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return None


def approver_fields(candidate: Candidate) -> dict[str, Any]:
    review = get_approver_review(candidate)
    status = str(review.get("status") or "").upper()
    if status not in APPROVER_VISIBLE_STATUSES:
        return {
            "approver_status": None,
            "approver_sent_at": None,
            "approver_approved_at": None,
            "approver_notes": None,
            "approver_reviewed_by": None,
        }
    return {
        "approver_status": status,
        "approver_sent_at": _parse_iso(review.get("sent_at")),
        "approver_approved_at": _parse_iso(review.get("approved_at")),
        "approver_notes": review.get("interview_notes") or None,
        "approver_reviewed_by": review.get("approved_by_name") or None,
    }


def is_sent_for_approval(candidate: Candidate, db: Session | None = None) -> bool:
    status = approver_fields(candidate)["approver_status"]
    if status in APPROVER_VISIBLE_STATUSES:
        return True
    if getattr(candidate, "profile", None) is not None or db is None:
        return False
    raw = db.scalar(
        select(CandidateProfile.raw_data).where(CandidateProfile.candidate_id == candidate.id)
    )
    if isinstance(raw, dict):
        review = raw.get("approver_review")
        if isinstance(review, dict):
            return str(review.get("status") or "").upper() in APPROVER_VISIBLE_STATUSES
    return False


def _resolve_approver_email(db: Session) -> str:
    if hasattr(db, "scalar"):
        email = db.scalar(
            select(User.email)
            .where(User.role == UserRole.APPROVER, User.is_active.is_(True))
            .order_by(User.created_at.asc())
            .limit(1)
        )
        if email:
            return email.strip()
    configured = (getattr(settings, "jerry_email", "") or "").strip()
    return configured or APPROVER_FALLBACK_EMAIL


def _resolve_ho_hr_email(db: Session) -> str:
    if hasattr(db, "scalar"):
        email = db.scalar(
            select(User.email)
            .where(User.role == UserRole.HO_HR, User.is_active.is_(True))
            .order_by(User.created_at.asc())
            .limit(1)
        )
        if email:
            return email.strip()
    return HO_HR_FALLBACK_EMAIL


def _resolve_naveen_email() -> str:
    configured = (getattr(settings, "naveen_email", "") or "").strip()
    return configured or NAVEEN_FALLBACK_EMAIL


def _candidate_portal_link(candidate: Candidate) -> str:
    return f"{settings.public_app_url.rstrip('/')}/candidates/{candidate.id}"


def _send_notification_email(
    db: Session,
    *,
    candidate: Candidate,
    sender: User,
    to_email: str,
    cc_emails: list[str] | None = None,
    subject: str,
    body_html: str,
    preview: str,
) -> tuple[str, str | None]:
    status = CommunicationStatus.SENT
    error: str | None = None
    try:
        send_email(
            to_email=to_email,
            subject=subject,
            body_html=body_html,
            cc_emails=cc_emails or None,
            from_name=f"{brand_label(getattr(candidate, 'brand', None))} Recruitment Portal",
        )
    except EmailSendError as exc:
        status = CommunicationStatus.FAILED
        error = str(exc)
        logger.warning("Approver workflow email failed for %s: %s", candidate.id, error)

    cc_note = f" (CC: {', '.join(cc_emails)})" if cc_emails else ""
    db.add(
        Communication(
            candidate_id=candidate.id,
            type=CommunicationType.EMAIL,
            direction=CommunicationDirection.OUTGOING,
            status=status,
            subject=subject,
            content_preview=f"To: {to_email}{cc_note} — {preview}"[:255],
            created_by=sender.id,
        )
    )
    return status.value, error


def _ensure_profile(db: Session, candidate: Candidate) -> CandidateProfile:
    if candidate.profile is None:
        candidate.profile = CandidateProfile(candidate_id=candidate.id)
        db.add(candidate.profile)
    return candidate.profile


def send_candidate_for_approval(
    db: Session,
    candidate: Candidate,
    user: User,
    *,
    send_email_notification: bool = True,
    via_whatsapp: bool = False,
) -> Candidate:
    review = get_approver_review(candidate)
    current_status = str(review.get("status") or "").upper()

    if candidate.current_stage not in APPROVER_ELIGIBLE_STAGES and current_status not in APPROVER_VISIBLE_STATUSES:
        raise HTTPException(
            status_code=400,
            detail="Candidate can be sent for approval starting from the CSS stage onwards.",
        )

    if current_status == "APPROVED":
        raise HTTPException(
            status_code=400,
            detail="Candidate has already been approved.",
        )

    now = datetime.now(UTC).isoformat()
    to_email = _resolve_approver_email(db)
    ho_email = _resolve_ho_hr_email(db)
    cc_emails = approver_send_cc_emails(
        db,
        candidate,
        ho_email=ho_email,
        exclude_email=to_email,
    )
    portal_link = _candidate_portal_link(candidate)
    branch = candidate.branch_location or "Not specified"
    department = candidate.department or "Not specified"
    position = candidate.position_applied_for or "Not specified"

    subject = f"Candidate Awaiting Approval: {candidate.full_name} ({position})"
    body_html = f"""
    <html>
      <body style="font-family: Arial, sans-serif; color: #1f2937; line-height: 1.55;">
        <p>Hello Jerry,</p>
        <p>Head Office HR has sent the following candidate for your review and approval:</p>
        <table style="border-collapse: collapse; margin: 12px 0;">
          <tr><td style="padding: 4px 12px 4px 0; font-weight: bold;">Candidate:</td><td>{escape(candidate.full_name)} ({escape(candidate.candidate_id)})</td></tr>
          <tr><td style="padding: 4px 12px 4px 0; font-weight: bold;">Position:</td><td>{escape(position)}</td></tr>
          <tr><td style="padding: 4px 12px 4px 0; font-weight: bold;">Department:</td><td>{escape(department)}</td></tr>
          <tr><td style="padding: 4px 12px 4px 0; font-weight: bold;">Branch:</td><td>{escape(branch)}</td></tr>
          <tr><td style="padding: 4px 12px 4px 0; font-weight: bold;">Sent by:</td><td>{escape(user.full_name)}</td></tr>
        </table>
        <p>
          <a href="{escape(portal_link)}" style="display: inline-block; padding: 10px 18px; background-color: #111827; color: #ffffff; text-decoration: none; border-radius: 6px; font-weight: bold;">
            Open Candidate Dossier
          </a>
        </p>
        <p style="font-size: 12px; color: #6b7280;">You can review the Application Form, Resume, Technical Test results, CSS, add your interview notes, and approve the candidate.</p>
      </body>
    </html>
    """
    preview = f"Candidate {candidate.full_name} ({position}) sent for Jerry's approval."
    email_status: str | None = None
    email_error: str | None = None
    if send_email_notification:
        email_status, email_error = _send_notification_email(
            db,
            candidate=candidate,
            sender=user,
            to_email=to_email,
            cc_emails=cc_emails,
            subject=subject,
            body_html=body_html,
            preview=preview,
        )

    profile = _ensure_profile(db, candidate)
    raw_data = dict(profile.raw_data or {})
    review_update: dict[str, Any] = {
        "status": "PENDING",
        "sent_at": review.get("sent_at") or now,
        "last_reminded_at": now,
        "sent_by_user_id": str(user.id),
        "sent_by_name": user.full_name,
    }
    if send_email_notification:
        review_update["notifyEmailStatus"] = email_status
        review_update["notifyEmailError"] = email_error
    if via_whatsapp:
        review_update["whatsappSentAt"] = now
    review.update(review_update)
    raw_data["approver_review"] = review
    profile.raw_data = raw_data

    db.add(
        ActivityLog(
            candidate_id=candidate.id,
            activity_type=ActivityType.WHATSAPP if via_whatsapp else ActivityType.SYSTEM,
            title="Sent for Jerry's Approval (WhatsApp)" if via_whatsapp else "Sent for Jerry's Approval",
            description=(
                f"WhatsApp approval intimation opened for Jerry by {user.full_name}."
                if via_whatsapp
                else f"Sent to {to_email} for optional final review by {user.full_name}."
            ),
            created_by_user_id=user.id,
        )
    )
    return candidate


def submit_approver_decision(
    db: Session,
    candidate: Candidate,
    user: User,
    *,
    action: str,
    interview_notes: str | None = None,
) -> Candidate:
    review = get_approver_review(candidate)
    current_status = str(review.get("status") or "").upper()
    if current_status not in APPROVER_VISIBLE_STATUSES:
        raise HTTPException(
            status_code=400,
            detail="Candidate has not been sent for approval yet.",
        )

    now = datetime.now(UTC).isoformat()
    cleaned_notes = interview_notes.strip() if isinstance(interview_notes, str) else None
    if cleaned_notes is not None:
        review["interview_notes"] = cleaned_notes
    review["updated_at"] = now

    if action == "APPROVE":
        review["status"] = "APPROVED"
        review["approved_at"] = review.get("approved_at") or now
        review["approved_by_user_id"] = str(user.id)
        review["approved_by_name"] = user.full_name

        ho_email = _resolve_ho_hr_email(db)
        cc_emails = approver_decision_cc_emails(
            db,
            candidate,
            naveen_email=_resolve_naveen_email(),
            exclude_email=ho_email,
        )
        portal_link = _candidate_portal_link(candidate)
        position = candidate.position_applied_for or "Not specified"
        branch = candidate.branch_location or "Not specified"
        notes_html = (
            f"<p><strong>Interview Notes:</strong><br>{escape(review.get('interview_notes') or '').replace(chr(10), '<br>')}</p>"
            if review.get("interview_notes")
            else "<p><em>No additional interview notes entered.</em></p>"
        )
        subject = f"Candidate Approved by {user.full_name}: {candidate.full_name} ({position})"
        body_html = f"""
        <html>
          <body style="font-family: Arial, sans-serif; color: #1f2937; line-height: 1.55;">
            <p>Hello Head Office HR Team,</p>
            <p><strong>{escape(user.full_name)}</strong> has approved the following candidate:</p>
            <table style="border-collapse: collapse; margin: 12px 0;">
              <tr><td style="padding: 4px 12px 4px 0; font-weight: bold;">Candidate:</td><td>{escape(candidate.full_name)} ({escape(candidate.candidate_id)})</td></tr>
              <tr><td style="padding: 4px 12px 4px 0; font-weight: bold;">Position:</td><td>{escape(position)}</td></tr>
              <tr><td style="padding: 4px 12px 4px 0; font-weight: bold;">Branch:</td><td>{escape(branch)}</td></tr>
            </table>
            {notes_html}
            <p>
              <a href="{escape(portal_link)}" style="display: inline-block; padding: 10px 18px; background-color: #059669; color: #ffffff; text-decoration: none; border-radius: 6px; font-weight: bold;">
                View Candidate in Portal
              </a>
            </p>
          </body>
        </html>
        """
        preview = f"Candidate {candidate.full_name} approved by {user.full_name}."
        email_status, email_error = _send_notification_email(
            db,
            candidate=candidate,
            sender=user,
            to_email=ho_email,
            cc_emails=cc_emails,
            subject=subject,
            body_html=body_html,
            preview=preview,
        )
        review["approvalEmailStatus"] = email_status
        review["approvalEmailError"] = email_error

        note_summary = f" Notes: {review['interview_notes']}" if review.get("interview_notes") else ""
        db.add(
            ActivityLog(
                candidate_id=candidate.id,
                activity_type=ActivityType.NOTE,
                title=f"Approved by {user.full_name}",
                description=f"Candidate approved by {user.full_name}.{note_summary}",
                created_by_user_id=user.id,
            )
        )
    else:
        db.add(
            ActivityLog(
                candidate_id=candidate.id,
                activity_type=ActivityType.NOTE,
                title=f"Approver Interview Notes Updated ({user.full_name})",
                description=review.get("interview_notes") or "Notes cleared.",
                created_by_user_id=user.id,
            )
        )

    profile = _ensure_profile(db, candidate)
    raw_data = dict(profile.raw_data or {})
    raw_data["approver_review"] = review
    profile.raw_data = raw_data
    return candidate
