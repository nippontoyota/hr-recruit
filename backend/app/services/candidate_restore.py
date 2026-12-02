"""Temporary admin-only candidate recovery parser and atomic restore service."""

from __future__ import annotations

import csv
import io
import json
import re
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

from fastapi import HTTPException, UploadFile, status
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.activity_log import ActivityLog
from app.models.candidate import Candidate
from app.models.candidate_profile import CandidateProfile
from app.models.communication import Communication
from app.models.document import Document
from app.models.enums import (
    ActivityType,
    CommunicationDirection,
    CommunicationStatus,
    CommunicationType,
    DocumentType,
    EvaluationType,
    EvaluationVerdict,
    FormStatus,
    InterviewMode,
    InterviewStatus,
    PipelineStage,
)
from app.models.evaluation import Evaluation
from app.models.stage_history import StageHistory
from app.models.user import User
from app.services import storage
from app.services.document_service import (
    resume_extension,
    resolve_resume_content_type,
    safe_filename,
)

_PHOTO_CONTENT_TYPES = {"image/jpeg", "image/png", "image/webp"}
_PHOTO_EXTENSION_TO_CONTENT_TYPE = {
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".webp": "image/webp",
}

# Exact leading header prefixes exported by Supabase Table Editor, ordered longest/most-specific first.
_TABLE_SIGNATURES: list[tuple[str, str]] = [
    ("candidates", "id,candidate_id,full_name,phone,"),
    ("stage_history", "id,candidate_id,from_stage,to_stage,"),
    ("evaluations", "id,candidate_id,type,status,interview_mode,"),
    ("documents", "id,candidate_id,doc_type,file_name,"),
    ("communications", "id,candidate_id,type,direction,status,"),
    ("activity_logs", "id,candidate_id,activity_type,description,"),
    ("candidate_profiles", "id,candidate_id,version,current_location,"),
]

_ALL_TABLE_NAMES = [name for name, _ in _TABLE_SIGNATURES]
_TZ_SHORT_RE = re.compile(r"([+-]\d{2})$")


def _normalize_iso_timestamp(raw: str) -> str:
    """Normalize Postgres '+00' / '-05' short timezone offsets for strict ISO parsers."""
    s = raw.strip()
    if _TZ_SHORT_RE.search(s):
        return f"{s}:00"
    return s


def _is_null(val: Any) -> bool:
    if val is None:
        return True
    if isinstance(val, str):
        return val == "" or val.strip().lower() == "null"
    return False


def _opt_str(val: Any) -> str | None:
    if val is None:
        return None
    if isinstance(val, str):
        if val == "" or val.strip().lower() == "null":
            return None
        return val
    return str(val)


def _req_str(val: Any, field: str) -> str:
    if val is None or (isinstance(val, str) and val.strip().lower() == "null"):
        raise ValueError(f"Missing required field '{field}'.")
    s = str(val)
    if s == "":
        raise ValueError(f"Missing required field '{field}'.")
    return s


def _opt_uuid(val: Any, field: str) -> UUID | None:
    if _is_null(val):
        return None
    try:
        return UUID(str(val).strip())
    except ValueError as exc:
        raise ValueError(f"Invalid UUID for '{field}': {val!r}") from exc


def _req_uuid(val: Any, field: str) -> UUID:
    parsed = _opt_uuid(val, field)
    if parsed is None:
        raise ValueError(f"Missing required UUID '{field}'.")
    return parsed


def _parse_bool(val: Any, field: str, *, default: bool = False) -> bool:
    if _is_null(val):
        return default
    if isinstance(val, bool):
        return val
    low = str(val).strip().lower()
    if low in {"true", "t", "1", "yes"}:
        return True
    if low in {"false", "f", "0", "no"}:
        return False
    raise ValueError(f"Invalid boolean for '{field}': {val!r}")


def _parse_int(val: Any, field: str) -> int:
    if _is_null(val):
        raise ValueError(f"Missing required integer '{field}'.")
    try:
        return int(str(val).strip())
    except ValueError as exc:
        raise ValueError(f"Invalid integer for '{field}': {val!r}") from exc


def _opt_dt(val: Any, field: str) -> datetime | None:
    if _is_null(val):
        return None
    if isinstance(val, datetime):
        return val
    try:
        return datetime.fromisoformat(_normalize_iso_timestamp(str(val)))
    except ValueError as exc:
        raise ValueError(f"Invalid timestamp for '{field}': {val!r}") from exc


def _req_dt(val: Any, field: str) -> datetime:
    parsed = _opt_dt(val, field)
    if parsed is None:
        raise ValueError(f"Missing required timestamp '{field}'.")
    return parsed


def _opt_json(val: Any, field: str) -> dict[str, Any] | list[Any] | None:
    if _is_null(val):
        return None
    if isinstance(val, (dict, list)):
        return val
    try:
        return json.loads(str(val))
    except ValueError as exc:
        raise ValueError(f"Invalid JSON for '{field}'.") from exc


def _parse_enum(enum_cls: type, val: Any, field: str, *, required: bool = True) -> Any:
    if _is_null(val):
        if required:
            raise ValueError(f"Missing required enum '{field}'.")
        return None
    raw = str(val).strip()
    try:
        return enum_cls(raw)
    except ValueError as exc:
        raise ValueError(f"Invalid {enum_cls.__name__} for '{field}': {raw!r}") from exc


