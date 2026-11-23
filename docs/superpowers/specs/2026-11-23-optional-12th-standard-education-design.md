# Optional 12th Standard Education Design

**Date**: 2026-11-23  
**Status**: Approved  
**Scope**: Pre-form application validation and education section in candidate application form.

---

## 1. Problem Statement

In the candidate application form (`PreFormPage`), 12th Standard education details (`class12School`, `class12Stream`, `class12Percentage`, `class12PassingYear`, `class12Mode`) are currently marked as strictly mandatory in both frontend validation (`validatePreForm.ts`) and backend Pydantic schema validation (`schemas/candidate.py`).

In India and Kerala, technical candidates (such as Automotive Technicians, Painters, Mechanics, Electricians) frequently join **ITI or 3-year Polytechnic Diplomas directly after 10th Standard**, without completing 12th Standard (+2 / Higher Secondary).

When such candidates fill the application form, they leave the 12th Standard section empty because they do not possess a 12th certificate. When clicking **"Submit application"**, client-side and backend validation blocks submission with errors:
- *"12th school/college name is required."*
- *"12th stream is required."*
- *"12th percentage is required."*
- *"12th passing year is required."*

This prevents valid vocational and diploma candidates from completing their application.

---

## 2. Goals & Non-Goals

### Goals
- **Make 12th Standard Optional**: Candidates who did not attend 12th Standard (e.g. 10th + ITI / Diploma) can submit their application without error.
- **Conditional Validation When Filled**: If a candidate fills in any field of 12th Standard, the remaining 12th fields must be completed properly (matching the existing Graduation / Post-Graduation pattern).
- **10th Standard Remains Strictly Mandatory**: 10th Standard details continue to be required for all candidates.
- **Clear UI Label**: Update section title to `12th / +2 Standard (Optional)`.
- **Zero Database Changes**: Store within existing application JSON; no database migrations or schema alterations.

### Non-Goals
- Changing the mandatory status of other sections (e.g. 10th Standard, Declaration, Driving License).

---

## 3. Technical Design

### 3.1 Frontend Changes (`frontend/`)

#### 1. Validation Logic (`frontend/src/lib/validatePreForm.ts`)
- Implement helper function:
  ```typescript
  function class12AnyFilled(data: CandidateFormData): boolean {
    return anyFilled(
      data.class12School,
      data.class12Stream,
      data.class12Percentage,
      data.class12PassingYear,
      data.class12Mode,
    );
  }
  ```
- In `validateSingleField`:
  - For `class12School`, `class12Stream`, `class12Percentage`, `class12PassingYear`, `class12Mode`:
    - Check `if (class12AnyFilled(data))`: perform standard field validations (length, percentage range, passing year range, study mode enum).
    - If `!class12AnyFilled(data)`: return `null` (no error).

#### 2. UI Section Title (`frontend/src/pages/candidates/wizard/sections/EducationForm.tsx`)
- Update line 119:
  - From: `<h4 ...>12th Standard</h4>`
  - To: `<h4 ...>12th / +2 Standard (Optional)</h4>`

### 3.2 Backend Changes (`backend/`)

#### 1. Schema Defaults (`backend/app/schemas/candidate.py`)
- In `CandidateApplicationFormIn`:
  - Change 12th fields from required to optional with empty string defaults:
    ```python
    class12School: str = ""
    class12Stream: str = ""
    class12Percentage: str = ""
    class12PassingYear: str = ""
    class12Mode: str = ""
    ```

#### 2. Validator (`backend/app/schemas/candidate.py`)
- In `validate()`:
  - Wrap the 12th standard validation block in an `_any_filled` condition:
    ```python
    if self._any_filled(
        self.class12School, self.class12Stream, self.class12Percentage, self.class12PassingYear, self.class12Mode
    ):
        v.validate_text_field(self.class12School, "12th school name", 2, 150)
        v.validate_text_field(self.class12Stream, "12th stream", 2, 100)
        v.validate_percentage(self.class12Percentage, "12th percentage")
        v.validate_passing_year(self.class12PassingYear, "12th passing year")
        v.validate_select(self.class12Mode, v.STUDY_MODES, "12th mode of study")
    ```

---

## 4. Pipeline & Downstream Safety

| Component | Handling when 12th is empty |
|---|---|
| PostgreSQL DB (`recruitment.candidates`) | Unaffected. Application data is JSONB (`raw_application_data`). |
| PDF / Print View (`InterviewApplicationFormDocument.tsx`) | Displays `"—"` safely. |
| Candidate Summary Sheet (`CandidateSummarySheet.tsx`) | Uses `rawGet` with safe fallback. |
| Excel Export (`candidate_export.py`) | Already guards with `if raw.get("class12Stream") or raw.get("class12School"):`. |
| Pipeline Stages & WhatsApp triggers | Unaffected. Triggered on form submission event, agnostic of 12th values. |

---

## 5. Verification & Testing

1. **Backend Tests**:
   - Verify submission succeeds with empty 12th standard when 10th is present.
   - Verify submission succeeds with complete 12th standard.
   - Verify submission fails with validation error if 12th standard is partially filled (e.g. school entered but stream missing).
2. **Frontend Dual Build Verification**:
   - `cd frontend && npm run build` to ensure type-checking and dual-build verification pass cleanly.
