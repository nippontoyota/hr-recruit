# Optional 12th Standard Education Implementation Plan

> **For agentic workers:** Execute the tasks inline in order; keep the changes small and run each verification command before moving to the next task.

**Goal:** Allow candidates who did not complete 12th Standard (e.g., vocational ITI and 3-year Polytechnic Diploma candidates) to submit the pre-form application smoothly by making 12th Standard optional while preserving conditional validation when partially filled.

**Architecture:**
- Backend: Update `CandidateApplicationFormIn` in `backend/app/schemas/candidate.py` to give 12th fields empty string defaults and only validate them when any 12th field is populated (`self._any_filled(...)`).
- Frontend: Update `validatePreForm.ts` to conditionally validate 12th fields only if `class12AnyFilled(data)` is true, and update `EducationForm.tsx` label to `12th / +2 Standard (Optional)`.

**Tech Stack:** FastAPI, Pydantic, React, TypeScript, Vite, pytest.

---

### Task 1: Backend Optional 12th Standard Schema & Validation

**Files:**
- Modify: `backend/app/schemas/candidate.py`
- Modify: `backend/tests/test_pre_form_full_apply.py`

**Details:**
1. In `backend/app/schemas/candidate.py`:
   - Set default empty strings on:
     ```python
     class12School: str = ""
     class12Stream: str = ""
     class12Percentage: str = ""
     class12PassingYear: str = ""
     class12Mode: str = ""
     ```
   - In `validate()`, wrap 12th standard validation in:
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
2. In `backend/tests/test_pre_form_full_apply.py`:
   - Add a test verifying that submitting a candidate application without 12th standard (empty strings) succeeds when 10th standard is present.
   - Verify that submitting with partially-filled 12th standard (e.g. school entered, stream empty) still raises a validation error.

**Verification:**
```bash
backend/.venv/bin/pytest backend/tests/test_pre_form_full_apply.py
```

---

### Task 2: Frontend Optional 12th Standard Validation & UI Label

**Files:**
- Modify: `frontend/src/lib/validatePreForm.ts`
- Modify: `frontend/src/pages/candidates/wizard/sections/EducationForm.tsx`

**Details:**
1. In `frontend/src/lib/validatePreForm.ts`:
   - Add helper:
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
   - In `validateSingleField`, wrap the cases `class12School`, `class12Stream`, `class12Percentage`, `class12PassingYear`, and `class12Mode` with `if (class12AnyFilled(data))`.
2. In `frontend/src/pages/candidates/wizard/sections/EducationForm.tsx`:
   - Update section header to `12th / +2 Standard (Optional)`.

**Verification:**
```bash
cd frontend && npm run build
```

---

### Task 3: Integration Verification & Review

**Details:**
1. Run backend tests.
2. Run frontend production build and dual-build verification.
3. Review `git diff` for clean, minimal changes.