def split_concatenated_csv(raw_text: str) -> dict[str, str]:
    """Split a combined Supabase CSV paste into per-table CSV text blocks.

    Supabase multi-table pastes can join the end of one table directly onto the
    next table's header without a newline (e.g. ``...nullid,candidate_id,...``).
    We scan outside double-quoted CSV fields for each known header prefix.
    """
    normalized = raw_text.replace("\r\n", "\n").replace("\r", "\n").strip()
    if not normalized:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="CSV input is empty.",
        )

    matches: list[tuple[int, str]] = []
    in_quotes = False
    n = len(normalized)
    i = 0

    while i < n:
        ch = normalized[i]
        if ch == '"':
            if in_quotes and i + 1 < n and normalized[i + 1] == '"':
                i += 2
                continue
            in_quotes = not in_quotes
            i += 1
            continue

        if not in_quotes:
            matched_table: str | None = None
            for table_name, sig in _TABLE_SIGNATURES:
                if normalized.startswith(sig, i):
                    matched_table = table_name
                    break
            if matched_table is not None:
                matches.append((i, matched_table))
                i += len(dict(_TABLE_SIGNATURES)[matched_table])
                continue
        i += 1

    if not matches:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                "Could not detect any known table headers (candidates, stage_history, "
                "evaluations, documents, communications, activity_logs, candidate_profiles)."
            ),
        )

    sections: dict[str, str] = {}
    for idx, (start, table_name) in enumerate(matches):
        end = matches[idx + 1][0] if idx + 1 < len(matches) else n
        chunk = normalized[start:end].strip()
        if table_name in sections:
            # Merge if the same table appeared multiple times in a combined paste.
            lines = chunk.splitlines()
            if len(lines) > 1:
                sections[table_name] = sections[table_name].rstrip() + "\n" + "\n".join(lines[1:])
        else:
            sections[table_name] = chunk
    return sections


def _parse_csv_rows(csv_text: str | None, table_name: str) -> list[dict[str, str]]:
    if not csv_text or not csv_text.strip():
        return []
    cleaned = csv_text.replace("\r\n", "\n").replace("\r", "\n").strip()
    reader = csv.DictReader(io.StringIO(cleaned))
    if not reader.fieldnames:
        raise ValueError(f"Table '{table_name}' has no CSV header.")
    if "id" not in reader.fieldnames or (table_name != "candidates" and "candidate_id" not in reader.fieldnames):
        raise ValueError(f"Table '{table_name}' header is missing required key columns.")
    rows: list[dict[str, str]] = []
    for row in reader:
        if None in row:
            raise ValueError(f"Malformed CSV row in '{table_name}' (unexpected extra columns).")
        if all((v is None or v == "") for v in row.values()):
            continue
        rows.append({k: (v if v is not None else "") for k, v in row.items()})
    return rows


def _validate_candidate_row(row: dict[str, str]) -> dict[str, Any]:
    return {
        "id": str(_req_uuid(row.get("id"), "candidates.id")),
        "candidate_id": _req_str(row.get("candidate_id"), "candidates.candidate_id"),
        "full_name": _req_str(row.get("full_name"), "candidates.full_name"),
        "phone": _req_str(row.get("phone"), "candidates.phone"),
        "email": _opt_str(row.get("email")),
        "current_stage": _parse_enum(PipelineStage, row.get("current_stage"), "candidates.current_stage").value,
        "branch_location": _opt_str(row.get("branch_location")),
        "is_duplicate_flagged": _parse_bool(row.get("is_duplicate_flagged"), "candidates.is_duplicate_flagged", default=False),
        "duplicate_of_candidate_id": (
            str(u) if (u := _opt_uuid(row.get("duplicate_of_candidate_id"), "candidates.duplicate_of_candidate_id")) else None
        ),
        "assigned_hr_user_id": (
            str(u) if (u := _opt_uuid(row.get("assigned_hr_user_id"), "candidates.assigned_hr_user_id")) else None
        ),
        "applied_at": _req_dt(row.get("applied_at"), "candidates.applied_at").isoformat(),
        "created_at": _req_dt(row.get("created_at"), "candidates.created_at").isoformat(),
        "updated_at": _req_dt(row.get("updated_at"), "candidates.updated_at").isoformat(),
        "pre_form_token": _opt_str(row.get("pre_form_token")),
        "pre_form_status": _parse_enum(FormStatus, row.get("pre_form_status"), "candidates.pre_form_status").value,
        "pre_form_sent_at": (
            dt.isoformat() if (dt := _opt_dt(row.get("pre_form_sent_at"), "candidates.pre_form_sent_at")) else None
        ),
        "pre_form_submitted_at": (
            dt.isoformat() if (dt := _opt_dt(row.get("pre_form_submitted_at"), "candidates.pre_form_submitted_at")) else None
        ),
        "source": _opt_str(row.get("source")) or "Unknown",
        "source_reference": _opt_str(row.get("source_reference")),
        "assigned_manager_id": (
            str(u) if (u := _opt_uuid(row.get("assigned_manager_id"), "candidates.assigned_manager_id")) else None
        ),
        "assigned_gm_id": (
            str(u) if (u := _opt_uuid(row.get("assigned_gm_id"), "candidates.assigned_gm_id")) else None
        ),
        "is_head_office_hire": _parse_bool(row.get("is_head_office_hire"), "candidates.is_head_office_hire", default=False),
        "interviewer_assignments": _opt_json(row.get("interviewer_assignments"), "candidates.interviewer_assignments"),
        "department": _opt_str(row.get("department")),
        "visit_branch": _opt_str(row.get("visit_branch")),
        "visit_date": dt.isoformat() if (dt := _opt_dt(row.get("visit_date"), "candidates.visit_date")) else None,
        "visit_time": _opt_str(row.get("visit_time")),
        "visit_maps_link": _opt_str(row.get("visit_maps_link")),
        "visit_instructions": _opt_str(row.get("visit_instructions")),
        "offer_status": _opt_str(row.get("offer_status")),
        "salary_data": _opt_json(row.get("salary_data"), "candidates.salary_data"),
        "experience": _opt_str(row.get("experience")) or "Fresher",
        "position_applied_for": _opt_str(row.get("position_applied_for")) or "Unknown",
        "pre_form_expires_at": (
            dt.isoformat() if (dt := _opt_dt(row.get("pre_form_expires_at"), "candidates.pre_form_expires_at")) else None
        ),
        "pre_form_token_purpose": _opt_str(row.get("pre_form_token_purpose")),
        "pre_form_token_revoked": _parse_bool(row.get("pre_form_token_revoked"), "candidates.pre_form_token_revoked", default=False),
        "opening_type": _opt_str(row.get("opening_type")),
        "technical_test_verified": _parse_bool(row.get("technical_test_verified"), "candidates.technical_test_verified", default=False),
        "technical_test_verified_at": (
            dt.isoformat() if (dt := _opt_dt(row.get("technical_test_verified_at"), "candidates.technical_test_verified_at")) else None
        ),
        "technical_test_verified_by_user_id": (
            str(u)
            if (u := _opt_uuid(row.get("technical_test_verified_by_user_id"), "candidates.technical_test_verified_by_user_id"))
            else None
        ),
        "background_verification_completed": _parse_bool(
            row.get("background_verification_completed"),
            "candidates.background_verification_completed",
            default=False,
        ),
        "background_verification_completed_at": (
            dt.isoformat()
            if (dt := _opt_dt(row.get("background_verification_completed_at"), "candidates.background_verification_completed_at"))
            else None
        ),
        "background_verification_completed_by_user_id": (
            str(u)
            if (
                u := _opt_uuid(
                    row.get("background_verification_completed_by_user_id"),
                    "candidates.background_verification_completed_by_user_id",
                )
            )
            else None
        ),
        "brand": _opt_str(row.get("brand")),
    }


