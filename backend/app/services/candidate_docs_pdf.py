"""Clean A4 PDF generators for Candidate Summary Sheet (CSS) and Interview Application Form."""

from __future__ import annotations

from datetime import datetime
import base64
import io
import logging
import os
import re
from typing import Any

from fpdf import FPDF
from fpdf.enums import XPos, YPos
import httpx
from PIL import Image, ImageOps

from app.core.branding import RIVER, brand_is_river, brand_label, normalize_brand
from app.models.candidate import Candidate
from app.models.evaluation import Evaluation
from app.services import storage

logger = logging.getLogger(__name__)

_STATIC_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "../static"))
_FONT_DIR = os.path.join(_STATIC_DIR, "fonts")
_TOYOTA_LOGO = os.path.join(_STATIC_DIR, "nippon-toyota-logo-print.png")
_RIVER_LOGO = os.path.join(_STATIC_DIR, "river-logo.jpg")

_INK = (18, 24, 38)
_MUTED = (90, 100, 118)
_SHADE = (229, 231, 235)
_TOYOTA_NAVY = (30, 58, 95)
_TOYOTA_RED = (214, 28, 36)
_RIVER_BLUE = (0, 125, 182)
_LIGHT_TINT = (241, 245, 249)
_RIVER_TINT = (232, 246, 252)

_INTERVIEW_ORDER = (
    "BRANCH_HR",
    "DEPT_HEAD",
    "HQ_INTERVIEW_1",
    "HQ_INTERVIEW_2",
    "GM_LEVEL",
    "HQ_INTERVIEW",
)

_SOURCE_LABELS = {
    "WALK_IN": "Walk-in",
    "INDEED": "Indeed",
    "NAUKRI": "Naukri",
    "REFERRAL": "Referral",
    "CAMPUS": "Campus",
    "REJOINING": "Rejoining",
    "LINKEDIN": "LinkedIn",
    "OTHER": "Other",
}

_EVAL_TITLES = {
    "BRANCH_HR": "Branch HR Interview",
    "DEPT_HEAD": "Department Head Interview",
    "TECHNICAL_TEST": "Technical Test",
    "HQ_INTERVIEW_1": "HO HR Interview",
    "HQ_INTERVIEW_2": "HO Dept Interview",
    "HQ_INTERVIEW": "Head Office Interview",
    "GM_LEVEL": "GM Interview",
}


def safe_pdf_filename(name: str | None, code: str | None, suffix: str) -> str:
    raw = "_".join(part for part in [code or "", name or "Candidate"] if part).strip()
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "_", raw).strip("_") or "Candidate"
    return f"{cleaned}_{suffix}.pdf"


def _txt(value: Any) -> str:
    if value is None or value is False:
        return ""
    if value is True:
        return "Yes"
    text = str(value).strip()
    if text in ("", "Unknown", "#DIV/0!", "#N/A", "0-Jan-00"):
        return ""
    return text


def _raw_get(raw: dict[str, Any], *keys: str) -> str:
    for key in keys:
        direct = _txt(raw.get(key))
        if direct:
            return direct
        snake = re.sub(r"([A-Z])", lambda m: f"_{m.group(1).lower()}", key)
        if snake != key:
            from_snake = _txt(raw.get(snake))
            if from_snake:
                return from_snake
    return ""


def _parse_dt(value: Any) -> datetime | None:
    if isinstance(value, datetime):
        return value
    text = _txt(value)
    if not text:
        return None
    normalized = text.replace("Z", "+00:00")
    for fmt in ("%Y-%m-%d", "%Y-%m", "%d-%m-%Y", "%d/%m/%Y"):
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            pass
    try:
        return datetime.fromisoformat(normalized)
    except ValueError:
        return None


def _fmt_date(value: Any) -> str:
    if not value:
        return ""
    text = _txt(value)
    if re.fullmatch(r"\d{4}-\d{2}", text):
        dt = _parse_dt(text)
        return dt.strftime("%b %Y") if dt else text
    dt = _parse_dt(value)
    if not dt:
        return text
    return dt.strftime("%d %b %Y")


def _short_date(value: Any) -> str:
    if not value:
        return ""
    dt = _parse_dt(value)
    if not dt:
        return _txt(value)
    return f"{dt.day}-{dt.strftime('%b')}-{dt.strftime('%y')}"


def _age_from_dob(dob: str) -> str:
    dt = _parse_dt(dob)
    if not dt:
        return ""
    today = datetime.now()
    age = today.year - dt.year - ((today.month, today.day) < (dt.month, dt.day))
    return str(age) if 0 < age < 80 else ""


def _num(value: Any) -> float | None:
    text = _txt(value).replace(",", "")
    if not text:
        return None
    try:
        return float(text)
    except ValueError:
        return None


def _fmt_num(n: float | None) -> str:
    if n is None:
        return ""
    return str(int(n)) if float(n).is_integer() else f"{n:g}"


def _years_between(start_val: Any, end_val: Any) -> str:
    start = _parse_dt(start_val)
    if not start:
        return ""
    end = _parse_dt(end_val) or datetime.now()
    years = (end - start).total_seconds() / (365.25 * 24 * 60 * 60)
    if years < 0:
        return ""
    return f"{years:.1f}"


def _as_bool(value: Any) -> bool | None:
    if value is True or value == "true" or str(value).lower() == "yes":
        return True
    if value is False or value == "false" or str(value).lower() == "no":
        return False
    return None


def _format_branch(branch: Any) -> str:
    text = _txt(branch)
    if not text:
        return ""
    if text.lower() == "thrissur":
        return "Irinjalakuda"
    return text


def _format_source(source: str) -> str:
    if not source:
        return ""
    return _SOURCE_LABELS.get(source.upper(), source.replace("_", " "))


def _brand_meta(brand_value: Any) -> dict[str, Any]:
    brand = normalize_brand(brand_value)
    if brand == RIVER:
        return {
            "brand": RIVER,
            "is_river": True,
            "name": "River",
            "company": "River Mobility",
            "address": "Electric mobility recruitment",
            "contact": "River recruitment team",
            "logo": _RIVER_LOGO,
            "accent": _RIVER_BLUE,
            "tint": _RIVER_TINT,
        }
    return {
        "brand": brand,
        "is_river": False,
        "name": "Nippon Toyota",
        "company": "Nippon Motor Corporation Pvt Ltd",
        "address": "Nippon Toyota, Kalamassery",
        "contact": "8606986060, 9544286099",
        "logo": _TOYOTA_LOGO,
        "accent": _TOYOTA_NAVY,
        "tint": _LIGHT_TINT,
    }


def _extract_storage_path(photo_url: str) -> str | None:
    if not photo_url:
        return None
    if photo_url.startswith(("http://", "https://")):
        if "/storage/v1/object/" in photo_url:
            parts = photo_url.split("/storage/v1/object/", 1)[1].split("?")[0]
            # Format may be sign/<bucket>/<path> or public/<bucket>/<path>
            segments = parts.split("/", 2)
            if len(segments) == 3:
                return segments[2]
        return None
    return photo_url.lstrip("/")


def _load_photo_bytes(photo_url: str | None) -> io.BytesIO | None:
    if not photo_url:
        return None
    raw_bytes: bytes | None = None
    try:
        if photo_url.startswith("data:image/") and "," in photo_url:
            raw_bytes = base64.b64decode(photo_url.split(",", 1)[1])
        else:
            storage_path = _extract_storage_path(photo_url)
            if storage_path:
                raw_bytes, _ = storage.download_object(storage_path)
            elif photo_url.startswith(("http://", "https://")):
                with httpx.Client(timeout=6.0, follow_redirects=True) as client:
                    resp = client.get(photo_url)
                    if resp.status_code < 400:
                        raw_bytes = resp.content
    except Exception as exc:
        logger.warning("Could not load candidate photo for PDF: %s", exc)
        return None

    if not raw_bytes:
        return None

    try:
        with Image.open(io.BytesIO(raw_bytes)) as img:
            img = ImageOps.exif_transpose(img)
            if img.mode not in ("RGB", "RGBA"):
                img = img.convert("RGB")
            elif img.mode == "RGBA":
                bg = Image.new("RGB", img.size, (255, 255, 255))
                bg.paste(img, mask=img.split()[3])
                img = bg
            out = io.BytesIO()
            img.save(out, format="PNG")
            out.seek(0)
            return out
    except Exception as exc:
        logger.warning("Could not decode candidate photo for PDF: %s", exc)
        return None


class _DocPDF(FPDF):
    def __init__(self, *, margin: float = 8.0, footer_label: str = ""):
        super().__init__(orientation="P", unit="mm", format="A4")
        self._footer_label = footer_label
        self.alias_nb_pages()
        if os.path.isfile(os.path.join(_FONT_DIR, "Roboto-Regular.ttf")):
            self.add_font("Roboto", "", os.path.join(_FONT_DIR, "Roboto-Regular.ttf"))
            self.add_font("Roboto", "B", os.path.join(_FONT_DIR, "Roboto-Bold.ttf"))
            self.add_font("Roboto", "I", os.path.join(_FONT_DIR, "Roboto-Italic.ttf"))
            self._font_family = "Roboto"
        else:
            self._font_family = "Helvetica"
        self.set_margins(margin, margin, margin)
        self.set_auto_page_break(auto=True, margin=12 if footer_label else margin)
        self.set_draw_color(30, 41, 59)
        self.set_line_width(0.25)

    def footer(self) -> None:
        if not self._footer_label:
            return
        self.set_y(-9)
        self.set_font(self._font_family, "", 7.5)
        self.set_text_color(*_MUTED)
        self.cell(0, 5, f"{self._footer_label}   |   Page {self.page_no()} of {{nb}}", align="C")


def _fit_font(pdf: _DocPDF, style: str, size: float) -> None:
    safe_style = "B" if style == "BI" else style
    pdf.set_font(pdf._font_family, safe_style, size)


def _measure_lines(pdf: _DocPDF, width: float, line_h: float, text: str, style: str, size: float) -> int:
    content = _txt(text)
    if not content:
        return 1
    _fit_font(pdf, style, size)
    usable_w = max(width - 2.0, 4.0)
    lines = pdf.multi_cell(usable_w, line_h, content, dry_run=True, output="LINES")
    return max(len(lines), 1)


