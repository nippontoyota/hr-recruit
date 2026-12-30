from datetime import date, timedelta
import pytest

from app.schemas.candidate import CandidateCreate, PreFormApplicationData, StageChange
from app.utils import validators as v


def test_validate_phone_accepts_indian_mobile():
    assert v.validate_phone("9876543210") == "9876543210"


def test_validate_phone_rejects_invalid():
    with pytest.raises(ValueError, match="10-digit"):
        v.validate_phone("1234567890")


def test_validate_pin_code():
    assert v.validate_pin_code("682001") == "682001"
    with pytest.raises(ValueError):
        v.validate_pin_code("012345")


def test_validate_pan():
    assert v.validate_pan("ABCDE1234F") == "ABCDE1234F"
    with pytest.raises(ValueError):
        v.validate_pan("ABC123")


def test_candidate_create_accepts_opening_type():
    body = CandidateCreate.model_validate(
        {
            "full_name": "Rahul Kumar",
            "phone": "9876543210",
            "opening_type": "Replacement",
        }
    )
    assert body.opening_type == "Replacement"


def test_candidate_create_rejects_invalid_opening_type():
    with pytest.raises(ValueError, match="New opening or Replacement"):
        CandidateCreate.model_validate(
            {
                "full_name": "Rahul Kumar",
                "phone": "9876543210",
                "opening_type": "Transfer",
            }
        )


def test_candidate_create_normalizes_linkedin_source():
    body = CandidateCreate.model_validate(
        {
            "full_name": "Rahul Kumar",
            "phone": "9876543210",
            "source": "LinkedIn",
            "position_applied_for": "Sales",
        }
    )
    assert body.source == "OTHER"


def test_stage_change_requires_reject_remarks():
    with pytest.raises(ValueError, match="10 characters"):
        StageChange.model_validate({"to_stage": "REJECTED", "remarks": "short"})


def test_pre_form_requires_driving_license_validity():
    payload = _valid_pre_form()
    payload["hasValidDrivingLicense"] = "invalid"
    with pytest.raises(ValueError):
        PreFormApplicationData.model_validate(payload)


def _valid_pre_form() -> dict:
    return {
        "nameAadhaar": "Rahul Kumar",
        "gender": "Male",
        "dateOfBirth": "1995-06-15",
        "age": "31",
        "maritalStatus": "Single",
        "height": "170",
        "weight": "70",
        "bloodGroup": "O+",
        "religionCaste": "Hindu / General",
        "permHouseName": "Rose Villa",
        "permPostOffice": "Kalamassery",
        "permLandmark": "Near NH",
        "permDistrict": "Ernakulam",
        "permPinCode": "682001",
        "sameAsPermanent": True,
        "hasValidDrivingLicense": True,
        "confidentToDrive": True,
        "class10School": "Govt HS",
        "class10Board": "Kerala",
        "class10Percentage": "85",
        "class10PassingYear": "2010",
        "class10Mode": "Regular",
        "class12School": "Govt HSS",
        "class12Stream": "Science",
        "class12Percentage": "80",
        "class12PassingYear": "2012",
        "class12Mode": "Regular",
        "languagesRead": "English, Malayalam",
        "languagesWrite": "English",
        "languagesSpeak": "English, Malayalam",
        "fatherName": "Ravi Kumar",
        "motherName": "Meera Kumar",
        "totalExperience": "Fresher",
        "expectedSalary": "25000",
        "sourceOfOpening": "Walk-in",
        "preferredRegion": "Kochi",
        "expectedJoiningDate": (date.today() + timedelta(days=14)).isoformat(),
        "hasReference": True,
        "refRole": "Professor",
        "refName": "Anil Nair",
        "refPanchayat": "Thrikkakara",
        "refContactNumber": "9876543210",
        "emergency1Relation": "Uncle",
        "emergency1Name": "Suresh Nair",
        "emergency1Address": "Kalamassery",
        "emergency1Contact": "9876501234",
        "emailId": "rahul@example.com",
        "declarationPlace": "Kochi",
        "declarationDate": "2026-08-13",
        "declarationName": "Rahul Kumar",
        "prevTerminated": False,
        "nervousDisorder": False,
        "physicalDisability": False,
        "eyeVision": False,
        "criminalConviction": False,
    }


def test_pre_form_accepts_valid_payload():
    PreFormApplicationData.model_validate(_valid_pre_form())


def _experienced_pre_form() -> dict:
    payload = _valid_pre_form()
    payload.update(
        {
            "previousExperience": True,
            "totalExperience": "2 years",
            "previousJobs": [
                {
                    "company": "Popular Vehicles",
                    "position": "Service Advisor",
                    "reporting": "Manoj Kumar",
                    "reportingDesignation": "Service Manager",
                    "reportingPhone": "9876543210",
                    "fromDate": "2023-01",
                    "toDate": "2025-01",
                    "salary": "25000",
                    "reason": "Career growth",
                }
            ],
        }
    )
    return payload


def test_pre_form_requires_reporting_person_details_for_previous_experience():
    payload = _experienced_pre_form()
    payload["previousJobs"][0].pop("reportingDesignation")
    with pytest.raises(ValueError, match="designation"):
        PreFormApplicationData.model_validate(payload)

    payload = _experienced_pre_form()
    payload["previousJobs"][0].pop("reportingPhone")
    with pytest.raises(ValueError, match="phone"):
        PreFormApplicationData.model_validate(payload)