def _validate_stage_history_row(row: dict[str, str]) -> dict[str, Any]:
    from_stage = _parse_enum(PipelineStage, row.get("from_stage"), "stage_history.from_stage", required=False)
    to_stage = _parse_enum(PipelineStage, row.get("to_stage"), "stage_history.to_stage", required=True)
    return {
        "id": str(_req_uuid(row.get("id"), "stage_history.id")),
        "candidate_id": str(_req_uuid(row.get("candidate_id"), "stage_history.candidate_id")),
        "from_stage": from_stage.value if from_stage else None,
        "to_stage": to_stage.value,
        "changed_by_user_id": str(_req_uuid(row.get("changed_by_user_id"), "stage_history.changed_by_user_id")),
        "reason": _opt_str(row.get("reason")),
        "created_at": _req_dt(row.get("created_at"), "stage_history.created_at").isoformat(),
    }


def _validate_evaluation_row(row: dict[str, str]) -> dict[str, Any]:
    eval_type = _parse_enum(EvaluationType, row.get("type"), "evaluations.type", required=True)
    eval_status = _parse_enum(InterviewStatus, row.get("status"), "evaluations.status", required=True)
    mode = _parse_enum(InterviewMode, row.get("interview_mode"), "evaluations.interview_mode", required=False)
    verdict = _parse_enum(EvaluationVerdict, row.get("verdict"), "evaluations.verdict", required=False)
    return {
        "id": str(_req_uuid(row.get("id"), "evaluations.id")),
        "candidate_id": str(_req_uuid(row.get("candidate_id"), "evaluations.candidate_id")),
        "type": eval_type.value,
        "status": eval_status.value,
        "interview_mode": mode.value if mode else None,
        "scheduled_time": (
            dt.isoformat() if (dt := _opt_dt(row.get("scheduled_time"), "evaluations.scheduled_time")) else None
        ),
        "location_or_link": _opt_str(row.get("location_or_link")),
        "verdict": verdict.value if verdict else None,
        "remarks": _opt_str(row.get("remarks")),
        "scores": _opt_json(row.get("scores"), "evaluations.scores"),
        "created_at": _req_dt(row.get("created_at"), "evaluations.created_at").isoformat(),
        "updated_at": _req_dt(row.get("updated_at"), "evaluations.updated_at").isoformat(),
        "candidate_response": _opt_str(row.get("candidate_response")),
    }


def _validate_document_row(row: dict[str, str]) -> dict[str, Any]:
    doc_type = _parse_enum(DocumentType, row.get("doc_type"), "documents.doc_type", required=True)
    return {
        "id": str(_req_uuid(row.get("id"), "documents.id")),
        "candidate_id": str(_req_uuid(row.get("candidate_id"), "documents.candidate_id")),
        "doc_type": doc_type.value,
        "file_name": _req_str(row.get("file_name"), "documents.file_name"),
        "content_type": _req_str(row.get("content_type"), "documents.content_type"),
        "storage_path": _req_str(row.get("storage_path"), "documents.storage_path"),
        "file_size_bytes": _parse_int(row.get("file_size_bytes"), "documents.file_size_bytes"),
        "uploaded_by_user_id": (
            str(u) if (u := _opt_uuid(row.get("uploaded_by_user_id"), "documents.uploaded_by_user_id")) else None
        ),
        "created_at": _req_dt(row.get("created_at"), "documents.created_at").isoformat(),
    }


def _validate_communication_row(row: dict[str, str]) -> dict[str, Any]:
    comm_type = _parse_enum(CommunicationType, row.get("type"), "communications.type", required=True)
    direction = _parse_enum(CommunicationDirection, row.get("direction"), "communications.direction", required=True)
    comm_status = _parse_enum(CommunicationStatus, row.get("status"), "communications.status", required=True)
    return {
        "id": str(_req_uuid(row.get("id"), "communications.id")),
        "candidate_id": str(_req_uuid(row.get("candidate_id"), "communications.candidate_id")),
        "type": comm_type.value,
        "direction": direction.value,
        "status": comm_status.value,
        "subject": _opt_str(row.get("subject")),
        "content_preview": _req_str(row.get("content_preview"), "communications.content_preview"),
        "external_message_id": _opt_str(row.get("external_message_id")),
        "created_by": str(u) if (u := _opt_uuid(row.get("created_by"), "communications.created_by")) else None,
        "created_at": _req_dt(row.get("created_at"), "communications.created_at").isoformat(),
    }


