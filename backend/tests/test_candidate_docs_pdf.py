"""Tests for clean A4 PDF downloads of Candidate Summary Sheet (CSS) and Application Form."""

import base64
from datetime import datetime, timezone
import io
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient
from PIL import Image

from app.core.database import get_db
from app.core.deps import get_current_active_user
from app.main import app
from app.models.candidate import Candidate
from app.models.candidate_profile import CandidateProfile
from app.models.enums import (
    EvaluationType,
    EvaluationVerdict,
    FormStatus,
    InterviewMode,
    InterviewStatus,
    PipelineStage,
    UserRole,
)
from app.models.evaluation import Evaluation
from app.models.user import User

client = TestClient(app)


def _tiny_png_data_url() -> str:
    img = Image.new("RGB", (20, 24), color=(220, 38, 38))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode("ascii")


def _user(role: UserRole, branch: str | None = None, brand: str = "NIPPON_TOYOTA") -> User:
    return User(
        id=uuid4(),
        email=f"{role.value.lower()}@nippontoyota.com",
        hashed_password="x",
        full_name=f"User {role.value}",
        role=role,
        branch_location=branch,
        brand=brand,
        is_active=True,
    )


def _candidate(
    *,
    stage: PipelineStage = PipelineStage.CSS,
    is_fresher: bool = False,
    brand: str = "NIPPON_TOYOTA",
    approver_status: str | None = None,
) -> tuple[Candidate, list[Evaluation]]:
    now = datetime.now(timezone.utc)
    cand_id = uuid4()
    raw = {
        "dateOfBirth": "1996-05-12",
        "age": "30",
        "gender": "Male",
        "maritalStatus": "Single",
        "permHouseName": "Rose Villa",
        "permPostOffice": "Aluva",
        "permLandmark": "Near Metro Station",
        "permDistrict": "Ernakulam",
        "permPinCode": "683101",
        "sameAsPermanent": True,
        "compWord": True,
        "compExcel": True,
        "softwareCerts": "SAP DMS",
        "hasValidDrivingLicense": True,
        "drive2Wheeler": True,
        "drive4Wheeler": True,
        "class10School": "St Pauls HS",
        "class10Board": "CBSE",
        "class10Percentage": "88",
        "class12School": "Sacred Heart",
        "class12Stream": "Science",
        "class12Percentage": "84",
        "gradCollege": "CUSAT",
        "gradCourse": "B.Tech",
        "gradStream": "Mechanical",
        "gradPercentage": "79",
        "fatherName": "Joy Mathew",
        "fatherOccupation": "Business",
        "previousExperience": not is_fresher,
        "isFresher": is_fresher,
        "totalExperience": "Fresher" if is_fresher else "4 Years",
        "relevantExperience": "" if is_fresher else "3 Years",
        "expectedSalary": "28000",
        "previousJobs": [] if is_fresher else [
            {
                "company": "Auto Care Cochin",
                "position": "Service Advisor",
                "reporting": "Ramesh Kumar",
                "fromDate": "2022-01-01",
                "toDate": "2025-12-31",
                "salary": "22000",
                "reason": "Career growth in dealer network",
            }
        ],
        "emergency1Relation": "Father",
        "emergency1Name": "Joy Mathew",
        "emergency1Address": "Aluva",
        "emergency1Contact": "9876500000",
        "declarationPlace": "Kalamassery",
        "declarationDate": "2026-12-20",
        "declarationName": "Eldhose Joy",
        "approver_review": {"status": approver_status} if approver_status else None,
    }
    profile = CandidateProfile(
        id=uuid4(),
        candidate_id=cand_id,
        version=1,
        photo_url=_tiny_png_data_url(),
        raw_data={k: v for k, v in raw.items() if v is not None},
        created_at=now,
        updated_at=now,
    )
    cand = Candidate(
        id=cand_id,
        candidate_id="NT-2026-404",
        full_name="Eldhose Joy",
        phone="9876543210",
        email="eldhose@example.com",
        source="WALK_IN",
        position_applied_for="Service Advisor",
        experience="Fresher" if is_fresher else "4 Years",
        department="Service",
        brand=brand,
        opening_type="New opening",
        branch_location="Thrissur",
        current_stage=stage,
        pre_form_status=FormStatus.SUBMITTED,
        is_duplicate_flagged=False,
        salary_data={"incentive": 2500, "others": 1500, "Gross Salary": 32000},
        applied_at=now,
        created_at=now,
        updated_at=now,
    )
    cand.profile = profile
    evals = [
        Evaluation(
            id=uuid4(),
            candidate_id=cand_id,
            type=EvaluationType.BRANCH_HR,
            status=InterviewStatus.EVALUATED,
            interview_mode=InterviewMode.PHYSICAL,
            scheduled_time=now,
            verdict=EvaluationVerdict.SELECTED,
            remarks="Strong customer communication skills and dealership awareness.",
            scores={"interviewer_name": "Arun HR", "attitude": 3, "communication": 3, "knowledge": 2, "total_score": 8},
            created_at=now,
            updated_at=now,
        ),
        Evaluation(
            id=uuid4(),
            candidate_id=cand_id,
            type=EvaluationType.TECHNICAL_TEST,
            status=InterviewStatus.EVALUATED,
            verdict=EvaluationVerdict.SELECTED,
            scores={"percentage": 85},
            created_at=now,
            updated_at=now,
        ),
    ]
    return cand, evals


