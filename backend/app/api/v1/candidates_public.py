import asyncio
import json
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID, uuid4
from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, Request
from fastapi.exceptions import RequestValidationError
from pydantic import BaseModel, Field, ValidationError
from starlette.datastructures import UploadFile as StarletteUploadFile
from sqlalchemy.orm import Session
from app.core.database import get_db
from app.core.branding import normalize_brand
from app.core.config import settings
from app.core.public_token import (
    PURPOSE_APPLY,
    PURPOSE_PRE_FORM,
    candidate_by_public_token,
    log_public_change,
    pre_form_accepts_uploads,
    pre_form_fillable,
)
from app.models.candidate import Candidate
from app.models.candidate_profile import CandidateProfile
from app.models.enums import PipelineStage, UserRole, FormStatus, DocumentType
from app.models.document import Document
from app.models.user import User
from app.schemas.candidate import (
    CandidateCreate,
    PreFormApplicationData,
    PublicCandidateOut,
    PublicFullStatusOut,
    PublicUploadOut,
)

router = APIRouter(prefix="/candidates", tags=["candidates"])

from app.services.candidate_service import create_candidate
from app.services.document_service import (
    get_resume_document,
    resolve_resume_content_type,
    resume_extension,
    safe_filename,
    save_resume_for_candidate,
    save_photo_for_candidate,
    resume_candidate_ids,
)
from app.services import storage
from sqlalchemy import select


def _public_out(
    row: Candidate,
    db: Session,
    *,
    token: str | None = None,
    has_resume: bool | None = None,
) -> PublicCandidateOut:
    return PublicCandidateOut(
        full_name=row.full_name,
        phone=row.phone,
        email=row.email,
        source=row.source,
        brand=normalize_brand(row.brand),
        position_applied_for=row.position_applied_for,
        experience=row.experience,
        has_resume=has_resume if has_resume is not None else row.id in resume_candidate_ids(db, [row.id]),
        token=token,
    )


@router.post("/public-apply", response_model=PublicCandidateOut, status_code=201)
def public_apply(
    body: CandidateCreate,
    hr_id: UUID,
    db: Session = Depends(get_db),
):
    hr_user = db.get(User, hr_id)
    if not hr_user or hr_user.role != UserRole.LOCAL_HR:
        raise HTTPException(status_code=400, detail="Invalid HR recruiter ID.")
    
    body = body.model_copy(update={"assigned_hr_user_id": hr_id})
    row = create_candidate(db, body, hr_id, brand=hr_user.brand)
    return _public_out(row, db, token=row.pre_form_token)


@router.get("/public-basic/{token}", response_model=PublicCandidateOut)
def public_basic(
    token: str,
    db: Session = Depends(get_db),
):
    row = candidate_by_public_token(db, token, PURPOSE_APPLY)
    if row.current_stage != PipelineStage.SCREENING:
        raise HTTPException(status_code=400, detail="Candidate is not in basic phase.")
    return _public_out(row, db)


@router.post("/public-update-basic/{token}", response_model=PublicCandidateOut)
def public_update_basic(
    token: str,
    body: CandidateCreate,
    db: Session = Depends(get_db),
):
    row = candidate_by_public_token(db, token, PURPOSE_APPLY)
    if row.current_stage != PipelineStage.SCREENING:
        raise HTTPException(status_code=400, detail="Candidate basic details can only be updated in SCREENING stage.")
    
    row.full_name = body.full_name
    row.phone = body.phone
    row.email = body.email
    row.source = body.source
    row.experience = body.experience
    if body.position_applied_for:
        row.position_applied_for = body.position_applied_for
    if body.branch_location:
        row.branch_location = body.branch_location
    log_public_change(db, row, "Public basic details updated", "Candidate updated registration details via public form.")
    db.commit()
    db.refresh(row)
    return _public_out(row, db)


_UNSET_WHATSAPP_POSITIONS = {"", "unknown", "unknown position", "the applied"}