def _draw_box_cell(
    pdf: _DocPDF,
    x: float,
    y: float,
    w: float,
    h: float,
    text: str = "",
    *,
    style: str = "",
    size: float = 7.5,
    line_h: float = 3.4,
    align: str = "L",
    fill: tuple[int, int, int] | None = None,
    color: tuple[int, int, int] = _INK,
    valign: str = "M",
    pad_x: float = 1.2,
    pad_y: float = 0.8,
) -> None:
    if fill is not None:
        pdf.set_fill_color(*fill)
        pdf.rect(x, y, w, h, style="DF")
    else:
        pdf.rect(x, y, w, h, style="D")

    content = _txt(text)
    if not content:
        return

    _fit_font(pdf, style, size)
    pdf.set_text_color(*color)
    usable_w = max(w - 2 * pad_x, 2.0)
    lines = pdf.multi_cell(usable_w, line_h, content, dry_run=True, output="LINES")
    text_h = max(len(lines), 1) * line_h
    if valign == "M":
        start_y = y + max(pad_y, (h - text_h) / 2.0)
    elif valign == "T":
        start_y = y + pad_y
    else:
        start_y = y + max(pad_y, h - text_h - pad_y)
    pdf.set_xy(x + pad_x, start_y)
    pdf.multi_cell(usable_w, line_h, content, align=align)


def _draw_checkbox(pdf: _DocPDF, x: float, y: float, size_mm: float = 3.0, checked: bool = False) -> None:
    pdf.set_draw_color(30, 41, 59)
    pdf.set_line_width(0.28)
    pdf.rect(x, y, size_mm, size_mm, style="D")
    if checked:
        pdf.set_line_width(0.42)
        pdf.line(x + 0.55, y + size_mm * 0.55, x + size_mm * 0.42, y + size_mm - 0.55)
        pdf.line(x + size_mm * 0.42, y + size_mm - 0.55, x + size_mm - 0.5, y + 0.55)
        pdf.set_line_width(0.25)


def _draw_grid_row(
    pdf: _DocPDF,
    col_widths: list[float],
    cells: list[dict[str, Any]],
    *,
    default_size: float = 8.5,
    line_h: float = 4.0,
    pad_y: float = 1.4,
    min_h: float = 6.5,
    allow_page_break: bool = True,
) -> float:
    """Draw a bordered table row, automatically computing wrapped height cleanly."""
    # Compute spans to resolve pixel widths first
    spans: list[tuple[float, float, dict[str, Any]]] = []
    idx = 0
    x_cursor = pdf.l_margin
    for cell in cells:
        colspan = int(cell.get("colspan", 1))
        w = sum(col_widths[idx : idx + colspan])
        spans.append((x_cursor, w, cell))
        x_cursor += w
        idx += colspan

    max_text_h = 0.0
    for _, w, cell in spans:
        c_size = float(cell.get("size", default_size))
        c_style = str(cell.get("style", ""))
        c_line_h = float(cell.get("line_h", line_h))
        c_pad_x = float(cell.get("pad_x", 1.2))
        _fit_font(pdf, c_style, c_size)
        content = _txt(cell.get("text", ""))
        lines = pdf.multi_cell(max(w - 2 * c_pad_x, 2.0), c_line_h, content, dry_run=True, output="LINES") if content else [""]
        max_text_h = max(max_text_h, max(len(lines), 1) * c_line_h)

    row_h = max(min_h, max_text_h + 2 * pad_y)
    if allow_page_break and pdf.get_y() + row_h > pdf.page_break_trigger:
        pdf.add_page()

    y = pdf.get_y()
    for x, w, cell in spans:
        _draw_box_cell(
            pdf,
            x,
            y,
            w,
            row_h,
            str(cell.get("text", "")),
            style=str(cell.get("style", "")),
            size=float(cell.get("size", default_size)),
            line_h=float(cell.get("line_h", line_h)),
            align=str(cell.get("align", "L")),
            fill=cell.get("fill"),
            color=cell.get("color", _INK),
            valign=str(cell.get("valign", "M")),
            pad_x=float(cell.get("pad_x", 1.2)),
            pad_y=pad_y,
        )
    pdf.set_y(y + row_h)
    return row_h


def _previous_jobs(raw: dict[str, Any], candidate: Candidate) -> list[dict[str, str]]:
    listed = raw.get("previousJobs")
    jobs: list[dict[str, str]] = []
    if isinstance(listed, list):
        for item in listed:
            if not isinstance(item, dict):
                continue
            jobs.append(
                {
                    "company": _txt(item.get("company") or item.get("co")),
                    "position": _txt(item.get("position") or item.get("pos")),
                    "reporting": _txt(item.get("reporting") or item.get("rep")),
                    "reportingDesignation": _txt(item.get("reportingDesignation") or item.get("repDesignation")),
                    "reportingPhone": _txt(item.get("reportingPhone") or item.get("repPhone")),
                    "fromDate": _txt(item.get("fromDate") or item.get("from")),
                    "toDate": _txt(item.get("toDate") or item.get("to")),
                    "salary": _txt(item.get("salary") or item.get("sal")),
                    "reason": _txt(item.get("reason")),
                }
            )
    if not jobs:
        legacy_sets = [
            ("prevCompanyName", "prevPosition", "prev1Reporting", "prev1ReportingDesignation", "prev1ReportingPhone", "prev1From", "prev1To", "prev1Salary", "prev1Reason"),
            ("prev2Name", "prev2Position", "prev2Reporting", "prev2ReportingDesignation", "prev2ReportingPhone", "prev2From", "prev2To", "prev2Salary", "prev2Reason"),
            ("prev3Name", "prev3Position", "prev3Reporting", "prev3ReportingDesignation", "prev3ReportingPhone", "prev3From", "prev3To", "prev3Salary", "prev3Reason"),
            ("prev4Name", "prev4Position", "prev4Reporting", "prev4ReportingDesignation", "prev4ReportingPhone", "prev4From", "prev4To", "prev4Salary", "prev4Reason"),
        ]
        for co_k, pos_k, rep_k, rdes_k, rph_k, fr_k, to_k, sal_k, rsn_k in legacy_sets:
            co = _txt(raw.get(co_k))
            pos = _txt(raw.get(pos_k))
            if co or pos or _txt(raw.get(sal_k)):
                jobs.append(
                    {
                        "company": co,
                        "position": pos,
                        "reporting": _txt(raw.get(rep_k)),
                        "reportingDesignation": _txt(raw.get(rdes_k)),
                        "reportingPhone": _txt(raw.get(rph_k)),
                        "fromDate": _txt(raw.get(fr_k)),
                        "toDate": _txt(raw.get(to_k)),
                        "salary": _txt(raw.get(sal_k)),
                        "reason": _txt(raw.get(rsn_k)),
                    }
                )
    if not jobs and candidate.profile and _txt(candidate.profile.current_company):
        jobs.append(
            {
                "company": _txt(candidate.profile.current_company),
                "position": _raw_get(raw, "prevPosition"),
                "reporting": "",
                "reportingDesignation": "",
                "reportingPhone": "",
                "fromDate": "",
                "toDate": "",
                "salary": _raw_get(raw, "currentSalary", "prev1Salary"),
                "reason": "",
            }
        )
    return [j for j in jobs if j["company"] or j["position"] or j["salary"]]


def _sibling_occ(raw: dict[str, Any], idx: int) -> str:
    rel = _raw_get(raw, f"sibling{idx}Relation")
    occ = _raw_get(raw, f"sibling{idx}Occupation")
    name = _raw_get(raw, f"sibling{idx}Name")
    if rel and occ:
        return f"{rel} - {occ}"
    if occ:
        return occ
    return " - ".join(p for p in (rel, name) if p)


def _computer_knowledge(raw: dict[str, Any]) -> str:
    parts = [
        "Word" if raw.get("compWord") else "",
        "Excel" if raw.get("compExcel") else "",
        "Power Point" if raw.get("compPowerPoint") else "",
        "Tally" if raw.get("compTally") else "",
        _txt(raw.get("softwareCerts")),
    ]
    return ", ".join(p for p in parts if p)


def _driving_licence(raw: dict[str, Any]) -> str:
    kinds = [
        "2 Wheeler" if raw.get("drive2Wheeler") else "",
        "3 Wheeler" if raw.get("drive3Wheeler") else "",
        "4 Wheeler" if raw.get("drive4Wheeler") else "",
        "Heavy" if raw.get("driveHeavy") else "",
    ]
    kinds_clean = [k for k in kinds if k]
    has_dl = raw.get("hasValidDrivingLicense")
    confident = raw.get("confidentToDrive")
    if has_dl is True:
        if kinds_clean:
            return f"Yes ({', '.join(kinds_clean)})"
        if confident is True:
            return "Yes (Confident)"
        if confident is False:
            return "Yes (Not confident)"
        return "Yes"
    if has_dl is False:
        return "No"
    if kinds_clean:
        return f"Yes - {', '.join(kinds_clean)}"
    if _txt(raw.get("drivingLicenseNumber")):
        return "Yes"
    if confident is False:
        return "No"
    return ""


def _grade_from_ten(score: float) -> str:
    if score >= 8:
        return "A"
    if score >= 6:
        return "B"
    if score >= 4:
        return "C"
    return "D"


def _grade_band(avg: float) -> str:
    if avg >= 80:
        return "Excellent"
    if avg >= 65:
        return "Above Average"
    if avg >= 50:
        return "Average"
    if avg >= 35:
        return "Below Average"
    return "Poor"


def _edu_summary(course: str, place: str, pct: str) -> str:
    return ", ".join(p for p in (course, place, f"{pct}%" if pct else "") if p)