class _FakeSession:
    def __init__(self, cand: Candidate | None, evals: list[Evaluation]):
        self.cand = cand
        self.evals = evals

    def scalar(self, _stmt):
        return self.cand

    def scalars(self, _stmt):
        evals = self.evals

        class _R:
            def all(self):
                return evals

        return _R()


def test_ho_hr_can_download_clean_css_and_application_pdfs():
    ho_hr = _user(UserRole.HO_HR)
    for is_fresher, brand in ((False, "NIPPON_TOYOTA"), (True, "RIVER")):
        cand, evals = _candidate(is_fresher=is_fresher, brand=brand)
        db = _FakeSession(cand, evals)
        app.dependency_overrides[get_current_active_user] = lambda: ho_hr
        app.dependency_overrides[get_db] = lambda: db
        try:
            css_res = client.get(f"/api/v1/pdf/candidates/{cand.id}/css")
            assert css_res.status_code == 200
            assert css_res.headers["content-type"] == "application/pdf"
            assert "attachment" in css_res.headers["content-disposition"]
            assert css_res.content.startswith(b"%PDF-")
            assert len(css_res.content) > 2000

            app_res = client.get(f"/api/v1/pdf/candidates/{cand.id}/application")
            assert app_res.status_code == 200
            assert app_res.headers["content-type"] == "application/pdf"
            assert "attachment" in app_res.headers["content-disposition"]
            assert app_res.content.startswith(b"%PDF-")
            assert len(app_res.content) > 2000
        finally:
            app.dependency_overrides.clear()


def test_local_hr_can_download_branch_application_but_not_css():
    branch_hr = _user(UserRole.LOCAL_HR, branch="Thrissur")
    cand, evals = _candidate(stage=PipelineStage.APPLICATION)
    db = _FakeSession(cand, evals)
    app.dependency_overrides[get_current_active_user] = lambda: branch_hr
    app.dependency_overrides[get_db] = lambda: db
    try:
        app_res = client.get(f"/api/v1/pdf/candidates/{cand.id}/application")
        assert app_res.status_code == 200
        assert app_res.content.startswith(b"%PDF-")

        css_res = client.get(f"/api/v1/pdf/candidates/{cand.id}/css")
        assert css_res.status_code == 403
    finally:
        app.dependency_overrides.clear()


def test_approver_pdf_access_and_salary_sheet_masking():
    jerry = _user(UserRole.APPROVER)
    unsent_cand, evals = _candidate(stage=PipelineStage.CSS, approver_status=None)
    db_unsent = _FakeSession(unsent_cand, evals)
    app.dependency_overrides[get_current_active_user] = lambda: jerry
    app.dependency_overrides[get_db] = lambda: db_unsent
    try:
        assert client.get(f"/api/v1/pdf/candidates/{unsent_cand.id}/css").status_code == 403
        assert client.get(f"/api/v1/pdf/candidates/{unsent_cand.id}/application").status_code == 403
    finally:
        app.dependency_overrides.clear()

    sent_cand, evals = _candidate(stage=PipelineStage.CSS, approver_status="PENDING")
    db_sent = _FakeSession(sent_cand, evals)
    app.dependency_overrides[get_current_active_user] = lambda: jerry
    app.dependency_overrides[get_db] = lambda: db_sent
    try:
        with patch("app.api.v1.pdf.generate_css_pdf", return_value=b"%PDF-mock") as mock_gen:
            res = client.get(f"/api/v1/pdf/candidates/{sent_cand.id}/css")
            assert res.status_code == 200
            assert mock_gen.call_args.kwargs["include_salary_sheet"] is False
    finally:
        app.dependency_overrides.clear()