@router.get("/public-full-status/{token}", response_model=PublicFullStatusOut)
def public_full_status(
    token: str,
    db: Session = Depends(get_db),
):
    row = candidate_by_public_token(db, token, PURPOSE_PRE_FORM)
    if row.pre_form_status in (FormStatus.SENT, FormStatus.NOT_SENT):
        row.pre_form_status = FormStatus.VIEWED
        db.commit()
        db.refresh(row)
    pos = (
        row.position_applied_for
        if row.position_applied_for and row.position_applied_for.lower() not in _UNSET_WHATSAPP_POSITIONS
        else None
    )
    return PublicFullStatusOut(
        full_name=row.full_name,
        is_awaiting_full_fill=pre_form_fillable(row),
        pre_form_status=row.pre_form_status,
        pre_form_expires_at=row.pre_form_expires_at,
        position_applied_for=pos,
        branch_location=row.branch_location,
        brand=normalize_brand(row.brand),
    )


class PublicUploadUrlRequest(BaseModel):
    kind: str = Field(pattern="^(resume|photo)$")
    file_name: str = Field(min_length=1, max_length=255)
    content_type: str = Field(min_length=1, max_length=255)
    file_size: int = Field(gt=0)


class PublicUploadUrlOut(BaseModel):
    kind: str
    path: str
    file_name: str
    content_type: str
    signed_url: str


class PublicUploadConfirmRequest(BaseModel):
    kind: str = Field(pattern="^(resume|photo)$")
    path: str = Field(min_length=1, max_length=500)
    file_name: str = Field(min_length=1, max_length=255)
    content_type: str = Field(min_length=1, max_length=255)
    file_size: int = Field(gt=0)


class PublicUploadUrlsRequest(BaseModel):
    files: list[PublicUploadUrlRequest] = Field(min_length=1, max_length=2)


class PublicUploadUrlsOut(BaseModel):
    files: list[PublicUploadUrlOut]


class PublicUploadConfirmBatchRequest(BaseModel):
    files: list[PublicUploadConfirmRequest] = Field(min_length=1, max_length=2)


class PublicUploadConfirmBatchOut(BaseModel):
    status: str = "ok"


def _public_upload_metadata(
    row: Candidate,
    body: PublicUploadUrlRequest,
) -> tuple[str, str, str, str]:
    if body.file_size > settings.resume_max_bytes:
        raise HTTPException(status_code=413, detail="The selected file is too large.")

    if body.kind == "resume":
        extension = resume_extension(body.file_name)
        content_type = resolve_resume_content_type(body.content_type, extension)
        filename = safe_filename(body.file_name, extension)
        path = f"candidates/{row.id}/resume-{uuid4().hex}{extension}"
    else:
        content_type = body.content_type.lower()
        if content_type not in {"image/jpeg", "image/png", "image/webp"}:
            raise HTTPException(status_code=400, detail="Photo must be a JPEG, PNG, or WEBP image.")
        filename = safe_filename(body.file_name, Path(body.file_name).suffix.lower() or ".jpg")
        path = f"candidates/{row.id}/photo-{uuid4().hex}{Path(filename).suffix.lower()}"

    return path, filename, content_type, body.kind


@router.post("/public-upload-url/{token}", response_model=PublicUploadUrlOut)
def public_upload_url(
    token: str,
    body: PublicUploadUrlRequest,
    db: Session = Depends(get_db),
):
    row = candidate_by_public_token(db, token, PURPOSE_PRE_FORM)
    if not pre_form_fillable(row):
        raise HTTPException(status_code=400, detail="This form is not open for uploads.")
    path, filename, content_type, kind = _public_upload_metadata(row, body)

    signed = storage.create_signed_upload_url(path)
    return PublicUploadUrlOut(
        kind=kind,
        path=path,
        file_name=filename,
        content_type=content_type,
        signed_url=signed["signed_url"],
    )