def _validate_activity_log_row(row: dict[str, str]) -> dict[str, Any]:
    act_type = _parse_enum(ActivityType, row.get("activity_type"), "activity_logs.activity_type", required=True)
    return {
        "id": str(_req_uuid(row.get("id"), "activity_logs.id")),
        "candidate_id": str(_req_uuid(row.get("candidate_id"), "activity_logs.candidate_id")),
        "activity_type": act_type.value,
        "description": _req_str(row.get("description"), "activity_logs.description"),
        "created_by_user_id": (
            str(u) if (u := _opt_uuid(row.get("created_by_user_id"), "activity_logs.created_by_user_id")) else None
        ),
        "created_at": _req_dt(row.get("created_at"), "activity_logs.created_at").isoformat(),
        "title": _req_str(row.get("title"), "activity_logs.title"),
    }


def _validate_profile_row(row: dict[str, str]) -> dict[str, Any]:
    return {
        "id": str(_req_uuid(row.get("id"), "candidate_profiles.id")),
        "candidate_id": str(_req_uuid(row.get("candidate_id"), "candidate_profiles.candidate_id")),
        "version": _parse_int(row.get("version"), "candidate_profiles.version"),
        "current_location": _opt_str(row.get("current_location")),
        "experience_level": _opt_str(row.get("experience_level")),
        "total_experience": _opt_str(row.get("total_experience")),
        "current_company": _opt_str(row.get("current_company")),
        "expected_salary": _opt_str(row.get("expected_salary")),
        "joining_date": _opt_str(row.get("joining_date")),
        "email": _opt_str(row.get("email")),
        "resume_url": _opt_str(row.get("resume_url")),
        "created_at": _req_dt(row.get("created_at"), "candidate_profiles.created_at").isoformat(),
        "updated_at": _req_dt(row.get("updated_at"), "candidate_profiles.updated_at").isoformat(),
        "raw_data": _opt_json(row.get("raw_data"), "candidate_profiles.raw_data"),
        "photo_url": _opt_str(row.get("photo_url")),
    }


_ROW_VALIDATORS = {
    "candidates": _validate_candidate_row,
    "stage_history": _validate_stage_history_row,
    "evaluations": _validate_evaluation_row,
    "documents": _validate_document_row,
    "communications": _validate_communication_row,
    "activity_logs": _validate_activity_log_row,
    "candidate_profiles": _validate_profile_row,
}


def _collect_user_ids(bundle: dict[str, Any]) -> set[UUID]:
    ids: set[UUID] = set()
    cand = bundle["candidate"]
    for key in (
        "assigned_hr_user_id",
        "assigned_manager_id",
        "assigned_gm_id",
        "technical_test_verified_by_user_id",
        "background_verification_completed_by_user_id",
    ):
        if cand.get(key):
            ids.add(UUID(cand[key]))
    for row in bundle.get("stage_history", []):
        if row.get("changed_by_user_id"):
            ids.add(UUID(row["changed_by_user_id"]))
    for row in bundle.get("documents", []):
        if row.get("uploaded_by_user_id"):
            ids.add(UUID(row["uploaded_by_user_id"]))
    for row in bundle.get("communications", []):
        if row.get("created_by"):
            ids.add(UUID(row["created_by"]))
    for row in bundle.get("activity_logs", []):
        if row.get("created_by_user_id"):
            ids.add(UUID(row["created_by_user_id"]))
    return ids