def generate_css_pdf(
    candidate: Candidate,
    evaluations: list[Evaluation] | None = None,
    *,
    include_salary_sheet: bool = True,
) -> bytes:
    """Render the Candidate Summary Sheet cleanly onto A4 portrait PDF."""
    profile = getattr(candidate, "profile", None)
    raw: dict[str, Any] = dict(getattr(profile, "raw_data", None) or {})
    salary_sheet: dict[str, Any] = dict(candidate.salary_data or {}) if include_salary_sheet else {}
    brand = _brand_meta(candidate.brand)
    evals = list(evaluations or [])
    photo_io = _load_photo_bytes(getattr(profile, "photo_url", None))

    # 12 columns summing to 100% of 194mm = 194mm
    pcts = [16, 7, 7, 6, 4, 9, 5, 6, 10, 18, 5, 7]
    cols = [round(194.0 * p / 100.0, 2) for p in pcts]
    cols[-1] = round(194.0 - sum(cols[:-1]), 2)

    def span_w(start: int, count: int) -> float:
        return sum(cols[start : start + count])

    def span_x(start: int) -> float:
        return 8.0 + sum(cols[:start])

    # Derived fields matching CandidateSummarySheet.tsx
    dob = _raw_get(raw, "dateOfBirth")
    applied_on = _fmt_date(
        _raw_get(raw, "appliedDate") or candidate.pre_form_submitted_at or candidate.applied_at
    )
    source_val = _raw_get(raw, "source", "sourceOfOpening") or (
        _txt(candidate.source) if candidate.source and candidate.source != "Unknown" else ""
    )
    source = _format_source(source_val)
    specify_source = _raw_get(raw, "specifySource", "referredBy") or _txt(candidate.source_reference)
    phones_raw = [_txt(candidate.phone) or _raw_get(raw, "mobileNumber"), _raw_get(raw, "phone2", "contactNumber2")]
    phones: list[str] = []
    for p in phones_raw:
        cleaned = re.sub(r"\s+", "", p)
        if cleaned and cleaned not in phones:
            phones.append(cleaned)

    addr_prefix = "pres" if _raw_get(raw, "presHouseName") and raw.get("sameAsPermanent") is not True else "perm"
    address = ", ".join(
        part
        for part in (
            _raw_get(raw, f"{addr_prefix}HouseName"),
            _raw_get(raw, f"{addr_prefix}Landmark"),
            _raw_get(raw, f"{addr_prefix}PostOffice"),
            _raw_get(raw, f"{addr_prefix}District"),
            _raw_get(raw, f"{addr_prefix}PinCode"),
        )
        if part
    )
    is_fresher = bool(_raw_get(raw, "isFresher")) or candidate.experience == "Fresher"
    total_exp = (
        _raw_get(raw, "totalExperience")
        or _txt(getattr(profile, "total_experience", None))
        or (candidate.experience if candidate.experience and candidate.experience != "Fresher" else "")
        or ("Fresher" if candidate.experience == "Fresher" else "")
    )
    relevant_exp = _raw_get(raw, "relevantExperience")
    age = _raw_get(raw, "age") or _age_from_dob(dob)

    pg_course = " - ".join(p for p in (_raw_get(raw, "postGradCourse"), _raw_get(raw, "postGradStream")) if p)
    pg = _edu_summary(pg_course, _raw_get(raw, "postGradCollege"), _raw_get(raw, "postGradPercentage"))
    deg_course = " - ".join(p for p in (_raw_get(raw, "gradCourse"), _raw_get(raw, "gradStream")) if p)
    deg = _edu_summary(deg_course, _raw_get(raw, "gradCollege"), _raw_get(raw, "gradPercentage"))
    plus_two = _edu_summary(_raw_get(raw, "class12Stream"), _raw_get(raw, "class12School"), _raw_get(raw, "class12Percentage"))
    sslc = _edu_summary(_raw_get(raw, "class10Board"), _raw_get(raw, "class10School"), _raw_get(raw, "class10Percentage"))
    degree_level = _raw_get(raw, "degreeLevel") or ("PG" if pg else "Degree" if deg else "SSLC" if sslc and not plus_two else "Degree")
    degree_spec = _raw_get(raw, "degreeSpec") or pg or deg or (sslc if not plus_two else "")
    plus_two_spec = _raw_get(raw, "plusTwoSpec") or plus_two or (sslc if (pg or deg) else "")

    tech_eval = next((e for e in evals if str(getattr(e.type, "value", e.type)) == "TECHNICAL_TEST" and str(getattr(e.status, "value", e.status)) == "EVALUATED"), None)
    tech_pct = (tech_eval.scores or {}).get("percentage") if tech_eval and isinstance(tech_eval.scores, dict) else None
    tech_res = _raw_get(raw, "technicalResult") or (f"{float(tech_pct):.2f}" if _num(tech_pct) is not None else "0.00")
    dept_res = _raw_get(raw, "departmentResult") or "0.00"

    by_type = {str(getattr(e.type, "value", e.type)): e for e in evals}
    ordered_evals: list[Evaluation] = []
    seen_ids = set()
    for t in _INTERVIEW_ORDER:
        ev = by_type.get(t)
        if ev and ev.id not in seen_ids:
            ordered_evals.append(ev)
            seen_ids.add(ev.id)
    for ev in evals:
        ev_type = str(getattr(ev.type, "value", ev.type))
        if ev_type != "TECHNICAL_TEST" and ev.id not in seen_ids:
            ordered_evals.append(ev)
            seen_ids.add(ev.id)
    ranked_evals = [
        e for e in ordered_evals
        if (
            str(getattr(e.status, "value", e.status)) == "EVALUATED"
            or _txt(e.remarks)
            or (_num((e.scores or {}).get("total_score")) or 0) > 0
        )
    ][:5]

    iv_interviewer: list[str] = []
    iv_remarks: list[str] = []
    iv_score: list[float | None] = []
    iv_date: list[str] = []
    for i in range(1, 6):
        ev = ranked_evals[i - 1] if i - 1 < len(ranked_evals) else None
        ev_scores = ev.scores if ev and isinstance(ev.scores, dict) else {}
        iv_interviewer.append(_raw_get(raw, f"iv{i}Interviewer") or _txt(ev_scores.get("interviewer_name")))
        iv_remarks.append(_raw_get(raw, f"iv{i}Remarks") or (_txt(ev.remarks) if ev else ""))
        ov = _num(_raw_get(raw, f"iv{i}Score"))
        if ov is not None:
            iv_score.append(ov)
        else:
            es = _num(ev_scores.get("total_score"))
            iv_score.append(es if es is not None and es > 0 else None)
        iv_date.append(_raw_get(raw, f"iv{i}Date") or (_fmt_date(ev.scheduled_time or ev.updated_at) if ev else ""))

    visible_rounds = 3
    for i in (4, 3):
        if iv_interviewer[i] or iv_remarks[i] or (iv_score[i] is not None and iv_score[i] > 0):
            visible_rounds = i + 1
            break

    scored = [s for s in iv_score if s is not None and s > 0]
    marks_100 = [round(s * 10) for s in scored]
    avg_100_ov = _raw_get(raw, "totalAverage")
    avg_100_num = round(sum(marks_100) / len(marks_100)) if marks_100 else None
    avg_100 = avg_100_ov or (str(avg_100_num) if avg_100_num is not None else "")
    total_marks_10 = _fmt_num(sum(scored)) if scored else ""
    band_num = _num(avg_100)
    band_label = _grade_band(band_num) if band_num is not None else ""

    jobs = _previous_jobs(raw, candidate)[:3]
    current_sal = _raw_get(raw, "currentSalary") or next((j["salary"] for j in jobs if j["salary"]), "")
    expected_sal = _raw_get(raw, "expectedSalary") or _txt(getattr(profile, "expected_salary", None))
    inc = _num(_raw_get(raw, "incentive") or _txt(salary_sheet.get("incentive")) or _txt(salary_sheet.get("Incentive")))
    oth = _num(_raw_get(raw, "others") or _txt(salary_sheet.get("Others")) or _txt(salary_sheet.get("others")))
    cur_n = _num(current_sal)
    cur_total = _fmt_num((cur_n or 0) + (inc or 0) + (oth or 0)) if any(x is not None for x in (cur_n, inc, oth)) else ""
    joining_days = _raw_get(raw, "joiningDays", "noticePeriod")
    doj = _fmt_date(
        _raw_get(raw, "expectedJoiningDate")
        or _raw_get(raw, "dateOfJoining")
        or getattr(profile, "joining_date", None)
    )

    offer_letter_issued = bool(
        candidate.offer_status in ("SENT", "ACCEPTED", "DECLINED")
        or raw.get("offerLetterIssued") in (True, "true", "Yes")
        or str(getattr(candidate.current_stage, "value", candidate.current_stage)) in ("OFFER_RESPONSE", "HIRED")
    )
    offer_comm_msg = bool(
        candidate.offer_status in ("SENT", "ACCEPTED", "DECLINED")
        or raw.get("offerCommMessage") in (True, "true", "Yes")
        or str(getattr(candidate.current_stage, "value", candidate.current_stage)) == "OFFER_RESPONSE"
    )
    offer_call_acc = bool(
        raw.get("offerCommCall") in (True, "true", "Yes")
        or raw.get("offerCommCallAccepted") in (True, "true", "Yes")
    )
    offer_call_rej = bool(raw.get("offerCommCallRejected") in (True, "true", "Yes"))
    doc_carry = bool(raw.get("docCarryMessage") in (True, "true", "Yes"))
    follow_up_call = bool(raw.get("followUpCall") in (True, "true", "Yes"))

    # Create PDF
    pdf = _DocPDF(margin=8.0)
    pdf.add_page()
    pdf.set_y(8.0)

    # Row 1: Logo + Brand | avg100 | band | Sl No | candidate_id
    y = pdf.get_y()
    h1 = 7.0
    _draw_box_cell(pdf, span_x(0), y, span_w(0, 5), h1, "")
    if os.path.isfile(brand["logo"]):
        pdf.image(brand["logo"], x=span_x(0) + 1.5, y=y + 0.8, h=5.2)
    _fit_font(pdf, "B", 10.5)
    pdf.set_text_color(*_INK)
    pdf.set_xy(span_x(0) + 15.0, y + 1.8)
    pdf.cell(span_w(0, 5) - 16.0, 4.0, brand["name"].upper())
    _draw_box_cell(pdf, span_x(5), y, cols[5], h1, avg_100, style="B", size=10, align="C")
    _draw_box_cell(pdf, span_x(6), y, cols[6], h1, band_label, style="B", size=4.8, line_h=2.2, align="C", pad_x=0.3)
    _draw_box_cell(pdf, span_x(7), y, cols[7], h1, "Sl No", style="B", size=7.0)
    _draw_box_cell(pdf, span_x(8), y, span_w(8, 4), h1, candidate.candidate_id, size=7.5)
    pdf.set_y(y + h1)

    # Row 2: Company address | Date
    _draw_grid_row(
        pdf,
        cols,
        [
            {"colspan": 7, "text": f"{brand['company'].upper()}, {brand['address'].upper()}", "style": "B", "size": 6.8},
            {"colspan": 1, "text": "Date :", "style": "B", "size": 7.0},
            {"colspan": 4, "text": applied_on, "size": 7.0},
        ],
        line_h=3.0,
        pad_y=0.9,
        min_h=5.2,
    )

    # Row 3: Department banner
    _draw_grid_row(
        pdf,
        cols,
        [{"colspan": 12, "text": "Human Resource Department", "style": "B", "size": 8.5, "align": "C", "fill": _SHADE}],
        line_h=3.2,
        pad_y=0.8,
        min_h=5.2,
    )

    # Row 4: Title + Department
    _draw_grid_row(
        pdf,
        cols,
        [
            {"colspan": 9, "text": "Candidate Summary Sheet", "style": "B", "size": 8.8, "align": "C"},
            {"colspan": 1, "text": "Department", "style": "B", "size": 7.0},
            {"colspan": 2, "text": _raw_get(raw, "department") or _txt(candidate.department), "size": 7.0},
        ],
        line_h=3.2,
        pad_y=1.0,
        min_h=5.6,
    )

    # Name / Submitted / Location
    _draw_grid_row(
        pdf,
        cols,
        [
            {"colspan": 1, "text": "Name", "style": "B", "size": 7.0},
            {"colspan": 4, "text": candidate.full_name, "size": 7.2},
            {"colspan": 3, "text": "Application Submitted on:", "size": 6.7, "align": "R"},
            {"colspan": 1, "text": _short_date(applied_on) or applied_on, "style": "B", "size": 7.0, "align": "C"},
            {"colspan": 1, "text": "Location", "style": "B", "size": 7.0},
            {"colspan": 2, "text": _format_branch(_raw_get(raw, "branchLocation") or candidate.branch_location), "size": 7.0},
        ],
        line_h=3.0,
        pad_y=0.9,
        min_h=5.4,
    )

    # Post Applied / Source / Specify Source + Post Suitable / Age (Specify Source spans 2 rows on cols 10..11)
    post_applied = candidate.position_applied_for if candidate.position_applied_for and candidate.position_applied_for.lower() != "unknown" else ""
    post_suitable = _raw_get(raw, "positionSuitable")
    r_h1 = max(5.4, _measure_lines(pdf, span_w(1, 4), 3.0, post_applied, "", 7.0) * 3.0 + 1.8)
    r_h2 = max(5.4, _measure_lines(pdf, span_w(1, 4), 3.0, post_suitable, "", 7.0) * 3.0 + 1.8)
    y = pdf.get_y()
    _draw_box_cell(pdf, span_x(0), y, cols[0], r_h1, "Post Applied", style="B", size=7.0)
    _draw_box_cell(pdf, span_x(1), y, span_w(1, 4), r_h1, post_applied, size=7.0)
    _draw_box_cell(pdf, span_x(5), y, cols[5], r_h1, "Source", style="B", size=7.0)
    _draw_box_cell(pdf, span_x(6), y, span_w(6, 3), r_h1, source, size=7.0, align="C")
    _draw_box_cell(pdf, span_x(9), y, cols[9], r_h1, "Specify Source", style="B", size=7.0)
    _draw_box_cell(pdf, span_x(10), y, span_w(10, 2), r_h1 + r_h2, specify_source, size=7.0)

    y2 = y + r_h1
    _draw_box_cell(pdf, span_x(0), y2, cols[0], r_h2, "Post Suitable", style="B", size=7.0)
    _draw_box_cell(pdf, span_x(1), y2, span_w(1, 4), r_h2, post_suitable, size=7.0)
    _draw_box_cell(pdf, span_x(5), y2, cols[5], r_h2, "Age", style="B", size=7.0)
    _draw_box_cell(pdf, span_x(6), y2, span_w(6, 4), r_h2, age, size=7.0, align="C")
    pdf.set_y(y2 + r_h2)

    # Personal Details block with right-hand Photo box spanning the whole block cleanly
    y_pd = pdf.get_y()
    pd_row1_h = 5.4
    phone_text = ", ".join(phones)
    addr_lines = _measure_lines(pdf, span_w(1, 9 if is_fresher else 4), 2.9, address, "", 6.8)
    addr_h = max(7.0, addr_lines * 2.9 + 1.8)
    if is_fresher:
        contact_h = max(6.0, _measure_lines(pdf, span_w(1, 9), 3.0, phone_text, "", 7.0) * 3.0 + 1.8)
        total_pd_h = pd_row1_h + contact_h + addr_h
    else:
        exp_h1 = 5.2
        exp_h2 = 5.4
        contact_h = exp_h1 + exp_h2
        total_pd_h = pd_row1_h + contact_h + addr_h

    # Row 1: Personal Details | D.O.B
    _draw_box_cell(pdf, span_x(0), y_pd, span_w(0, 5), pd_row1_h, "Personal Details", style="B", size=7.2, align="C", fill=_SHADE)
    _draw_box_cell(pdf, span_x(5), y_pd, cols[5], pd_row1_h, "D.O.B", style="B", size=7.0)
    _draw_box_cell(pdf, span_x(6), y_pd, span_w(6, 4), pd_row1_h, _short_date(dob) or dob, size=7.0, align="C")
    # Photo cell spanning height of Personal Details
    photo_x, photo_w = span_x(10), span_w(10, 2)
    _draw_box_cell(pdf, photo_x, y_pd, photo_w, total_pd_h, "" if photo_io else "Photo", size=7.0, color=_MUTED, align="C")
    if photo_io:
        max_pw = photo_w - 2.4
        max_ph = total_pd_h - 2.4
        try:
            photo_io.seek(0)
            with Image.open(photo_io) as im:
                iw, ih = im.size
            scale = min(max_pw / max(iw, 1), max_ph / max(ih, 1))
            dw, dh = iw * scale, ih * scale
            ix = photo_x + (photo_w - dw) / 2.0
            iy = y_pd + (total_pd_h - dh) / 2.0
            photo_io.seek(0)
            pdf.image(photo_io, x=ix, y=iy, w=dw, h=dh)
        except Exception:
            pass

    y_c = y_pd + pd_row1_h
    if is_fresher:
        _draw_box_cell(pdf, span_x(0), y_c, cols[0], contact_h, "Contact No:", style="B", size=7.0)
        _draw_box_cell(pdf, span_x(1), y_c, span_w(1, 9), contact_h, phone_text, size=7.0)
        y_a = y_c + contact_h
        _draw_box_cell(pdf, span_x(0), y_a, cols[0], addr_h, "Contact Address", style="B", size=7.0)
        _draw_box_cell(pdf, span_x(1), y_a, span_w(1, 9), addr_h, address, size=6.8, line_h=2.9)
    else:
        _draw_box_cell(pdf, span_x(0), y_c, cols[0], contact_h, "Contact No:", style="B", size=7.0)
        _draw_box_cell(pdf, span_x(1), y_c, span_w(1, 4), contact_h, phone_text, size=7.0)
        _draw_box_cell(pdf, span_x(5), y_c, span_w(5, 3), exp_h1, "Experience", style="B", size=7.0, align="C", fill=_SHADE)
        _draw_box_cell(pdf, span_x(8), y_c, span_w(8, 2), exp_h1, "Years", style="B", size=7.0, align="C", fill=_SHADE)
        _draw_box_cell(pdf, span_x(5), y_c + exp_h1, span_w(5, 3), exp_h2, "Total Work Experience", style="B", size=6.8)
        _draw_box_cell(pdf, span_x(8), y_c + exp_h1, span_w(8, 2), exp_h2, total_exp, size=7.0, align="C")
        y_a = y_c + contact_h
        _draw_box_cell(pdf, span_x(0), y_a, cols[0], addr_h, "Contact Address", style="B", size=7.0)
        _draw_box_cell(pdf, span_x(1), y_a, span_w(1, 4), addr_h, address, size=6.8, line_h=2.9)
        _draw_box_cell(pdf, span_x(5), y_a, span_w(5, 3), addr_h, "Relevant Experience", style="I", size=6.8, fill=_SHADE)
        _draw_box_cell(pdf, span_x(8), y_a, span_w(8, 2), addr_h, relevant_exp, size=7.0, align="C")
    pdf.set_y(y_pd + total_pd_h)

    # Education & Family (3 rows)
    def occ(role_val: str, comp_val: str) -> str:
        return " - ".join(p for p in (role_val, comp_val) if p)

    _draw_grid_row(
        pdf,
        cols,
        [
            {"colspan": 1, "text": "Educational Qualification", "style": "B", "size": 6.6},
            {"colspan": 2, "text": degree_level, "size": 6.6},
            {"colspan": 2, "text": "Specialization", "style": "B", "size": 6.0},
            {"colspan": 3, "text": degree_spec, "size": 6.6},
            {"colspan": 1, "text": "Father's Occupation", "style": "B", "size": 6.2},
            {"colspan": 1, "text": occ(_raw_get(raw, "fatherOccupation"), _raw_get(raw, "fatherCompany")), "size": 6.5},
            {"colspan": 1, "text": "Sibling 1", "style": "B", "size": 5.0, "pad_x": 0.4},
            {"colspan": 1, "text": _sibling_occ(raw, 1), "size": 6.4},
        ],
        line_h=2.8,
        pad_y=0.9,
        min_h=6.2,
    )
    _draw_grid_row(
        pdf,
        cols,
        [
            {"colspan": 1, "text": "Educational Qualification", "style": "B", "size": 6.6},
            {"colspan": 2, "text": "Plus Two", "size": 6.6},
            {"colspan": 2, "text": "Specialization", "style": "B", "size": 6.0},
            {"colspan": 3, "text": plus_two_spec, "size": 6.6},
            {"colspan": 1, "text": "Mother's Occupation", "style": "B", "size": 6.2},
            {"colspan": 1, "text": occ(_raw_get(raw, "motherOccupation"), _raw_get(raw, "motherCompany")), "size": 6.5},
            {"colspan": 1, "text": "Sibling 2", "style": "B", "size": 5.0, "pad_x": 0.4},
            {"colspan": 1, "text": _sibling_occ(raw, 2), "size": 6.4},
        ],
        line_h=2.8,
        pad_y=0.9,
        min_h=6.2,
    )
    _draw_grid_row(
        pdf,
        cols,
        [
            {"colspan": 1, "text": "Computer Knowledge", "style": "B", "size": 6.6},
            {"colspan": 2, "text": _raw_get(raw, "computerKnowledge") or _computer_knowledge(raw), "size": 6.4},
            {"colspan": 2, "text": "Driving Licence", "style": "B", "size": 6.1},
            {"colspan": 3, "text": _raw_get(raw, "drivingLicence") or _driving_licence(raw), "size": 6.4},
            {"colspan": 1, "text": "Spouse Occupation", "style": "B", "size": 6.2},
            {"colspan": 1, "text": occ(_raw_get(raw, "spouseOccupation"), _raw_get(raw, "spouseCompany")), "size": 6.5},
            {"colspan": 1, "text": "Sibling 3", "style": "B", "size": 5.0, "pad_x": 0.4},
            {"colspan": 1, "text": _sibling_occ(raw, 3), "size": 6.4},
        ],
        line_h=2.8,
        pad_y=0.9,
        min_h=6.2,
    )

    # Score Board header
    _draw_grid_row(
        pdf,
        cols,
        [{"colspan": 12, "text": "SCORE BOARD / TEST RESULTS (% Wise)", "style": "B", "size": 7.6, "align": "C", "fill": _SHADE}],
        line_h=3.0,
        pad_y=0.8,
        min_h=5.0,
    )

    # Score Board 3 rows (Technical spans 2, Total Average spans 3)
    y_sb = pdf.get_y()
    sb_h = 5.2
    _draw_box_cell(pdf, span_x(0), y_sb, span_w(0, 2), sb_h * 2, "Technical Test Result", style="B", size=7.0, align="C")
    _draw_box_cell(pdf, span_x(2), y_sb, cols[2], sb_h * 2, tech_res, size=7.0, align="R")
    _draw_box_cell(pdf, span_x(3), y_sb, span_w(3, 3), sb_h * 3, "TOTAL AVERAGE", style="B", size=7.2, align="C")
    _draw_box_cell(pdf, span_x(6), y_sb, span_w(6, 3), sb_h * 3, avg_100, style="B", size=11.5, align="C")
    _draw_box_cell(pdf, span_x(9), y_sb, cols[9], sb_h, "1st Interview", size=6.8)
    _draw_box_cell(pdf, span_x(10), y_sb, span_w(10, 2), sb_h, iv_date[0], size=6.8)

    _draw_box_cell(pdf, span_x(9), y_sb + sb_h, cols[9], sb_h, "2nd Interview", size=6.8)
    _draw_box_cell(pdf, span_x(10), y_sb + sb_h, span_w(10, 2), sb_h, iv_date[1], size=6.8)

    _draw_box_cell(pdf, span_x(0), y_sb + sb_h * 2, span_w(0, 2), sb_h, "Department Test Result", style="B", size=7.0, align="C")
    _draw_box_cell(pdf, span_x(2), y_sb + sb_h * 2, cols[2], sb_h, dept_res, size=7.0, align="R")
    _draw_box_cell(pdf, span_x(9), y_sb + sb_h * 2, cols[9], sb_h, "3rd Interview", size=6.8)
    _draw_box_cell(pdf, span_x(10), y_sb + sb_h * 2, span_w(10, 2), sb_h, iv_date[2], size=6.8)
    pdf.set_y(y_sb + sb_h * 3)

    # Employment Record header + 2-row subheader
    _draw_grid_row(
        pdf,
        cols,
        [{"colspan": 12, "text": "Employment Record", "style": "B", "size": 7.6, "align": "C", "fill": _SHADE}],
        line_h=3.0,
        pad_y=0.8,
        min_h=5.0,
    )
    y_er = pdf.get_y()
    er_h1, er_h2 = 4.6, 4.4
    _draw_box_cell(pdf, span_x(0), y_er, cols[0], er_h1 + er_h2, "Organisation", style="B", size=7.0, align="C")
    _draw_box_cell(pdf, span_x(1), y_er, span_w(1, 2), er_h1, "Period", style="B", size=7.0, align="C")
    _draw_box_cell(pdf, span_x(1), y_er + er_h1, cols[1], er_h2, "From", style="B", size=6.8, align="C")
    _draw_box_cell(pdf, span_x(2), y_er + er_h1, cols[2], er_h2, "To", style="B", size=6.8, align="C")
    _draw_box_cell(pdf, span_x(3), y_er, cols[3], er_h1 + er_h2, "No: of Years", style="B", size=6.6, align="C", line_h=2.7)
    _draw_box_cell(pdf, span_x(4), y_er, span_w(4, 2), er_h1 + er_h2, "Designation", style="B", size=7.0, align="C")
    _draw_box_cell(pdf, span_x(6), y_er, span_w(6, 3), er_h1 + er_h2, "Reason for Resignation", style="B", size=6.8, align="C")
    _draw_box_cell(pdf, span_x(9), y_er, cols[9], er_h1 + er_h2, "Total Salary", style="B", size=7.0, align="C")
    _draw_box_cell(pdf, span_x(10), y_er, span_w(10, 2), er_h1 + er_h2, "Category", style="B", size=7.0, align="C")
    pdf.set_y(y_er + er_h1 + er_h2)

    if is_fresher:
        _draw_grid_row(
            pdf,
            cols,
            [{"colspan": 12, "text": "Fresher - No Prior Employment Record", "style": "I", "size": 7.0, "align": "C", "color": _MUTED}],
            min_h=6.5,
        )
    else:
        padded_jobs = jobs + [{"company": "", "position": "", "fromDate": "", "toDate": "", "salary": "", "reason": ""}] * (3 - len(jobs))
        for j in padded_jobs:
            yrs = _years_between(j.get("fromDate"), j.get("toDate")) if j.get("company") else ""
            _draw_grid_row(
                pdf,
                cols,
                [
                    {"colspan": 1, "text": j.get("company", ""), "size": 6.7},
                    {"colspan": 1, "text": _short_date(j.get("fromDate")) or j.get("fromDate", ""), "size": 6.6, "align": "C"},
                    {"colspan": 1, "text": _short_date(j.get("toDate")) or j.get("toDate", ""), "size": 6.6, "align": "C"},
                    {"colspan": 1, "text": yrs, "size": 6.7, "align": "C"},
                    {"colspan": 2, "text": j.get("position", ""), "size": 6.7},
                    {"colspan": 3, "text": j.get("reason", ""), "size": 6.6},
                    {"colspan": 1, "text": j.get("salary", ""), "size": 6.7},
                    {"colspan": 2, "text": "", "size": 6.7},
                ],
                line_h=2.8,
                pad_y=0.9,
                min_h=6.6,
            )

    # Salary Summary (4 rows)
    y_sal = pdf.get_y()
    sal_h = 5.0
    _draw_box_cell(pdf, span_x(0), y_sal, cols[0], sal_h, "Current Salary", style="B", size=6.8)
    _draw_box_cell(pdf, span_x(1), y_sal, span_w(1, 2), sal_h, current_sal, size=6.8)
    _draw_box_cell(pdf, span_x(3), y_sal, span_w(3, 3), sal_h, "Remarks", size=6.8)
    _draw_box_cell(pdf, span_x(6), y_sal, span_w(6, 3), sal_h, "Expected Salary", size=6.8)
    _draw_box_cell(pdf, span_x(9), y_sal, cols[9], sal_h, expected_sal, size=6.8)
    _draw_box_cell(pdf, span_x(10), y_sal, span_w(10, 2), sal_h * 4, "")

    sal_rows = [
        ("Incentive", _fmt_num(inc) or "0", "Incentive", _raw_get(raw, "expectedIncentive") or "0", ""),
        ("Others", _fmt_num(oth) or "0", "Others", _raw_get(raw, "expectedOthers") or "0", ""),
        ("Total", cur_total, "Total", expected_sal, "B"),
    ]
    _draw_box_cell(pdf, span_x(3), y_sal + sal_h, span_w(3, 3), sal_h * 3, "")
    for offset, (l1, v1, l2, v2, st) in enumerate(sal_rows, start=1):
        ry = y_sal + sal_h * offset
        _draw_box_cell(pdf, span_x(0), ry, cols[0], sal_h, l1, style="B", size=6.8)
        _draw_box_cell(pdf, span_x(1), ry, span_w(1, 2), sal_h, v1, style=st, size=6.8)
        _draw_box_cell(pdf, span_x(6), ry, span_w(6, 3), sal_h, l2, size=6.8)
        _draw_box_cell(pdf, span_x(9), ry, cols[9], sal_h, v2, style=st, size=6.8)
    pdf.set_y(y_sal + sal_h * 4)

    # Interview Comments header
    _draw_grid_row(
        pdf,
        cols,
        [
            {"colspan": 1, "text": "", "style": "B", "size": 7.0},
            {"colspan": 3, "text": "Name", "style": "B", "size": 7.0, "align": "C"},
            {"colspan": 6, "text": "Remarks", "style": "B", "size": 7.0, "align": "C"},
            {"colspan": 1, "text": "Grade", "style": "B", "size": 5.4, "align": "C", "pad_x": 0.4},
            {"colspan": 1, "text": "Marks", "style": "B", "size": 6.8, "align": "C"},
        ],
        line_h=3.0,
        pad_y=0.7,
        min_h=5.2,
    )

    # Interview Comments rows (Interview Comments spans all visible_rounds)
    row_heights: list[float] = []
    min_iv_h = 7.2 if visible_rounds > 3 else 8.4
    for i in range(visible_rounds):
        lh = max(
            _measure_lines(pdf, span_w(1, 3), 2.9, iv_interviewer[i], "", 6.7),
            _measure_lines(pdf, span_w(4, 6), 2.9, iv_remarks[i], "", 6.7),
        )
        row_heights.append(max(min_iv_h, lh * 2.9 + 1.8))

    if pdf.get_y() + sum(row_heights) > pdf.page_break_trigger:
        pdf.add_page()
    y_iv = pdf.get_y()
    _draw_box_cell(pdf, span_x(0), y_iv, cols[0], sum(row_heights), "Interview Comments", style="B", size=7.0)
    cur_y = y_iv
    for i in range(visible_rounds):
        rh = row_heights[i]
        sc = iv_score[i]
        has_sc = sc is not None and sc > 0
        _draw_box_cell(pdf, span_x(1), cur_y, span_w(1, 3), rh, iv_interviewer[i], size=6.7, line_h=2.9)
        _draw_box_cell(pdf, span_x(4), cur_y, span_w(4, 6), rh, iv_remarks[i], size=6.7, line_h=2.9)
        _draw_box_cell(pdf, span_x(10), cur_y, cols[10], rh, _grade_from_ten(sc) if has_sc else "", size=7.0, align="C")
        _draw_box_cell(pdf, span_x(11), cur_y, cols[11], rh, _fmt_num(sc) if has_sc else "", style="B", size=7.0, align="C")
        cur_y += rh
    pdf.set_y(cur_y)

    # Joining Time & Total Marks
    _draw_grid_row(
        pdf,
        cols,
        [
            {"colspan": 1, "text": "Joining Time", "style": "B", "size": 7.0},
            {"colspan": 2, "text": joining_days, "style": "B", "size": 7.0, "align": "C"},
            {"colspan": 1, "text": "Days", "style": "B", "size": 6.8},
            {"colspan": 6, "text": ""},
            {"colspan": 1, "text": "Total", "size": 5.8, "align": "C"},
            {"colspan": 1, "text": total_marks_10, "style": "B", "size": 7.2, "align": "C"},
        ],
        line_h=3.0,
        pad_y=0.9,
        min_h=5.4,
    )

    # Offer Milestones row
    ms_h = 15.0
    if pdf.get_y() + ms_h > pdf.page_break_trigger:
        pdf.add_page()
    y_ms = pdf.get_y()

    def draw_ms_box(x: float, w: float, label: str, checked: bool, label_size: float = 5.8) -> None:
        _draw_box_cell(pdf, x, y_ms, w, ms_h, label, style="B", size=label_size, line_h=2.1, align="C", valign="T", pad_x=0.4, pad_y=0.9)
        _draw_checkbox(pdf, x + (w - 3.2) / 2.0, y_ms + ms_h - 4.0, 3.2, checked)

    draw_ms_box(span_x(0), cols[0], "Offer Letter Issued", offer_letter_issued)
    draw_ms_box(span_x(1), span_w(1, 3), "Offer Communication Message", offer_comm_msg)

    # Offer Communicated Call split cell
    call_x, call_w = span_x(4), span_w(4, 4)
    _draw_box_cell(pdf, call_x, y_ms, call_w, 4.4, "Offer Communicated Call", style="B", size=5.8, align="C", pad_y=0.6)
    half_w = call_w / 2.0
    _draw_box_cell(pdf, call_x, y_ms + 4.4, half_w, ms_h - 4.4, "Accepted", style="B", size=5.6, align="C", valign="T", pad_y=0.7)
    _draw_checkbox(pdf, call_x + (half_w - 3.0) / 2.0, y_ms + ms_h - 3.8, 3.0, offer_call_acc)
    _draw_box_cell(pdf, call_x + half_w, y_ms + 4.4, half_w, ms_h - 4.4, "Rejected", style="B", size=5.6, align="C", valign="T", pad_y=0.7)
    _draw_checkbox(pdf, call_x + half_w + (half_w - 3.0) / 2.0, y_ms + ms_h - 3.8, 3.0, offer_call_rej)

    draw_ms_box(span_x(8), span_w(8, 2), "Document Carry Message", doc_carry)
    draw_ms_box(span_x(10), cols[10], "Follow Up\nCall (N-1)", follow_up_call, label_size=4.6)
    _draw_box_cell(pdf, span_x(11), y_ms, cols[11], ms_h, "Date Of\nJoining", style="B", size=5.6, line_h=2.3, align="C", valign="T", pad_x=0.6, pad_y=1.0)
    _fit_font(pdf, "B", 6.2)
    pdf.set_xy(span_x(11) + 0.5, y_ms + ms_h - 4.2)
    pdf.cell(cols[11] - 1.0, 3.2, doj or "-", align="C")

    return bytes(pdf.output())