def test_pre_form_requires_father_and_mother_name():
    payload = _valid_pre_form()
    payload.pop("fatherName", None)
    payload["fatherName"] = ""
    payload["motherName"] = "Meera"
    with pytest.raises(ValueError):
        PreFormApplicationData.model_validate(payload)


def test_pre_form_requires_emergency1():
    payload = _valid_pre_form()
    payload["emergency1Name"] = ""
    payload["emergency1Relation"] = "Uncle"
    payload["emergency1Address"] = "Kochi"
    payload["emergency1Contact"] = "9876543210"
    with pytest.raises(ValueError):
        PreFormApplicationData.model_validate(payload)


def test_pre_form_requires_job1_when_experienced():
    payload = _valid_pre_form()
    payload["previousExperience"] = True
    payload["totalExperience"] = "2 Years"
    payload["prevCompanyName"] = ""
    payload["prevPosition"] = "Advisor"
    with pytest.raises(ValueError):
        PreFormApplicationData.model_validate(payload)


def test_pre_form_requires_spouse_when_married():
    payload = _valid_pre_form()
    payload["maritalStatus"] = "Married"
    payload["spouseName"] = ""
    with pytest.raises(ValueError):
        PreFormApplicationData.model_validate(payload)


def test_pre_form_accepts_fresher_without_job_rows():
    payload = _valid_pre_form()
    payload["previousExperience"] = False
    payload["totalExperience"] = "Fresher"
    PreFormApplicationData.model_validate(payload)


def test_pre_form_rejects_incomplete_extra_previous_job():
    payload = _valid_pre_form()
    payload["previousExperience"] = True
    payload["totalExperience"] = "3 Years"
    payload["previousJobs"] = [
        {
            "company": "First Co",
            "position": "Advisor",
            "reporting": "Manager",
            "reportingDesignation": "Branch Manager",
            "reportingPhone": "9876543210",
            "fromDate": "2020-01",
            "toDate": "2021-12",
            "salary": "18000",
            "reason": "Career growth",
        },
        {
            "company": "Second Co",
            "position": "",
            "reporting": "",
            "fromDate": "",
            "toDate": "",
            "salary": "",
            "reason": "",
        },
    ]
    with pytest.raises(ValueError):
        PreFormApplicationData.model_validate(payload)


def test_pre_form_accepts_extra_previous_jobs():
    payload = _valid_pre_form()
    payload["previousExperience"] = True
    payload["totalExperience"] = "6 Years"
    payload["previousJobs"] = [
        {
            "company": f"Company {i}",
            "position": "Advisor",
            "reporting": "Manager",
            "reportingDesignation": "Branch Manager",
            "reportingPhone": "9876543210",
            "fromDate": "2018-01",
            "toDate": "2019-12",
            "salary": "20000",
            "reason": "Career growth",
        }
        for i in range(1, 6)
    ]
    parsed = PreFormApplicationData.model_validate(payload)
    assert len(parsed.previousJobs) == 5
    assert parsed.prevCompanyName == "Company 1"
    assert parsed.prev4Name == "Company 4"


def test_pre_form_accepts_more_than_ten_previous_jobs():
    payload = _valid_pre_form()
    payload["previousExperience"] = True
    payload["totalExperience"] = "20 Years"
    payload["previousJobs"] = [
        {
            "company": f"Company {i}",
            "position": "Advisor",
            "reporting": "Manager",
            "reportingDesignation": "Branch Manager",
            "reportingPhone": "9876543210",
            "fromDate": "2010-01",
            "toDate": "2011-12",
            "salary": "20000",
            "reason": "Career growth",
        }
        for i in range(1, 16)
    ]

    parsed = PreFormApplicationData.model_validate(payload)

    assert len(parsed.previousJobs) == 15
    assert parsed.previousJobs[-1].company == "Company 15"


def test_pre_form_accepts_fifteen_family_members():
    payload = _valid_pre_form()
    payload["familyMembers"] = [
        {
            "relation": f"Family member {i}",
            "name": f"Member {i}",
            "age": str(20 + i),
            "occupation": "Employee",
            "company": f"Company {i}",
            "phone": "9876543210",
        }
        for i in range(1, 16)
    ]

    parsed = PreFormApplicationData.model_validate(payload)

    assert len(parsed.familyMembers) == 15
    assert parsed.familyMembers[-1].name == "Member 15"


def test_pre_form_accepts_payload_without_12th_standard():
    payload = _valid_pre_form()
    payload["class12School"] = ""
    payload["class12Stream"] = ""
    payload["class12Percentage"] = ""
    payload["class12PassingYear"] = ""
    payload["class12Mode"] = ""
    parsed = PreFormApplicationData.model_validate(payload)
    assert parsed.class12School == ""
    assert parsed.class12Stream == ""


def test_pre_form_rejects_partially_filled_12th_standard():
    payload = _valid_pre_form()
    payload["class12School"] = "Model HSS"
    payload["class12Stream"] = ""  # Missing stream
    with pytest.raises(ValueError, match="12th stream is required"):
        PreFormApplicationData.model_validate(payload)


def test_pre_form_ignores_lone_study_mode_on_optional_education():
    from datetime import date, timedelta

    payload = _valid_pre_form()
    payload["expectedJoiningDate"] = (date.today() + timedelta(days=30)).isoformat()
    payload["postGradMode"] = "Regular"
    parsed = PreFormApplicationData.model_validate(payload)
    assert parsed.postGradMode == ""

    payload["postGradCourse"] = "MBA"
    with pytest.raises(ValueError, match="Post graduation college is required"):
        PreFormApplicationData.model_validate(payload)