@router.post("/public-upload-urls/{token}", response_model=PublicUploadUrlsOut)
async def public_upload_urls(
    token: str,
    body: PublicUploadUrlsRequest,
    db: Session = Depends(get_db),
):
    row = candidate_by_public_token(db, token, PURPOSE_PRE_FORM)
    if not pre_form_fillable(row):
        raise HTTPException(status_code=400, detail="This form is not open for uploads.")
    if len({item.kind for item in body.files}) != len(body.files):
        raise HTTPException(status_code=400, detail="Only one file per kind may be uploaded.")

    prepared = [_public_upload_metadata(row, item) for item in body.files]
    signed_urls = await asyncio.gather(*(
        asyncio.to_thread(storage.create_signed_upload_url, path)
        for path, _filename, _content_type, _kind in prepared
    ))
    return PublicUploadUrlsOut(
        files=[
            PublicUploadUrlOut(
                kind=kind,
                path=path,
                file_name=filename,
                content_type=content_type,
                signed_url=signed["signed_url"],
            )
            for (path, filename, content_type, kind), signed in zip(prepared, signed_urls)
        ]
    )


@router.post("/public-upload-confirm/{token}", response_model=PublicUploadOut)
def public_upload_confirm(
    token: str,
    body: PublicUploadConfirmRequest,
    db: Session = Depends(get_db),
):
    row = candidate_by_public_token(db, token, PURPOSE_PRE_FORM)
    if not pre_form_accepts_uploads(row):
        raise HTTPException(status_code=400, detail="This form is not open for uploads.")
    prefix = f"candidates/{row.id}/{body.kind}-"
    if not body.path.startswith(prefix):
        raise HTTPException(status_code=400, detail="Invalid upload path.")
    if body.file_size > settings.resume_max_bytes:
        raise HTTPException(status_code=413, detail="The selected file is too large.")
    if not storage.object_exists(body.path):
        raise HTTPException(status_code=400, detail="The file upload did not finish. Please retry.")

    if body.kind == "resume":
        extension = resume_extension(body.file_name)
        content_type = resolve_resume_content_type(body.content_type, extension)
        document = get_resume_document(db, row.id)
        if document is None:
            document = Document(
                candidate_id=row.id,
                doc_type=DocumentType.RESUME,
                file_name=safe_filename(body.file_name, extension),
                content_type=content_type,
                storage_path=body.path,
                file_size_bytes=body.file_size,
                uploaded_by_user_id=None,
            )
            db.add(document)
        else:
            document.file_name = safe_filename(body.file_name, extension)
            document.content_type = content_type
            document.storage_path = body.path
            document.file_size_bytes = body.file_size
        db.commit()
        return PublicUploadOut(status="ok", file_name=document.file_name)

    content_type = body.content_type.lower()
    if content_type not in {"image/jpeg", "image/png", "image/webp"}:
        raise HTTPException(status_code=400, detail="Photo must be a JPEG, PNG, or WEBP image.")
    profile = row.profile
    if profile is None:
        profile = CandidateProfile(candidate_id=row.id)
        row.profile = profile
        db.add(profile)
    profile.photo_url = body.path
    db.commit()
    return PublicUploadOut(status="ok", photo_url=body.path)


