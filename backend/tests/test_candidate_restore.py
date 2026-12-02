"""Tests for temporary admin-only candidate recovery parser and atomic restore."""

from __future__ import annotations

import asyncio
import io
import json
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
from uuid import UUID, uuid4

import pytest
from fastapi import HTTPException, UploadFile
from fastapi.testclient import TestClient
from sqlalchemy.exc import IntegrityError

from app.core.database import get_db
from app.core.deps import get_current_active_user
from app.main import app
from app.models.enums import UserRole
from app.models.user import User
from app.services.candidate_restore import (
    parse_and_preview_restore,
    restore_single_candidate,
    split_concatenated_csv,
)

SAMPLE_COMBINED_CSV = '''id,candidate_id,full_name,phone,email,current_stage,branch_location,is_duplicate_flagged,duplicate_of_candidate_id,assigned_hr_user_id,applied_at,created_at,updated_at,pre_form_token,pre_form_status,pre_form_sent_at,pre_form_submitted_at,source,source_reference,assigned_manager_id,assigned_gm_id,is_head_office_hire,interviewer_assignments,department,visit_branch,visit_date,visit_time,visit_maps_link,visit_instructions,offer_status,salary_data,experience,position_applied_for,pre_form_expires_at,pre_form_token_purpose,pre_form_token_revoked,opening_type,technical_test_verified,technical_test_verified_at,technical_test_verified_by_user_id,background_verification_completed,background_verification_completed_at,background_verification_completed_by_user_id,brand
e1b80946-08dd-40e9-851f-ffa5f5220a81,NT-779,MIDHUN KRISHNA M,8590640184,midhunkrishna248@gmail.com,HO_INTERVIEW_INTIMATION,Cochin,false,null,2cb9ac3f-4b76-4753-97a5-3b4744da70a7,2026-11-11 08:04:49.576929+00,2026-11-11 08:04:49.576929+00,2026-11-14 11:22:42.647796+00,-TmNqVqfWqp8LSMhXcghRJpkLdUuN9HXICNYJ4lrb6A,SUBMITTED,null,2026-11-11 17:21:54.197501+00,Agency,null,null,null,false,null,Service,Nippon kalamassery,2026-11-11 18:30:00+00,9:15 AM,https://share.google/XRzN51dEKd1hn6zct,"Meeting Point – Floor 3rd – Sales Training Room / HR Department
Touch Point 1 – Sreehari (HRD) 8606986060",null,null,Fresher,Service Advisor Trainee,2026-11-14 08:05:43.385312+00,PRE_FORM,false,New opening,true,2026-11-14 11:22:02.153237+00,2cb9ac3f-4b76-4753-97a5-3b4744da70a7,true,2026-11-14 11:22:11.113883+00,2cb9ac3f-4b76-4753-97a5-3b4744da70a7,nullid,candidate_id,from_stage,to_stage,changed_by_user_id,reason,created_at
c9e08c95-2b97-4c21-bfed-607c42a41e93,e1b80946-08dd-40e9-851f-ffa5f5220a81,CALL_LETTER,HO_INTERVIEW_INTIMATION,2cb9ac3f-4b76-4753-97a5-3b4744da70a7,Application transferred to Head Office for interview intimation.,2026-11-14 11:22:42.647796+00id,candidate_id,type,status,interview_mode,scheduled_time,location_or_link,verdict,remarks,scores,created_at,updated_at,candidate_response
750bb99f-7bc2-4f3b-99c6-7b575a562749,e1b80946-08dd-40e9-851f-ffa5f5220a81,TECHNICAL_TEST,EVALUATED,null,null,null,PASS,null,"{""percentage"":80,""total_questions"":15}",2026-11-12 08:02:14.400508+00,2026-11-13 06:14:31.580765+00,nullid,candidate_id,doc_type,file_name,content_type,storage_path,file_size_bytes,uploaded_by_user_id,created_at
1fb9cb47-9803-4451-90c3-062a037bb115,e1b80946-08dd-40e9-851f-ffa5f5220a81,RESUME,MIDHUN_KRISHNA_M_FlowCV_Resume_2026-10-27 (1).pdf,application/pdf,candidates/e1b80946-08dd-40e9-851f-ffa5f5220a81/resume-01a79c849a2f4ff9a48301013c0efda9.pdf,63248,null,2026-11-11 17:21:52.359122+00id,candidate_id,type,direction,status,subject,content_preview,external_message_id,created_by,created_at
8890d944-6a8d-4568-89dd-db75efe6c10a,e1b80946-08dd-40e9-851f-ffa5f5220a81,EMAIL,OUTGOING,SENT,Update Regarding Interview – Nippon Toyota,"Dear MIDHUN KRISHNA M,

Your Nippon Toyota application has been forwarded.",null,2cb9ac3f-4b76-4753-97a5-3b4744da70a7,2026-11-14 11:22:42.647796+00id,candidate_id,activity_type,description,created_by_user_id,created_at,title
0267c7a5-38e7-4813-bb08-218cf1259a8c,e1b80946-08dd-40e9-851f-ffa5f5220a81,FORM,Candidate scored 80% (12/15). System auto-assigned PASS verdict.,null,2026-11-13 06:14:31.580765+00,Technical Test Auto-Evaluatedid,candidate_id,version,current_location,experience_level,total_experience,current_company,expected_salary,joining_date,email,resume_url,created_at,updated_at,raw_data,photo_url
708fd457-d86f-4284-9a23-d4de7aa1beac,e1b80946-08dd-40e9-851f-ffa5f5220a81,1,"Pathanamthitta ",Fresher,Fresher,null,20000,2026-12-01,midhunkrishna248@gmail.com,null,2026-11-11 08:05:46.450954+00,2026-11-14 11:22:42.647796+00,"{""age"":""21"",""fullName"":""MIDHUN KRISHNA M""}",candidates/e1b80946-08dd-40e9-851f-ffa5f5220a81/photo-2869d06a107d4da6a679319761ffad34.jpg'''