def parse_and_preview_restore(
    db: Session,
    *,
    raw_csv_text: str | None = None,
    tables: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Parse either combined CSV text or per-table CSV strings and run read-only DB checks."""
    if raw_csv_text and raw_csv_text.strip():
        sections = split_concatenated_csv(raw_csv_text)
    elif tables:
        sections = {k: v for k, v in tables.items() if k in _ALL_TABLE_NAMES and v and v.strip()}
    else:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Provide either combined CSV text or individual table CSV files.",
        )

    if "candidates" not in sections:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Missing required 'candidates' table header.",
        )

    parsed_tables: dict[str, list[dict[str, Any]]] = {}
    try:
        for table_name in _ALL_TABLE_NAMES:
            raw_rows = _parse_csv_rows(sections.get(table_name), table_name)
            validator = _ROW_VALIDATORS[table_name]
            parsed_tables[table_name] = [validator(row) for row in raw_rows]
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    if not parsed_tables["candidates"]:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No candidate rows found in 'candidates' CSV.",
        )

    candidates_by_id = {row["id"]: row for row in parsed_tables["candidates"]}
    if len(candidates_by_id) != len(parsed_tables["candidates"]):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Duplicate candidate UUID found in 'candidates' CSV.",
        )

    child_tables = [t for t in _ALL_TABLE_NAMES if t != "candidates"]
    grouped: dict[str, dict[str, list[dict[str, Any]]]] = {
        cid: {t: [] for t in child_tables} for cid in candidates_by_id
    }
    orphan_rows: list[str] = []
    for table_name in child_tables:
        for row in parsed_tables[table_name]:
            cid = row["candidate_id"]
            if cid not in grouped:
                orphan_rows.append(f"{table_name}:{row['id']}->{cid}")
            else:
                grouped[cid][table_name].append(row)

    if orphan_rows:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Child rows reference candidate UUIDs missing from candidates CSV: {', '.join(orphan_rows[:5])}",
        )

    # Read-only DB conflict & foreign-key checks
    cand_uuids = [UUID(cid) for cid in candidates_by_id]
    cand_codes = [row["candidate_id"] for row in candidates_by_id.values()]
    pre_tokens = [row["pre_form_token"] for row in candidates_by_id.values() if row.get("pre_form_token")]

    existing_by_uuid = set(
        db.scalars(select(Candidate.id).where(Candidate.id.in_(cand_uuids))).all()
    )
    existing_by_code = dict(
        db.execute(
            select(Candidate.candidate_id, Candidate.id).where(Candidate.candidate_id.in_(cand_codes))
        ).all()
    )
    existing_by_token = (
        dict(
            db.execute(
                select(Candidate.pre_form_token, Candidate.id).where(Candidate.pre_form_token.in_(pre_tokens))
            ).all()
        )
        if pre_tokens
        else {}
    )

    all_user_ids: set[UUID] = set()
    bundles: dict[str, dict[str, Any]] = {}
    for cid, cand_row in candidates_by_id.items():
        bundle = {"candidate": cand_row, **grouped[cid]}
        bundles[cid] = bundle
        all_user_ids.update(_collect_user_ids(bundle))

    existing_users = (
        set(db.scalars(select(User.id).where(User.id.in_(list(all_user_ids)))).all())
        if all_user_ids
        else set()
    )

    preview_items: list[dict[str, Any]] = []
    for cid, bundle in bundles.items():
        cand = bundle["candidate"]
        uid = UUID(cid)
        conflict_reasons: list[str] = []
        if uid in existing_by_uuid:
            conflict_reasons.append(f"UUID {cid} already exists")
        if cand["candidate_id"] in existing_by_code:
            conflict_reasons.append(f"Candidate ID {cand['candidate_id']} already exists")
        if cand.get("pre_form_token") and cand["pre_form_token"] in existing_by_token:
            conflict_reasons.append("pre_form_token already exists")

        missing_users = sorted(str(u) for u in _collect_user_ids(bundle) if u not in existing_users)
        docs = bundle["documents"]
        profiles = bundle["candidate_profiles"]
        resume_doc = next((d for d in docs if d["doc_type"] == DocumentType.RESUME.value), None)
        photo_path = next((p["photo_url"] for p in profiles if p.get("photo_url")), None)

        preview_items.append(
            {
                "id": cid,
                "candidate_id": cand["candidate_id"],
                "full_name": cand["full_name"],
                "phone": cand["phone"],
                "email": cand["email"],
                "current_stage": cand["current_stage"],
                "branch_location": cand["branch_location"],
                "position_applied_for": cand["position_applied_for"],
                "already_exists": bool(conflict_reasons),
                "conflict_reason": "; ".join(conflict_reasons) if conflict_reasons else None,
                "missing_user_ids": missing_users,
                "expected_photo_path": photo_path,
                "expected_resume_file_name": resume_doc["file_name"] if resume_doc else None,
                "expected_resume_path": resume_doc["storage_path"] if resume_doc else None,
                "counts": {t: len(bundle[t]) for t in child_tables},
                "bundle": bundle,
            }
        )

    return {
        "detected_tables": sorted(sections.keys()),
        "candidates": preview_items,
    }


def _bump_candidate_id_sequence(db: Session, candidate_code: str) -> None:
    """Keep recruitment.candidate_id_seq >= restored NT-<num> without ever moving it backward."""
    match = re.fullmatch(r"NT-(\d+)", candidate_code.strip())
    if not match:
        return
    num = int(match.group(1))
    bind = db.get_bind()
    if bind is None or bind.dialect.name != "postgresql":
        return
    schema = settings.db_schema
    seq_name = f"{schema}.candidate_id_seq" if schema else "candidate_id_seq"
    seq_exists = db.scalar(text("SELECT to_regclass(:seq_name)"), {"seq_name": seq_name})
    if seq_exists is None:
        return
    db.execute(
        text(f"SELECT setval('{seq_name}', GREATEST((SELECT last_value FROM {seq_name}), :num), true)"),
        {"num": num},
    )


async def _read_photo_upload(file: UploadFile) -> tuple[bytes, str, str]:
    suffix = Path(file.filename or "photo.jpg").suffix.lower()
    content_type = (file.content_type or "").lower()
    if content_type in {"", "application/octet-stream"} and suffix in _PHOTO_EXTENSION_TO_CONTENT_TYPE:
        content_type = _PHOTO_EXTENSION_TO_CONTENT_TYPE[suffix]
    if content_type not in _PHOTO_CONTENT_TYPES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Photo must be JPEG, PNG, or WEBP.",
        )
    if suffix not in _PHOTO_EXTENSION_TO_CONTENT_TYPE:
        suffix = ".jpg" if content_type == "image/jpeg" else ".png" if content_type == "image/png" else ".webp"

    data = await file.read(settings.resume_max_bytes + 1)
    if not data:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Photo file is empty.")
    if len(data) > settings.resume_max_bytes:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail="Photo exceeds upload size limit.",
        )
    return data, content_type, suffix


async def _read_resume_upload(file: UploadFile) -> tuple[bytes, str, str, str]:
    ext = resume_extension(file.filename or "resume")
    filename = safe_filename(file.filename or "resume", ext)
    content_type = resolve_resume_content_type(file.content_type, ext)
    data = await file.read(settings.resume_max_bytes + 1)
    if not data:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Resume file is empty.")
    if len(data) > settings.resume_max_bytes:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail="Resume exceeds upload size limit.",
        )
    return data, content_type, ext, filename


def _resolve_target_storage_path(
    existing_path: str | None,
    *,
    candidate_uuid: str,
    prefix: str,
    extension: str,
) -> str:
    """Reuse original storage path when it is a safe relative path with matching extension."""
    if existing_path and existing_path.startswith(f"candidates/{candidate_uuid}/") and ".." not in existing_path:
        if Path(existing_path).suffix.lower() == extension.lower():
            return existing_path
    return f"candidates/{candidate_uuid}/{prefix}-{uuid4().hex}{extension}"


def _apply_user_id_map(
    bundle: dict[str, Any],
    *,
    user_id_map: dict[str, str | None] | None,
    fallback_user_id: UUID | None,
) -> tuple[dict[str, Any], list[str]]:
    """Return a copy of bundle with explicit admin-selected user ID remappings/unlinks applied."""
    if not user_id_map:
        return bundle, []

    normalized_map: dict[str, str | None] = {}
    for old_raw, new_raw in user_id_map.items():
        old_uuid = str(_req_uuid(old_raw, "user_id_map key"))
        if new_raw is None or (isinstance(new_raw, str) and not new_raw.strip()):
            normalized_map[old_uuid] = None
        else:
            normalized_map[old_uuid] = str(_req_uuid(new_raw, f"user_id_map[{old_uuid}]"))

    out = {
        **bundle,
        "candidate": dict(bundle["candidate"]),
        "candidate_profiles": [dict(p) for p in bundle.get("candidate_profiles", [])],
        "documents": [dict(d) for d in bundle.get("documents", [])],
        "stage_history": [dict(sh) for sh in bundle.get("stage_history", [])],
        "evaluations": [dict(ev) for ev in bundle.get("evaluations", [])],
        "communications": [dict(c) for c in bundle.get("communications", [])],
        "activity_logs": [dict(a) for a in bundle.get("activity_logs", [])],
    }
    resolved_old_ids: set[str] = set()

    cand = out["candidate"]
    for key in (
        "assigned_hr_user_id",
        "assigned_manager_id",
        "assigned_gm_id",
        "technical_test_verified_by_user_id",
        "background_verification_completed_by_user_id",
    ):
        val = cand.get(key)
        if val and str(val) in normalized_map:
            cand[key] = normalized_map[str(val)]
            resolved_old_ids.add(str(val))

    for row in out["documents"]:
        val = row.get("uploaded_by_user_id")
        if val and str(val) in normalized_map:
            row["uploaded_by_user_id"] = normalized_map[str(val)]
            resolved_old_ids.add(str(val))

    for row in out["communications"]:
        val = row.get("created_by")
        if val and str(val) in normalized_map:
            row["created_by"] = normalized_map[str(val)]
            resolved_old_ids.add(str(val))

    for row in out["activity_logs"]:
        val = row.get("created_by_user_id")
        if val and str(val) in normalized_map:
            row["created_by_user_id"] = normalized_map[str(val)]
            resolved_old_ids.add(str(val))

    for row in out["stage_history"]:
        val = row.get("changed_by_user_id")
        if val and str(val) in normalized_map:
            mapped = normalized_map[str(val)]
            if mapped is None:
                if fallback_user_id is None:
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail="stage_history requires mapping missing HR user IDs to an active user.",
                    )
                row["changed_by_user_id"] = str(fallback_user_id)
            else:
                row["changed_by_user_id"] = mapped
            resolved_old_ids.add(str(val))

    return out, sorted(resolved_old_ids)


async def restore_single_candidate(
    db: Session,
    *,
    bundle: dict[str, Any],
    photo: UploadFile | None = None,
    resume: UploadFile | None = None,
    actor_user_id: UUID | None = None,
    user_id_map: dict[str, str | None] | None = None,
) -> dict[str, Any]:
    """Atomically restore one candidate bundle and upload any attached photo/resume."""
    if not isinstance(bundle, dict) or "candidate" not in bundle:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid candidate bundle payload.")

    bundle, resolved_missing_users = _apply_user_id_map(
        bundle,
        user_id_map=user_id_map,
        fallback_user_id=actor_user_id,
    )

    cand_data = dict(bundle["candidate"])
    cand_uuid = _req_uuid(cand_data.get("id"), "candidate.id")
    cand_code = _req_str(cand_data.get("candidate_id"), "candidate.candidate_id")

    # Pre-flight conflict checks (never overwrite an active candidate).
    existing = db.scalar(
        select(Candidate).where(
            (Candidate.id == cand_uuid) | (Candidate.candidate_id == cand_code)
        )
    )
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Candidate {cand_code} ({cand_uuid}) already exists in database.",
        )
    if cand_data.get("pre_form_token"):
        token_clash = db.scalar(
            select(Candidate.id).where(Candidate.pre_form_token == cand_data["pre_form_token"])
        )
        if token_clash is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"pre_form_token for {cand_code} already exists in database.",
            )

    dup_ref = _opt_uuid(cand_data.get("duplicate_of_candidate_id"), "duplicate_of_candidate_id")
    if dup_ref is not None and db.scalar(select(Candidate.id).where(Candidate.id == dup_ref)) is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Referenced duplicate_of_candidate_id {dup_ref} does not exist.",
        )

    referenced_users = _collect_user_ids(bundle)
    if referenced_users:
        found_users = set(db.scalars(select(User.id).where(User.id.in_(list(referenced_users)))).all())
        missing_users = sorted(str(u) for u in referenced_users if u not in found_users)
        if missing_users:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Referenced HR user ID(s) do not exist in users table: {', '.join(missing_users)}",
            )

    # Read & validate upload bytes BEFORE touching Storage or DB.
    photo_payload: tuple[bytes, str, str] | None = await _read_photo_upload(photo) if photo and photo.filename else None
    resume_payload: tuple[bytes, str, str, str] | None = (
        await _read_resume_upload(resume) if resume and resume.filename else None
    )

    docs_data = [dict(d) for d in bundle.get("documents", [])]
    profiles_data = [dict(p) for p in bundle.get("candidate_profiles", [])]

    uploaded_paths: list[str] = []
    try:
        if photo_payload is not None:
            p_bytes, p_ct, p_ext = photo_payload
            existing_photo_path = next((p.get("photo_url") for p in profiles_data if p.get("photo_url")), None)
            target_photo_path = _resolve_target_storage_path(
                existing_photo_path,
                candidate_uuid=str(cand_uuid),
                prefix="photo",
                extension=p_ext,
            )
            storage.upload_object(target_photo_path, p_bytes, p_ct, upsert=True)
            uploaded_paths.append(target_photo_path)
            if profiles_data:
                profiles_data[0]["photo_url"] = target_photo_path
            else:
                profiles_data.append(
                    {
                        "id": str(uuid4()),
                        "candidate_id": str(cand_uuid),
                        "version": 1,
                        "photo_url": target_photo_path,
                        "created_at": cand_data["created_at"],
                        "updated_at": cand_data["updated_at"],
                    }
                )

        if resume_payload is not None:
            r_bytes, r_ct, r_ext, r_filename = resume_payload
            resume_doc = next((d for d in docs_data if d.get("doc_type") == DocumentType.RESUME.value), None)
            target_resume_path = _resolve_target_storage_path(
                resume_doc.get("storage_path") if resume_doc else None,
                candidate_uuid=str(cand_uuid),
                prefix="resume",
                extension=r_ext,
            )
            storage.upload_object(target_resume_path, r_bytes, r_ct, upsert=True)
            uploaded_paths.append(target_resume_path)
            if resume_doc is not None:
                resume_doc["storage_path"] = target_resume_path
                resume_doc["file_size_bytes"] = len(r_bytes)
                resume_doc["content_type"] = r_ct
                resume_doc["file_name"] = r_filename
            else:
                docs_data.append(
                    {
                        "id": str(uuid4()),
                        "candidate_id": str(cand_uuid),
                        "doc_type": DocumentType.RESUME.value,
                        "file_name": r_filename,
                        "content_type": r_ct,
                        "storage_path": target_resume_path,
                        "file_size_bytes": len(r_bytes),
                        "uploaded_by_user_id": str(actor_user_id) if actor_user_id else None,
                        "created_at": cand_data["created_at"],
                    }
                )

        candidate_obj = Candidate(
            id=cand_uuid,
            candidate_id=cand_code,
            full_name=cand_data["full_name"],
            phone=cand_data["phone"],
            email=cand_data.get("email"),
            current_stage=PipelineStage(cand_data["current_stage"]),
            branch_location=cand_data.get("branch_location"),
            is_duplicate_flagged=bool(cand_data.get("is_duplicate_flagged", False)),
            duplicate_of_candidate_id=dup_ref,
            assigned_hr_user_id=_opt_uuid(cand_data.get("assigned_hr_user_id"), "assigned_hr_user_id"),
            applied_at=_req_dt(cand_data.get("applied_at"), "applied_at"),
            created_at=_req_dt(cand_data.get("created_at"), "created_at"),
            updated_at=_req_dt(cand_data.get("updated_at"), "updated_at"),
            pre_form_token=cand_data.get("pre_form_token"),
            pre_form_status=FormStatus(cand_data["pre_form_status"]),
            pre_form_sent_at=_opt_dt(cand_data.get("pre_form_sent_at"), "pre_form_sent_at"),
            pre_form_submitted_at=_opt_dt(cand_data.get("pre_form_submitted_at"), "pre_form_submitted_at"),
            source=cand_data.get("source") or "Unknown",
            source_reference=cand_data.get("source_reference"),
            assigned_manager_id=_opt_uuid(cand_data.get("assigned_manager_id"), "assigned_manager_id"),
            assigned_gm_id=_opt_uuid(cand_data.get("assigned_gm_id"), "assigned_gm_id"),
            is_head_office_hire=bool(cand_data.get("is_head_office_hire", False)),
            interviewer_assignments=cand_data.get("interviewer_assignments"),
            department=cand_data.get("department"),
            visit_branch=cand_data.get("visit_branch"),
            visit_date=_opt_dt(cand_data.get("visit_date"), "visit_date"),
            visit_time=cand_data.get("visit_time"),
            visit_maps_link=cand_data.get("visit_maps_link"),
            visit_instructions=cand_data.get("visit_instructions"),
            offer_status=cand_data.get("offer_status"),
            salary_data=cand_data.get("salary_data"),
            experience=cand_data.get("experience") or "Fresher",
            position_applied_for=cand_data.get("position_applied_for") or "Unknown",
            pre_form_expires_at=_opt_dt(cand_data.get("pre_form_expires_at"), "pre_form_expires_at"),
            pre_form_token_purpose=cand_data.get("pre_form_token_purpose"),
            pre_form_token_revoked=bool(cand_data.get("pre_form_token_revoked", False)),
            opening_type=cand_data.get("opening_type"),
            technical_test_verified=bool(cand_data.get("technical_test_verified", False)),
            technical_test_verified_at=_opt_dt(cand_data.get("technical_test_verified_at"), "technical_test_verified_at"),
            technical_test_verified_by_user_id=_opt_uuid(
                cand_data.get("technical_test_verified_by_user_id"), "technical_test_verified_by_user_id"
            ),
            background_verification_completed=bool(cand_data.get("background_verification_completed", False)),
            background_verification_completed_at=_opt_dt(
                cand_data.get("background_verification_completed_at"), "background_verification_completed_at"
            ),
            background_verification_completed_by_user_id=_opt_uuid(
                cand_data.get("background_verification_completed_by_user_id"),
                "background_verification_completed_by_user_id",
            ),
            brand=cand_data.get("brand"),
        )
        db.add(candidate_obj)
        db.flush()

        for p in profiles_data:
            db.add(
                CandidateProfile(
                    id=_req_uuid(p.get("id"), "candidate_profiles.id"),
                    candidate_id=cand_uuid,
                    version=int(p.get("version", 1)),
                    current_location=p.get("current_location"),
                    experience_level=p.get("experience_level"),
                    total_experience=p.get("total_experience"),
                    current_company=p.get("current_company"),
                    expected_salary=p.get("expected_salary"),
                    joining_date=p.get("joining_date"),
                    email=p.get("email"),
                    resume_url=p.get("resume_url"),
                    photo_url=p.get("photo_url"),
                    raw_data=p.get("raw_data"),
                    created_at=_req_dt(p.get("created_at"), "candidate_profiles.created_at"),
                    updated_at=_req_dt(p.get("updated_at"), "candidate_profiles.updated_at"),
                )
            )

        for d in docs_data:
            db.add(
                Document(
                    id=_req_uuid(d.get("id"), "documents.id"),
                    candidate_id=cand_uuid,
                    doc_type=DocumentType(d["doc_type"]),
                    file_name=d["file_name"],
                    content_type=d["content_type"],
                    storage_path=d["storage_path"],
                    file_size_bytes=int(d["file_size_bytes"]),
                    uploaded_by_user_id=_opt_uuid(d.get("uploaded_by_user_id"), "documents.uploaded_by_user_id"),
                    created_at=_req_dt(d.get("created_at"), "documents.created_at"),
                )
            )

        for sh in bundle.get("stage_history", []):
            db.add(
                StageHistory(
                    id=_req_uuid(sh.get("id"), "stage_history.id"),
                    candidate_id=cand_uuid,
                    from_stage=PipelineStage(sh["from_stage"]) if sh.get("from_stage") else None,
                    to_stage=PipelineStage(sh["to_stage"]),
                    changed_by_user_id=_req_uuid(sh.get("changed_by_user_id"), "stage_history.changed_by_user_id"),
                    reason=sh.get("reason"),
                    created_at=_req_dt(sh.get("created_at"), "stage_history.created_at"),
                )
            )

        for ev in bundle.get("evaluations", []):
            db.add(
                Evaluation(
                    id=_req_uuid(ev.get("id"), "evaluations.id"),
                    candidate_id=cand_uuid,
                    type=EvaluationType(ev["type"]),
                    status=InterviewStatus(ev["status"]),
                    interview_mode=InterviewMode(ev["interview_mode"]) if ev.get("interview_mode") else None,
                    scheduled_time=_opt_dt(ev.get("scheduled_time"), "evaluations.scheduled_time"),
                    location_or_link=ev.get("location_or_link"),
                    verdict=EvaluationVerdict(ev["verdict"]) if ev.get("verdict") else None,
                    remarks=ev.get("remarks"),
                    scores=ev.get("scores"),
                    created_at=_req_dt(ev.get("created_at"), "evaluations.created_at"),
                    updated_at=_req_dt(ev.get("updated_at"), "evaluations.updated_at"),
                    candidate_response=ev.get("candidate_response"),
                )
            )

        for comm in bundle.get("communications", []):
            db.add(
                Communication(
                    id=_req_uuid(comm.get("id"), "communications.id"),
                    candidate_id=cand_uuid,
                    type=CommunicationType(comm["type"]),
                    direction=CommunicationDirection(comm["direction"]),
                    status=CommunicationStatus(comm["status"]),
                    subject=comm.get("subject"),
                    content_preview=comm["content_preview"],
                    external_message_id=comm.get("external_message_id"),
                    created_by=_opt_uuid(comm.get("created_by"), "communications.created_by"),
                    created_at=_req_dt(comm.get("created_at"), "communications.created_at"),
                )
            )

        for act in bundle.get("activity_logs", []):
            db.add(
                ActivityLog(
                    id=_req_uuid(act.get("id"), "activity_logs.id"),
                    candidate_id=cand_uuid,
                    activity_type=ActivityType(act["activity_type"]),
                    description=act["description"],
                    created_by_user_id=_opt_uuid(act.get("created_by_user_id"), "activity_logs.created_by_user_id"),
                    created_at=_req_dt(act.get("created_at"), "activity_logs.created_at"),
                    title=act["title"],
                )
            )

        if resolved_missing_users:
            db.add(
                ActivityLog(
                    id=uuid4(),
                    candidate_id=cand_uuid,
                    activity_type=ActivityType.SYSTEM,
                    title="Candidate record restored",
                    description=(
                        "Restored by Admin; missing HR user reference(s) resolved cleanly: "
                        + ", ".join(resolved_missing_users)
                    ),
                    created_by_user_id=actor_user_id,
                )
            )

        _bump_candidate_id_sequence(db, cand_code)
        db.commit()
    except HTTPException:
        db.rollback()
        if uploaded_paths:
            storage.delete_objects(uploaded_paths)
        raise
    except IntegrityError as exc:
        db.rollback()
        if uploaded_paths:
            storage.delete_objects(uploaded_paths)
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Database constraint error restoring {cand_code}: {exc.orig}",
        ) from exc
    except Exception as exc:
        db.rollback()
        if uploaded_paths:
            storage.delete_objects(uploaded_paths)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to restore {cand_code}: {exc}",
        ) from exc

    return {
        "status": "restored",
        "id": str(cand_uuid),
        "candidate_id": cand_code,
        "full_name": cand_data["full_name"],
        "uploaded_files": len(uploaded_paths),
        "counts": {
            "candidate_profiles": len(profiles_data),
            "documents": len(docs_data),
            "stage_history": len(bundle.get("stage_history", [])),
            "evaluations": len(bundle.get("evaluations", [])),
            "communications": len(bundle.get("communications", [])),
            "activity_logs": len(bundle.get("activity_logs", [])),
        },
    }