def _draw_tick_inline(pdf: _DocPDF, x: float, y: float, state: bool | None) -> None:
    _fit_font(pdf, "", 8.0)
    pdf.set_text_color(*_INK)
    pdf.set_xy(x, y)
    pdf.cell(7.0, 4.0, "Yes")
    _draw_checkbox(pdf, x + 6.8, y + 0.5, 3.0, state is True)
    pdf.set_xy(x + 11.5, y)
    pdf.cell(6.0, 4.0, "No")
    _draw_checkbox(pdf, x + 17.5, y + 0.5, 3.0, state is False)


def _draw_section_bar(
    pdf: _DocPDF,
    title: str,
    accent: tuple[int, int, int],
    width: float = 190.0,
    *,
    min_following_h: float = 14.0,
) -> None:
    if pdf.get_y() + 6.4 + min_following_h > pdf.page_break_trigger:
        pdf.add_page()
    y = pdf.get_y()
    _draw_box_cell(
        pdf,
        pdf.l_margin,
        y,
        width,
        6.4,
        title.upper(),
        style="B",
        size=8.8,
        align="C",
        fill=accent,
        color=(255, 255, 255),
    )
    pdf.set_y(y + 6.4)


def generate_application_pdf(
    candidate: Candidate,
    evaluations: list[Evaluation] | None = None,
) -> bytes:
    """Render the complete Interview Application Form (plus evaluations if any) to A4 PDF."""
    profile = getattr(candidate, "profile", None)
    raw: dict[str, Any] = dict(getattr(profile, "raw_data", None) or {})
    brand = _brand_meta(candidate.brand)
    evals = list(evaluations or [])
    photo_io = _load_photo_bytes(getattr(profile, "photo_url", None))

    pdf = _DocPDF(margin=10.0, footer_label=f"{candidate.candidate_id} - {candidate.full_name}")
    pdf.add_page()

    # Header block: Logo | Company info | Candidate ID box
    y0 = 10.0
    if os.path.isfile(brand["logo"]):
        pdf.image(brand["logo"], x=10.0, y=y0 + 1.0, h=12.0)

    _fit_font(pdf, "B", 13.0)
    pdf.set_text_color(*_INK)
    pdf.set_xy(42.0, y0)
    pdf.cell(112.0, 5.5, brand["company"].upper(), align="C", new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    _fit_font(pdf, "", 8.2)
    pdf.set_text_color(*_MUTED)
    pdf.set_x(42.0)
    pdf.cell(112.0, 4.0, brand["address"], align="C", new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    pdf.set_x(42.0)
    pdf.cell(112.0, 4.0, brand["contact"], align="C")

    _fit_font(pdf, "B", 7.0)
    pdf.set_text_color(*_MUTED)
    pdf.set_xy(160.0, y0)
    pdf.cell(40.0, 3.6, "CANDIDATE ID", align="R")
    _draw_box_cell(
        pdf,
        162.0,
        y0 + 4.0,
        38.0,
        7.5,
        candidate.candidate_id,
        style="B",
        size=10.5,
        align="C",
        color=brand["accent"],
    )

    line_y = y0 + 15.0
    pdf.set_draw_color(*brand["accent"])
    pdf.set_line_width(0.6)
    pdf.line(10.0, line_y, 200.0, line_y)
    pdf.set_draw_color(30, 41, 59)
    pdf.set_line_width(0.25)

    pdf.set_y(line_y + 1.0)
    _draw_box_cell(
        pdf,
        10.0,
        pdf.get_y(),
        190.0,
        7.2,
        "INTERVIEW APPLICATION FORM",
        style="B",
        size=10.5,
        align="C",
        fill=brand["tint"],
        color=brand["accent"],
    )
    pdf.set_y(pdf.get_y() + 8.6)

    # Opening metadata table
    applied = raw.get("appliedDate") or candidate.pre_form_submitted_at or candidate.applied_at or candidate.created_at
    pos = candidate.position_applied_for if candidate.position_applied_for and candidate.position_applied_for.lower() != "unknown" else _raw_get(raw, "positionAppliedFor")
    branch_name = _format_branch(_raw_get(raw, "branchName") or candidate.branch_location)
    mobile = _raw_get(raw, "contactNumber", "mobileNumber", "mobile") or _txt(candidate.phone)
    email = _raw_get(raw, "emailId") or _txt(candidate.email)
    opening_type = _txt(candidate.opening_type)

    y_op = pdf.get_y()
    _draw_box_cell(pdf, 10.0, y_op, 190.0, 6.4, "Type of opening:", style="B", size=8.2)
    _fit_font(pdf, "", 8.2)
    pdf.set_xy(40.0, y_op + 1.3)
    pdf.cell(22.0, 3.8, "New Opening")
    _draw_checkbox(pdf, 61.0, y_op + 1.7, 3.0, opening_type == "New opening")
    pdf.set_xy(68.0, y_op + 1.3)
    pdf.cell(22.0, 3.8, "Replacement")
    _draw_checkbox(pdf, 89.0, y_op + 1.7, 3.0, opening_type == "Replacement")
    pdf.set_y(y_op + 6.4)

    _draw_grid_row(
        pdf,
        [95.0, 95.0],
        [
            {"text": f"Mobile Number:  {mobile}", "size": 8.4},
            {"text": f"Date of Application:  {_fmt_date(applied)}", "size": 8.4},
        ],
        min_h=6.4,
    )
    pos_line = f"{pos}  (Branch: {branch_name})" if pos and branch_name else pos or branch_name
    _draw_grid_row(
        pdf,
        [95.0, 95.0],
        [
            {"text": f"Position Applied For:  {pos_line}", "size": 8.4},
            {"text": f"Position Suitable:  {_raw_get(raw, 'positionSuitable')}", "size": 8.4},
        ],
        min_h=6.4,
    )
    pdf.ln(2.5)

    # 1. Personal Data
    _draw_section_bar(pdf, "1. Personal Data", brand["accent"])
    same_addr = bool(raw.get("sameAsPermanent"))
    perm_lines = "\n".join(
        [
            f"House Name: {_raw_get(raw, 'permHouseName')}",
            f"Post Office: {_raw_get(raw, 'permPostOffice')}",
            f"Landmark: {_raw_get(raw, 'permLandmark')}",
            f"District: {_raw_get(raw, 'permDistrict')}",
            f"Pincode: {_raw_get(raw, 'permPinCode')}",
        ]
    )
    pres_prefix = "perm" if same_addr else "pres"
    pres_lines = "\n".join(
        [
            f"House Name: {_raw_get(raw, f'{pres_prefix}HouseName')}",
            f"Post Office: {_raw_get(raw, f'{pres_prefix}PostOffice')}",
            f"Landmark: {_raw_get(raw, f'{pres_prefix}Landmark')}",
            f"District: {_raw_get(raw, f'{pres_prefix}District')}",
            f"Pincode: {_raw_get(raw, f'{pres_prefix}PinCode')}",
        ]
    )
    drive_types = ", ".join(
        label
        for key, label in (("drive2Wheeler", "2W"), ("drive3Wheeler", "3W"), ("drive4Wheeler", "4W"), ("driveHeavy", "Heavy"))
        if raw.get(key)
    )
    name_aadhaar = _raw_get(raw, "nameAadhaar")
    personal_lines = [
        f"Full Name: {candidate.full_name}",
    ]
    if name_aadhaar and name_aadhaar != candidate.full_name:
        personal_lines.append(f"Name as per Aadhaar: {name_aadhaar}")
    personal_lines.extend(
        [
            f"Age: {_raw_get(raw, 'age') or _age_from_dob(_raw_get(raw, 'dateOfBirth'))}   |   DOB: {_fmt_date(_raw_get(raw, 'dateOfBirth'))}   |   Gender: {_raw_get(raw, 'gender')}   |   Blood Group: {_raw_get(raw, 'bloodGroup')}",
            f"Height: {_raw_get(raw, 'height')}   |   Weight: {_raw_get(raw, 'weight')}   |   Marital Status: {_raw_get(raw, 'maritalStatus')}   |   Religion & Caste: {_raw_get(raw, 'religionCaste')}",
            f"Languages - Read: {_raw_get(raw, 'languagesRead')}   |   Write: {_raw_get(raw, 'languagesWrite')}",
            f"Languages - Speak: {_raw_get(raw, 'languagesSpeak')}   |   Other: {_raw_get(raw, 'languagesOther')}",
            f"Driving Licence: {_driving_licence(raw)}" + (f" ({drive_types})" if drive_types and drive_types not in _driving_licence(raw) else ""),
        ]
    )
    left_summary = "\n".join(personal_lines)
    summary_lines = _measure_lines(pdf, 146.0, 4.1, left_summary, "", 8.2)
    addr_h = max(
        _measure_lines(pdf, 73.0, 3.8, perm_lines, "", 7.9),
        _measure_lines(pdf, 73.0, 3.8, pres_lines, "", 7.9),
    ) * 3.8 + 7.5
    top_h = max(24.0, summary_lines * 4.1 + 3.0)
    pd_total_h = max(46.0, top_h + addr_h)

    if pdf.get_y() + pd_total_h > pdf.page_break_trigger:
        pdf.add_page()
    y_pd = pdf.get_y()
    _draw_box_cell(pdf, 10.0, y_pd, 146.0, top_h, left_summary, size=8.2, line_h=4.1, valign="T", pad_y=1.5)
    _draw_box_cell(pdf, 10.0, y_pd + top_h, 73.0, pd_total_h - top_h, f"Permanent Address\n{perm_lines}", size=7.9, line_h=3.8, valign="T", pad_y=1.4)
    _draw_box_cell(pdf, 83.0, y_pd + top_h, 73.0, pd_total_h - top_h, f"Present Address\n{pres_lines}", size=7.9, line_h=3.8, valign="T", pad_y=1.4)

    _draw_box_cell(pdf, 156.0, y_pd, 44.0, pd_total_h, "" if photo_io else "Photo", size=8.0, color=_MUTED, align="C")
    if photo_io:
        try:
            photo_io.seek(0)
            with Image.open(photo_io) as im:
                iw, ih = im.size
            scale = min(38.0 / max(iw, 1), (pd_total_h - 6.0) / max(ih, 1))
            dw, dh = iw * scale, ih * scale
            photo_io.seek(0)
            pdf.image(photo_io, x=156.0 + (44.0 - dw) / 2.0, y=y_pd + 3.0, w=dw, h=dh)
        except Exception:
            pass
    pdf.set_y(y_pd + pd_total_h + 2.5)

    # Educational Qualification
    _draw_section_bar(pdf, "Educational Qualification", brand["accent"])
    edu_cols = [34.0, 58.0, 38.0, 18.0, 22.0, 20.0]
    _draw_grid_row(
        pdf,
        edu_cols,
        [
            {"text": "Qualification", "style": "B", "align": "C", "fill": _SHADE},
            {"text": "School / College", "style": "B", "align": "C", "fill": _SHADE},
            {"text": "Course", "style": "B", "align": "C", "fill": _SHADE},
            {"text": "Marks", "style": "B", "align": "C", "fill": _SHADE},
            {"text": "Passing Year", "style": "B", "align": "C", "fill": _SHADE},
            {"text": "Mode", "style": "B", "align": "C", "fill": _SHADE},
        ],
        default_size=7.9,
        min_h=5.8,
    )
    edu_rows = [
        ("10th", _raw_get(raw, "class10School"), _raw_get(raw, "class10Board"), _raw_get(raw, "class10Percentage"), _raw_get(raw, "class10PassingYear"), _raw_get(raw, "class10Mode")),
        ("12th", _raw_get(raw, "class12School"), _raw_get(raw, "class12Stream"), _raw_get(raw, "class12Percentage"), _raw_get(raw, "class12PassingYear"), _raw_get(raw, "class12Mode")),
    ]
    if any(_raw_get(raw, k) for k in ("gradCollege", "gradCourse", "gradStream", "gradPercentage")):
        edu_rows.append(("Graduation / Diploma", _raw_get(raw, "gradCollege"), " - ".join(p for p in (_raw_get(raw, "gradCourse"), _raw_get(raw, "gradStream")) if p), _raw_get(raw, "gradPercentage"), _raw_get(raw, "gradPassingYear"), _raw_get(raw, "gradMode")))
    if any(_raw_get(raw, k) for k in ("postGradCollege", "postGradCourse", "postGradStream", "postGradPercentage")):
        edu_rows.append(("Post-Graduation", _raw_get(raw, "postGradCollege"), " - ".join(p for p in (_raw_get(raw, "postGradCourse"), _raw_get(raw, "postGradStream")) if p), _raw_get(raw, "postGradPercentage"), _raw_get(raw, "postGradPassingYear"), _raw_get(raw, "postGradMode")))
    for q_label, school, course, marks, yr, mode in edu_rows:
        _draw_grid_row(
            pdf,
            edu_cols,
            [
                {"text": q_label, "style": "B"},
                {"text": school},
                {"text": course},
                {"text": marks, "align": "C"},
                {"text": yr, "align": "C"},
                {"text": mode, "align": "C"},
            ],
            default_size=7.9,
            min_h=5.8,
        )
    comp_text = ", ".join(
        p for p in (
            "MS Word" if raw.get("compWord") else "",
            "MS Excel" if raw.get("compExcel") else "",
            "PowerPoint" if raw.get("compPowerPoint") else "",
            "Tally" if raw.get("compTally") else "",
            "Other" if raw.get("compOther") else "",
        ) if p
    )
    _draw_grid_row(pdf, [190.0], [{"text": f"Computer Knowledge:  {comp_text}"}], default_size=8.1, min_h=5.8)
    if _txt(raw.get("softwareCerts")):
        _draw_grid_row(pdf, [190.0], [{"text": f"Other Software / Certifications:  {_txt(raw.get('softwareCerts'))}"}], default_size=8.1, min_h=5.8)
    pdf.ln(2.5)

    # Family Details
    family_rows: list[tuple[str, str, str, str, str, str]] = []
    if isinstance(raw.get("familyMembers"), list) and raw["familyMembers"]:
        for m in raw["familyMembers"]:
            if isinstance(m, dict) and _txt(m.get("name")):
                family_rows.append((_txt(m.get("relation")) or "Family Member", _txt(m.get("name")), _txt(m.get("age")), _txt(m.get("occupation")), _txt(m.get("company")), _txt(m.get("phone"))))
    else:
        for rel, n_k, a_k, o_k, c_k, p_k in (
            ("Father", "fatherName", "fatherAge", "fatherOccupation", "fatherCompany", "fatherPhone"),
            ("Mother", "motherName", "motherAge", "motherOccupation", "motherCompany", "motherPhone"),
            ("Spouse", "spouseName", "spouseAge", "spouseOccupation", "spouseCompany", "spousePhone"),
        ):
            if _raw_get(raw, n_k):
                family_rows.append((rel, _raw_get(raw, n_k), _raw_get(raw, a_k), _raw_get(raw, o_k), _raw_get(raw, c_k), _raw_get(raw, p_k)))
        for idx in (1, 2, 3):
            if _raw_get(raw, f"sibling{idx}Name"):
                family_rows.append((
                    _raw_get(raw, f"sibling{idx}Relation") or f"Sibling {idx}",
                    _raw_get(raw, f"sibling{idx}Name"),
                    _raw_get(raw, f"sibling{idx}Age"),
                    _raw_get(raw, f"sibling{idx}Occupation"),
                    _raw_get(raw, f"sibling{idx}Company"),
                    _raw_get(raw, f"sibling{idx}Phone"),
                ))

    if family_rows:
        _draw_section_bar(pdf, "Family Details", brand["accent"])
        fam_cols = [28.0, 42.0, 14.0, 32.0, 44.0, 30.0]
        _draw_grid_row(
            pdf,
            fam_cols,
            [
                {"text": "Relationship", "style": "B", "align": "C", "fill": _SHADE},
                {"text": "Name", "style": "B", "align": "C", "fill": _SHADE},
                {"text": "Age", "style": "B", "align": "C", "fill": _SHADE},
                {"text": "Occupation", "style": "B", "align": "C", "fill": _SHADE},
                {"text": "Company / School", "style": "B", "align": "C", "fill": _SHADE},
                {"text": "Mobile", "style": "B", "align": "C", "fill": _SHADE},
            ],
            default_size=7.9,
            min_h=5.8,
        )
        for rel, fn, fa, fo, fc, fp in family_rows:
            _draw_grid_row(
                pdf,
                fam_cols,
                [
                    {"text": rel},
                    {"text": fn},
                    {"text": fa, "align": "C"},
                    {"text": fo},
                    {"text": fc},
                    {"text": fp},
                ],
                default_size=7.8,
                min_h=5.8,
            )
        pdf.ln(2.5)

    # 2. Employment Record
    _draw_section_bar(pdf, "2. Employment Record", brand["accent"])
    prev_exp_bool = _as_bool(raw.get("previousExperience"))
    _draw_grid_row(
        pdf,
        [75.0, 58.0, 57.0],
        [
            {"text": f"Previous Experience:  {'Yes' if prev_exp_bool is True else 'No' if prev_exp_bool is False else ''}"},
            {"text": f"Total Experience:  {_raw_get(raw, 'totalExperience') or _txt(candidate.experience)}"},
            {"text": f"Expected Salary:  {_raw_get(raw, 'expectedSalary')}"},
        ],
        default_size=8.1,
        min_h=5.8,
    )
    jobs = _previous_jobs(raw, candidate)
    if jobs:
        job_cols = [10.0, 42.0, 24.0, 32.0, 20.0, 20.0, 18.0, 24.0]
        _draw_grid_row(
            pdf,
            job_cols,
            [
                {"text": "#", "style": "B", "align": "C", "fill": _SHADE},
                {"text": "Company", "style": "B", "align": "C", "fill": _SHADE},
                {"text": "Position", "style": "B", "align": "C", "fill": _SHADE},
                {"text": "Reporting Person", "style": "B", "align": "C", "fill": _SHADE},
                {"text": "From", "style": "B", "align": "C", "fill": _SHADE},
                {"text": "To", "style": "B", "align": "C", "fill": _SHADE},
                {"text": "Salary", "style": "B", "align": "C", "fill": _SHADE},
                {"text": "Reason", "style": "B", "align": "C", "fill": _SHADE},
            ],
            default_size=7.4,
            min_h=5.6,
        )
        for idx, job in enumerate(jobs, start=1):
            rep = "\n".join(p for p in (job["reporting"], job["reportingDesignation"], f"Ph: {job['reportingPhone']}" if job["reportingPhone"] else "") if p)
            _draw_grid_row(
                pdf,
                job_cols,
                [
                    {"text": str(idx), "align": "C"},
                    {"text": job["company"]},
                    {"text": job["position"]},
                    {"text": rep},
                    {"text": _fmt_date(job["fromDate"]), "align": "C"},
                    {"text": _fmt_date(job["toDate"]), "align": "C"},
                    {"text": job["salary"], "align": "C"},
                    {"text": job["reason"]},
                ],
                default_size=7.4,
                line_h=3.3,
                min_h=5.8,
            )

    _draw_grid_row(pdf, [190.0], [{"text": f"Source of Opening:  {_raw_get(raw, 'sourceOfOpening') or _format_source(_txt(candidate.source))}"}], default_size=8.0, min_h=5.6)
    if _raw_get(raw, "referredBy"):
        _draw_grid_row(pdf, [190.0], [{"text": f"Referred by / Friend / Relative at {brand['name']}:  {_raw_get(raw, 'referredBy')}"}], default_size=8.0, min_h=5.6)
    _draw_grid_row(pdf, [190.0], [{"text": f"Preferred Branches:  {_raw_get(raw, 'preferredRegion')}"}], default_size=8.0, min_h=5.6)
    _draw_grid_row(pdf, [190.0], [{"text": f"When can you join if selected?  {_fmt_date(raw.get('expectedJoiningDate')) or _raw_get(raw, 'expectedJoiningDate')}"}], default_size=8.0, min_h=5.6)
    pdf.ln(2.5)

    # Additional Information
    if _raw_get(raw, "achievements") or _raw_get(raw, "hobbies"):
        _draw_section_bar(pdf, "Additional Information", brand["accent"])
        if _raw_get(raw, "achievements"):
            _draw_grid_row(pdf, [36.0, 154.0], [{"text": "Achievements", "style": "B"}, {"text": _raw_get(raw, "achievements")}], default_size=8.0, min_h=5.8)
        if _raw_get(raw, "hobbies"):
            _draw_grid_row(pdf, [36.0, 154.0], [{"text": "Hobbies", "style": "B"}, {"text": _raw_get(raw, "hobbies")}], default_size=8.0, min_h=5.8)
        pdf.ln(2.5)

    # 3. General Information
    _draw_section_bar(pdf, "3. General Information", brand["accent"], min_following_h=30.0)
    general_qs = [
        ("a. Terminated / asked to resign from previous job?", _as_bool(raw.get("prevTerminated"))),
        ("b. History of nervous disorder?", _as_bool(raw.get("nervousDisorder"))),
        ("c. Physical disabilities?", _as_bool(raw.get("physicalDisability"))),
        ("d. Eye / colour / night blindness?", _as_bool(raw.get("eyeVision"))),
        ("e. Convicted of crime other than minor offence?", _as_bool(raw.get("criminalConviction"))),
    ]
    for q_label, ans in general_qs:
        if pdf.get_y() + 6.0 > pdf.page_break_trigger:
            pdf.add_page()
        yq = pdf.get_y()
        _draw_box_cell(pdf, 10.0, yq, 146.0, 5.8, q_label, size=8.0)
        _draw_box_cell(pdf, 156.0, yq, 44.0, 5.8, "")
        _draw_tick_inline(pdf, 166.0, yq + 0.9, ans)
        pdf.set_y(yq + 5.8)
    if _raw_get(raw, "medicalRemarks"):
        _draw_grid_row(pdf, [190.0], [{"text": f"Medical remarks:  {_raw_get(raw, 'medicalRemarks')}"}], default_size=8.0, min_h=5.8)
    pdf.ln(2.5)

    # Reference Details
    if _raw_get(raw, "refName") or _raw_get(raw, "refContactNumber") or raw.get("hasReference"):
        _draw_section_bar(pdf, "Reference Details", brand["accent"])
        _draw_grid_row(
            pdf,
            [52.0, 46.0, 46.0, 46.0],
            [
                {"text": f"Name: {_raw_get(raw, 'refName')}"},
                {"text": f"Role: {_raw_get(raw, 'refRole')}"},
                {"text": f"Panchayat: {_raw_get(raw, 'refPanchayat')}"},
                {"text": f"Contact: {_raw_get(raw, 'refContactNumber')}"},
            ],
            default_size=7.9,
            min_h=5.8,
        )
        pdf.ln(2.5)

    # 4. Emergency Contacts
    _draw_section_bar(pdf, "4. Emergency Contact Details", brand["accent"])
    em_cols = [14.0, 28.0, 42.0, 70.0, 36.0]
    _draw_grid_row(
        pdf,
        em_cols,
        [
            {"text": "#", "style": "B", "align": "C", "fill": _SHADE},
            {"text": "Relation", "style": "B", "align": "C", "fill": _SHADE},
            {"text": "Name", "style": "B", "align": "C", "fill": _SHADE},
            {"text": "Address", "style": "B", "align": "C", "fill": _SHADE},
            {"text": "Contact", "style": "B", "align": "C", "fill": _SHADE},
        ],
        default_size=7.9,
        min_h=5.6,
    )
    _draw_grid_row(
        pdf,
        em_cols,
        [
            {"text": "1", "align": "C"},
            {"text": _raw_get(raw, "emergency1Relation")},
            {"text": _raw_get(raw, "emergency1Name")},
            {"text": _raw_get(raw, "emergency1Address")},
            {"text": _raw_get(raw, "emergency1Contact")},
        ],
        default_size=7.8,
        min_h=5.8,
    )
    if _raw_get(raw, "emergency2Name") or _raw_get(raw, "emergency2Contact"):
        _draw_grid_row(
            pdf,
            em_cols,
            [
                {"text": "2", "align": "C"},
                {"text": _raw_get(raw, "emergency2Relation")},
                {"text": _raw_get(raw, "emergency2Name")},
                {"text": _raw_get(raw, "emergency2Address")},
                {"text": _raw_get(raw, "emergency2Contact")},
            ],
            default_size=7.8,
            min_h=5.8,
        )
    pdf.ln(2.5)

    # 5. Social Media & 6. Email
    _draw_section_bar(pdf, "5. Social Media Details  |  6. E-Mail ID", brand["accent"])
    _draw_grid_row(
        pdf,
        [45.0, 45.0, 40.0, 60.0],
        [
            {"text": f"Facebook: {_raw_get(raw, 'facebookUrl')}"},
            {"text": f"Instagram: {_raw_get(raw, 'instagramUrl')}"},
            {"text": f"Twitter: {_raw_get(raw, 'twitterUrl')}"},
            {"text": f"E-Mail ID: {email}"},
        ],
        default_size=7.7,
        min_h=5.8,
    )
    pdf.ln(2.5)

    # Declaration
    _draw_section_bar(pdf, "Applicant Declaration", brand["accent"])
    _draw_grid_row(
        pdf,
        [190.0],
        [{
            "text": (
                "I hereby declare that the particulars given above are, to the best of my knowledge and belief, "
                "correct and true. I understand that if appointed, any incorrect information given in this "
                "application may be sufficient cause for termination of my services."
            ),
        }],
        default_size=8.0,
        line_h=3.8,
        min_h=11.0,
    )
    _draw_grid_row(
        pdf,
        [58.0, 58.0, 74.0],
        [
            {"text": f"Place:  {_raw_get(raw, 'declarationPlace')}"},
            {"text": f"Date:  {_fmt_date(raw.get('declarationDate')) or _raw_get(raw, 'declarationDate')}"},
            {"text": f"Signature of Applicant:  {_raw_get(raw, 'declarationName')}"},
        ],
        default_size=8.1,
        min_h=7.5,
    )

    # Interview Evaluations & BG Verification (if any)
    non_test_evals = [e for e in evals if str(getattr(e.type, "value", e.type)) != "TECHNICAL_TEST"]
    if non_test_evals:
        pdf.ln(3.0)
        _draw_section_bar(pdf, "Interview Evaluations & Comments", brand["accent"])
        ev_cols = [42.0, 32.0, 26.0, 18.0, 72.0]
        _draw_grid_row(
            pdf,
            ev_cols,
            [
                {"text": "Stage", "style": "B", "align": "C", "fill": _SHADE},
                {"text": "Interviewer", "style": "B", "align": "C", "fill": _SHADE},
                {"text": "Verdict", "style": "B", "align": "C", "fill": _SHADE},
                {"text": "Score", "style": "B", "align": "C", "fill": _SHADE},
                {"text": "Remarks", "style": "B", "align": "C", "fill": _SHADE},
            ],
            default_size=7.7,
            min_h=5.6,
        )
        for ev in non_test_evals:
            sc = ev.scores if isinstance(ev.scores, dict) else {}
            ev_type = str(getattr(ev.type, "value", ev.type))
            label = _txt(sc.get("custom_title")) or _EVAL_TITLES.get(ev_type, ev_type.replace("_", " ").title())
            total_sc = sc.get("total_score")
            if total_sc is None:
                att = _num(sc.get("attitude")) or 0
                com = _num(sc.get("communication")) or 0
                knw = _num(sc.get("knowledge")) or 0
                total_sc = att + com + knw if (att or com or knw) else ""
            verdict_str = str(getattr(ev.verdict, "value", ev.verdict)).replace("_", " ") if ev.verdict else str(getattr(ev.status, "value", ev.status)).replace("_", " ")
            _draw_grid_row(
                pdf,
                ev_cols,
                [
                    {"text": label, "style": "B"},
                    {"text": _txt(sc.get("interviewer_name"))},
                    {"text": verdict_str, "align": "C"},
                    {"text": _txt(total_sc), "align": "C"},
                    {"text": _txt(ev.remarks)},
                ],
                default_size=7.6,
                line_h=3.4,
                min_h=5.8,
            )

    bg = raw.get("bg_verification")
    if isinstance(bg, dict) and any(bg.values()):
        pdf.ln(3.0)
        _draw_section_bar(pdf, "Background Verification Summary", brand["accent"])
        bg_rows: list[tuple[str, str]] = []
        for section_key, section_label in (("previousEmployer", "Previous Employer"), ("familyCheck", "Family Check"), ("policeCheck", "Police Check")):
            sec = bg.get(section_key)
            if isinstance(sec, dict):
                summary = ", ".join(f"{k}: {_txt(v)}" for k, v in sec.items() if _txt(v))
                if summary:
                    bg_rows.append((section_label, summary))
        meta = bg.get("meta")
        if isinstance(meta, dict) and _txt(meta.get("completedAt")):
            bg_rows.append(("Completed", f"{_txt(meta.get('completedBy'))} ({_fmt_date(meta.get('completedAt'))})".strip()))
        for lbl, val in bg_rows or [("Status", "Recorded")]:
            _draw_grid_row(pdf, [44.0, 146.0], [{"text": lbl, "style": "B"}, {"text": val}], default_size=7.7, min_h=5.8)

    return bytes(pdf.output())