def _mock_preview_db(*, existing_uuids=None, existing_users=None):
    db = MagicMock()
    existing_uuids = existing_uuids or []
    existing_users = existing_users or [UUID("2cb9ac3f-4b76-4753-97a5-3b4744da70a7")]
    db.scalars.return_value.all.side_effect = [existing_uuids, existing_users]
    db.execute.return_value.all.side_effect = [[], []]
    return db


def test_split_concatenated_csv_handles_glued_headers_and_multiline_fields():
    sections = split_concatenated_csv(SAMPLE_COMBINED_CSV)
    assert set(sections.keys()) == {
        "candidates",
        "stage_history",
        "evaluations",
        "documents",
        "communications",
        "activity_logs",
        "candidate_profiles",
    }
    assert sections["candidates"].endswith("2cb9ac3f-4b76-4753-97a5-3b4744da70a7,null")
    assert sections["stage_history"].startswith("id,candidate_id,from_stage,to_stage,")
    assert sections["candidate_profiles"].endswith("photo-2869d06a107d4da6a679319761ffad34.jpg")


def test_parse_and_preview_restore_builds_validated_bundle():
    db = _mock_preview_db()
    preview = parse_and_preview_restore(db, raw_csv_text=SAMPLE_COMBINED_CSV)

    assert len(preview["candidates"]) == 1
    item = preview["candidates"][0]
    assert item["candidate_id"] == "NT-779"
    assert item["full_name"] == "MIDHUN KRISHNA M"
    assert item["already_exists"] is False
    assert item["missing_user_ids"] == []
    assert item["expected_photo_path"] == "candidates/e1b80946-08dd-40e9-851f-ffa5f5220a81/photo-2869d06a107d4da6a679319761ffad34.jpg"
    assert item["expected_resume_file_name"] == "MIDHUN_KRISHNA_M_FlowCV_Resume_2026-10-27 (1).pdf"
    assert item["counts"] == {
        "stage_history": 1,
        "evaluations": 1,
        "documents": 1,
        "communications": 1,
        "activity_logs": 1,
        "candidate_profiles": 1,
    }
    assert item["bundle"]["evaluations"][0]["scores"] == {"percentage": 80, "total_questions": 15}


def test_restore_single_candidate_uploads_files_and_commits():
    preview_db = _mock_preview_db()
    bundle = parse_and_preview_restore(preview_db, raw_csv_text=SAMPLE_COMBINED_CSV)["candidates"][0]["bundle"]

    db = MagicMock()
    db.scalar.side_effect = [None, None]
    db.scalars.return_value.all.return_value = [UUID("2cb9ac3f-4b76-4753-97a5-3b4744da70a7")]
    db.get_bind.return_value = SimpleNamespace(dialect=SimpleNamespace(name="sqlite"))

    photo = UploadFile(filename="midhun.jpg", file=io.BytesIO(b"jpeg-bytes"), headers={"content-type": "image/jpeg"})
    resume = UploadFile(filename="midhun.pdf", file=io.BytesIO(b"%PDF-1.4"), headers={"content-type": "application/pdf"})

    with patch("app.services.candidate_restore.storage.upload_object") as upload_mock:
        result = asyncio.run(
            restore_single_candidate(db, bundle=bundle, photo=photo, resume=resume)
        )

    assert result["status"] == "restored"
    assert result["candidate_id"] == "NT-779"
    assert result["uploaded_files"] == 2
    assert upload_mock.call_count == 2
    assert upload_mock.call_args_list[0].args[0] == (
        "candidates/e1b80946-08dd-40e9-851f-ffa5f5220a81/photo-2869d06a107d4da6a679319761ffad34.jpg"
    )
    assert upload_mock.call_args_list[1].args[0] == (
        "candidates/e1b80946-08dd-40e9-851f-ffa5f5220a81/resume-01a79c849a2f4ff9a48301013c0efda9.pdf"
    )
    assert db.commit.called