@router.post("/public-upload-confirms/{token}", response_model=PublicUploadConfirmBatchOut)
async def public_upload_confirm_batch(
    token: str,
    body: PublicUploadConfirmBatchRequest,
    db: Session = Depends(get_db),
):
    row = candidate_by_public_token(db, token, PURPOSE_PRE_FORM)
    if not pre_form_accepts_uploads(row):
        raise HTTPException(status_code=400, detail="This form is not open for uploads.")
    if len({item.kind for item in body.files}) != len(body.files):
        raise HTTPException(status_code=400, detail="Only one file per kind may be confirmed.")

    prefix = f"candidates/{row.id}/"
    for item in body.files:
        if not item.path.startswith(prefix) or not item.path.startswith(f"{prefix}{item.kind}-"):
            raise HTTPException(status_code=400, detail="Invalid upload path.")
        if item.file_size > settings.resume_max_bytes:
            raise HTTPException(status_code=413, detail="The selected file is too large.")
        if item.kind == "resume":
            resume_extension(item.file_name)
        elif item.content_type.lower() not in {"image/jpeg", "image/png", "image/webp"}:
            raise HTTPException(status_code=400, detail="Photo must be a JPEG, PNG, or WEBP image.")

    exists = await asyncio.gather(*(
        asyncio.to_thread(storage.object_exists, item.path)
        for item in body.files
    ))
    if not all(exists):
        raise HTTPException(status_code=400, detail="The file upload did not finish. Please retry.")

    old_storage_paths: list[str] = []
    for item in body.files:
        if item.kind == "resume":
            extension = resume_extension(item.file_name)
            content_type = resolve_resume_content_type(item.content_type, extension)
            document = get_resume_document(db, row.id)
            old_storage_path = document.storage_path if document else None
            if document is None:
                document = Document(
                    candidate_id=row.id,
                    doc_type=DocumentType.RESUME,
                    file_name=safe_filename(item.file_name, extension),
                    content_type=content_type,
                    storage_path=item.path,
                    file_size_bytes=item.file_size,
                    uploaded_by_user_id=None,
                )
                db.add(document)
            else:
                document.file_name = safe_filename(item.file_name, extension)
                document.content_type = content_type
                document.storage_path = item.path
                document.file_size_bytes = item.file_size
                document.uploaded_by_user_id = None
            if old_storage_path and old_storage_path != item.path:
                old_storage_paths.append(old_storage_path)
            continue

        profile = row.profile
        if profile is None:
            profile = CandidateProfile(candidate_id=row.id)
            row.profile = profile
            db.add(profile)
        if profile.photo_url and profile.photo_url != item.path and not profile.photo_url.startswith(("http://", "https://", "data:")):
            old_storage_paths.append(profile.photo_url)
        profile.photo_url = item.path

    db.commit()
    if old_storage_paths:
        storage.delete_objects(old_storage_paths)
    return PublicUploadConfirmBatchOut(status="ok")