def test_restore_single_candidate_rolls_back_and_cleans_storage_on_db_error():
    preview_db = _mock_preview_db()
    bundle = parse_and_preview_restore(preview_db, raw_csv_text=SAMPLE_COMBINED_CSV)["candidates"][0]["bundle"]

    db = MagicMock()
    db.scalar.side_effect = [None, None]
    db.scalars.return_value.all.return_value = [UUID("2cb9ac3f-4b76-4753-97a5-3b4744da70a7")]
    db.get_bind.return_value = SimpleNamespace(dialect=SimpleNamespace(name="sqlite"))
    db.commit.side_effect = IntegrityError("INSERT", {}, Exception("duplicate key"))

    photo = UploadFile(filename="midhun.jpg", file=io.BytesIO(b"jpeg-bytes"), headers={"content-type": "image/jpeg"})

    with (
        patch("app.services.candidate_restore.storage.upload_object"),
        patch("app.services.candidate_restore.storage.delete_objects") as cleanup_mock,
    ):
        with pytest.raises(HTTPException) as exc_info:
            asyncio.run(restore_single_candidate(db, bundle=bundle, photo=photo, resume=None))

    assert exc_info.value.status_code == 409
    assert db.rollback.called
    cleanup_mock.assert_called_once_with(
        ["candidates/e1b80946-08dd-40e9-851f-ffa5f5220a81/photo-2869d06a107d4da6a679319761ffad34.jpg"]
    )


def test_restore_endpoints_require_admin_role():
    client = TestClient(app)
    local_hr = User(
        id=uuid4(),
        email="hr@nippon.test",
        hashed_password="x",
        full_name="HR",
        role=UserRole.LOCAL_HR,
        branch_location="Cochin",
        is_active=True,
    )
    app.dependency_overrides[get_current_active_user] = lambda: local_hr
    app.dependency_overrides[get_db] = lambda: MagicMock()
    try:
        res_preview = client.post("/api/v1/admin/restore-candidates/preview", json={"raw_csv_text": "x"})
        assert res_preview.status_code == 403

        res_commit = client.post(
            "/api/v1/admin/restore-candidates/commit-one",
            data={"bundle_json": json.dumps({"candidate": {}})},
        )
        assert res_commit.status_code == 403
    finally:
        app.dependency_overrides.clear()


def test_restore_single_candidate_unlinks_and_remaps_missing_hr_users():
    preview_db = _mock_preview_db()
    preview_db.scalars.return_value.all.side_effect = [[], []]
    preview = parse_and_preview_restore(preview_db, raw_csv_text=SAMPLE_COMBINED_CSV)
    bundle = preview["candidates"][0]["bundle"]
    missing_uid = "2cb9ac3f-4b76-4753-97a5-3b4744da70a7"
    assert preview["candidates"][0]["missing_user_ids"] == [missing_uid]

    admin_id = UUID("11111111-1111-1111-1111-111111111111")

    # 1. Unlinking sets nullable user FKs to None and uses actor_user_id only for NOT NULL stage_history
    db_unlink = MagicMock()
    db_unlink.scalar.side_effect = [None, None]
    db_unlink.scalars.return_value.all.return_value = [admin_id]
    db_unlink.get_bind.return_value = SimpleNamespace(dialect=SimpleNamespace(name="sqlite"))

    out_unlink = asyncio.run(
        restore_single_candidate(
            db_unlink,
            bundle=bundle,
            actor_user_id=admin_id,
            user_id_map={missing_uid: None},
        )
    )
    assert out_unlink["status"] == "restored"
    added_objs = [call.args[0] for call in db_unlink.add.call_args_list]
    cand_obj = next(o for o in added_objs if o.__class__.__name__ == "Candidate")
    sh_obj = next(o for o in added_objs if o.__class__.__name__ == "StageHistory")
    comm_obj = next(o for o in added_objs if o.__class__.__name__ == "Communication")
    assert cand_obj.assigned_hr_user_id is None
    assert comm_obj.created_by is None
    assert sh_obj.changed_by_user_id == admin_id
    assert any(getattr(o, "title", None) == "Candidate record restored" for o in added_objs)

    # 2. Mapping replaces missing UUID with a chosen active user UUID
    replacement_id = UUID("22222222-2222-2222-2222-222222222222")
    db_remap = MagicMock()
    db_remap.scalar.side_effect = [None, None]
    db_remap.scalars.return_value.all.return_value = [replacement_id]
    db_remap.get_bind.return_value = SimpleNamespace(dialect=SimpleNamespace(name="sqlite"))

    out_remap = asyncio.run(
        restore_single_candidate(
            db_remap,
            bundle=bundle,
            actor_user_id=admin_id,
            user_id_map={missing_uid: str(replacement_id)},
        )
    )
    assert out_remap["status"] == "restored"
    added_remap = [call.args[0] for call in db_remap.add.call_args_list]
    cand_remap = next(o for o in added_remap if o.__class__.__name__ == "Candidate")
    sh_remap = next(o for o in added_remap if o.__class__.__name__ == "StageHistory")
    assert cand_remap.assigned_hr_user_id == replacement_id
    assert sh_remap.changed_by_user_id == replacement_id