@router.post("/public-apply-full/{token}", response_model=PublicCandidateOut)
async def public_apply_full(
    token: str,
    request: Request,
    db: Session = Depends(get_db),
):
    content_type = request.headers.get("content-type", "")
    resume_file: UploadFile | None = None
    photo_file: UploadFile | None = None
    
    if content_type.startswith("multipart/form-data"):
        form = await request.form()
        data_val = form.get("data")
        if not data_val or not isinstance(data_val, str):
            raise HTTPException(status_code=422, detail="Missing application data payload.")
        try:
            raw_payload = json.loads(data_val)
        except Exception:
            raise HTTPException(status_code=422, detail="Invalid JSON in application data.")
        try:
            body = PreFormApplicationData.model_validate(raw_payload)
        except ValidationError as exc:
            raise RequestValidationError(exc.errors()) from exc
        
        resume_val = form.get("resume")
        if isinstance(resume_val, StarletteUploadFile) and resume_val.filename:
            resume_file = resume_val

        photo_val = form.get("photo")
        if isinstance(photo_val, StarletteUploadFile) and photo_val.filename:
            photo_file = photo_val
    else:
        raw_payload = await request.json()
        try:
            body = PreFormApplicationData.model_validate(raw_payload)
        except ValidationError as exc:
            raise RequestValidationError(exc.errors()) from exc

    application_data = body.model_dump()
    row = candidate_by_public_token(db, token, PURPOSE_PRE_FORM)
    if not pre_form_fillable(row):
        raise HTTPException(status_code=400, detail="This form is not open for submission.")
    
    if resume_file:
        await save_resume_for_candidate(db, row, resume_file, uploaded_by_user_id=None)
    if photo_file:
        await save_photo_for_candidate(db, row, photo_file)

    profile = db.scalar(select(CandidateProfile).where(CandidateProfile.candidate_id == row.id)) or row.profile
    # The text form is never allowed to become SUBMITTED on its own. Public
    # clients upload the files first, but enforce the invariant here too so a
    # stale/alternate client cannot create a text-only application.
    resume_document = get_resume_document(db, row.id)
    if not resume_document or not getattr(profile, "photo_url", None):
        raise HTTPException(
            status_code=400,
            detail="Please upload both your resume and candidate photo before submitting.",
        )

    if not profile:
        profile = CandidateProfile(candidate_id=row.id)
        db.add(profile)
    
    if application_data.get("permDistrict"):
        profile.current_location = application_data["permDistrict"]
    
    profile.experience_level = "Experienced" if application_data.get("previousExperience") else "Fresher"
    
    if application_data.get("totalExperience"):
        profile.total_experience = application_data["totalExperience"]
    if application_data.get("prevCompanyName"):
        profile.current_company = application_data["prevCompanyName"]
    if application_data.get("expectedSalary"):
        profile.expected_salary = application_data["expectedSalary"]
    if application_data.get("expectedJoiningDate"):
        profile.joining_date = application_data["expectedJoiningDate"]

    name_val = str(application_data.get("nameAadhaar") or "").strip()
    if name_val:
        row.full_name = name_val

    if application_data.get("positionAppliedFor") and str(application_data["positionAppliedFor"]).lower() not in _UNSET_WHATSAPP_POSITIONS:
        row.position_applied_for = str(application_data["positionAppliedFor"]).strip()
    elif row.position_applied_for and row.position_applied_for.lower() not in _UNSET_WHATSAPP_POSITIONS:
        application_data["positionAppliedFor"] = row.position_applied_for

    email_val = (
        str(application_data.get("emailId") or application_data.get("email") or "").strip()
        or None
    )
    if email_val:
        row.email = email_val
        profile.email = email_val

    existing_raw = dict(profile.raw_data or {})
    whatsapp_invite = existing_raw.get("whatsapp_invite")
    profile.raw_data = {**existing_raw, **application_data}
    if whatsapp_invite:
        profile.raw_data["whatsapp_invite"] = whatsapp_invite
    
    row.pre_form_status = FormStatus.SUBMITTED
    row.pre_form_submitted_at = datetime.now(UTC)
    log_public_change(db, row, "Pre Form Submitted", "Candidate submitted the pre-interview form.")
    db.commit()
    return _public_out(row, db, token=token, has_resume=True)


@router.post("/public-resume/{token}", response_model=PublicUploadOut, status_code=201)
async def public_upload_resume(
    token: str,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
):
    row = candidate_by_public_token(db, token, PURPOSE_APPLY, PURPOSE_PRE_FORM)
    purpose = row.pre_form_token_purpose or PURPOSE_PRE_FORM
    if purpose == PURPOSE_APPLY:
        if row.current_stage not in (PipelineStage.SCREENING, PipelineStage.CALL_LETTER):
            raise HTTPException(status_code=400, detail="Resume upload is only allowed during screening.")
    elif not pre_form_accepts_uploads(row):
        raise HTTPException(status_code=400, detail="Resume upload is not available for this form link.")
    saved = await save_resume_for_candidate(db, row, file, uploaded_by_user_id=None)
    log_public_change(db, row, "Public resume uploaded", "Candidate uploaded a resume via public form.")
    db.commit()
    return PublicUploadOut(file_name=saved.file_name)

@router.post("/public-photo/{token}", response_model=PublicUploadOut, status_code=201)
async def public_upload_photo(
    token: str,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
):
    row = candidate_by_public_token(db, token, PURPOSE_PRE_FORM)
    if not pre_form_accepts_uploads(row):
        raise HTTPException(status_code=400, detail="Photo upload is not available for this form link.")
    saved = await save_photo_for_candidate(db, row, file)
    log_public_change(db, row, "Public photo uploaded", "Candidate uploaded a photo via public form.")
    db.commit()
    return PublicUploadOut(photo_url=saved.get("photo_url") or "")
