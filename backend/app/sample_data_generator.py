"""Generates realistic academic regulation & circular PDFs using ReportLab."""

from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional

from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer

from app.config import settings


@dataclass(frozen=True)
class SampleSection:
    """A single numbered section or circular clause inside a PDF."""

    section_id: str
    heading: str
    body: str


@dataclass(frozen=True)
class SampleDocumentSpec:
    """Specification for a generated regulation or Exam Branch circular PDF."""

    doc_id: str
    filename: str
    title: str
    regulation: str
    doc_type: str  # regulation | circular
    supersedes_clause_id: Optional[str]
    sections: List[SampleSection]


SAMPLE_DOCUMENTS: List[SampleDocumentSpec] = [
    SampleDocumentSpec(
        doc_id="R20_REG_BOOK",
        filename="R20_Regulations.pdf",
        title="B.Tech R20 Academic Regulations (2020-2022 Batches)",
        regulation="R20",
        doc_type="regulation",
        supersedes_clause_id=None,
        sections=[
            SampleSection(
                section_id="R20_SEC_3_2",
                heading="Section 3.2 - Attendance & Condonation Rules (R20)",
                body=(
                    "Under R20 regulations, a student must secure at least 75% aggregate "
                    "attendance across all theory and laboratory courses. Condonation of "
                    "shortage between 65% and 74% is permitted on medical grounds with a "
                    "prescribed condonation fee of Rs. 500."
                ),
            ),
            SampleSection(
                section_id="R20_SEC_4_1",
                heading="Section 4.1 - Credit Promotion Requirement (R20)",
                body=(
                    "For promotion from 2nd year to 3rd year under R20, a student must "
                    "earn a minimum of 55% of the total cumulative credits up to 2nd year "
                    "Semester II. Total credits required for B.Tech R20 degree award is 160."
                ),
            ),
            SampleSection(
                section_id="R20_SEC_5_1",
                heading="Section 5.1 - Grading & Internal Evaluation Split (R20)",
                body=(
                    "Under R20, each theory course carries 100 marks: 30 marks for "
                    "Continuous Internal Evaluation (CIE: 20 mid-term + 10 assignment) "
                    "and 70 marks for Semester End Examination (SEE). Pass criteria: "
                    "35% in SEE and 40% aggregate."
                ),
            ),
            SampleSection(
                section_id="R20_SEC_6_2",
                heading="Section 6.2 - Detention & Supplementary Rules (R20)",
                body=(
                    "Under R20 Section 6.2, students with less than 65% attendance are "
                    "detained and must re-register in the next academic year. In "
                    "supplementary examinations, no grace marks are awarded and students "
                    "may register for at most 4 backlog papers per cycle."
                ),
            ),
        ],
    ),
    SampleDocumentSpec(
        doc_id="R23_REG_BOOK",
        filename="R23_Regulations.pdf",
        title="B.Tech R23 Academic Regulations (2023-2025 Batches)",
        regulation="R23",
        doc_type="regulation",
        supersedes_clause_id=None,
        sections=[
            SampleSection(
                section_id="R23_SEC_4_3",
                heading="Section 4.3 - Credit Promotion Requirement (R23)",
                body=(
                    "Under R23 regulations, promotion from 2nd year to 3rd year requires "
                    "earning at least 50% of the total credits up to 2nd year Semester II. "
                    "Lateral entry (5A) students admitted into 2nd year must earn 50% of "
                    "2nd-year credits to advance to 3rd year."
                ),
            ),
            SampleSection(
                section_id="R23_SEC_5_2",
                heading="Section 5.2 - Grading & Internal Evaluation Split (R23)",
                body=(
                    "Under R23, theory courses are evaluated for 100 marks: 30 marks "
                    "Continuous Internal Evaluation (15 mid-term + 15 assignment/seminar) "
                    "and 70 marks Semester End Examination. Minimum 35% in SEE and 40% "
                    "aggregate is required to pass."
                ),
            ),
            SampleSection(
                section_id="R23_SEC_6_2",
                heading="Section 6.2 - Detention & Attendance Condonation (R23)",
                body=(
                    "Under original R23 Section 6.2, students must maintain 75% aggregate "
                    "attendance. Condonation on medical grounds is strictly restricted "
                    "to students with 65% to 74% attendance upon payment of Rs. 1,000 "
                    "condonation fee; attendance below 65% results in automatic detention."
                ),
            ),
            SampleSection(
                section_id="R23_SEC_6_4",
                heading="Section 6.4 - Co-Curricular & On-Duty Attendance Credit (R23)",
                body=(
                    "Under original R23 Section 6.4, students participating in NSS, "
                    "university sports, or technical hackathons may claim on-duty "
                    "attendance credit capped at a maximum of 5% per semester."
                ),
            ),
            SampleSection(
                section_id="R23_SEC_7_1",
                heading="Section 7.1 - Supplementary Examination Rules (R23)",
                body=(
                    "Under R23, students may appear for unlimited backlog papers in "
                    "supplementary examination cycles within the maximum 8-year program "
                    "duration (6 years for lateral entry)."
                ),
            ),
        ],
    ),
    SampleDocumentSpec(
        doc_id="R26_REG_BOOK",
        filename="R26_Regulations.pdf",
        title="B.Tech R26 Academic Regulations (2026+ Batches)",
        regulation="R26",
        doc_type="regulation",
        supersedes_clause_id=None,
        sections=[
            SampleSection(
                section_id="R26_SEC_2_1",
                heading="Section 2.1 - Attendance & Capstone Mandate (R26)",
                body=(
                    "Under R26 regulations, students must maintain 75% attendance in "
                    "theory courses and 80% attendance in laboratory and AI Capstone "
                    "courses. Medical condonation is permitted between 65% and 74%."
                ),
            ),
            SampleSection(
                section_id="R26_SEC_3_4",
                heading="Section 3.4 - Continuous Internal Evaluation Split (R26)",
                body=(
                    "Under original R26 Section 3.4, Continuous Internal Evaluation "
                    "carries 30 marks (20 mid-term + 10 quiz) and Semester End "
                    "Examination carries 70 marks."
                ),
            ),
            SampleSection(
                section_id="R26_SEC_4_2",
                heading="Section 4.2 - Credit Promotion & Degree Credits (R26)",
                body=(
                    "Under R26, promotion from 2nd year to 3rd year requires earning "
                    "at least 45% of cumulative credits up to 2nd year Semester II. "
                    "Total credits required for the B.Tech R26 degree is 160."
                ),
            ),
            SampleSection(
                section_id="R26_SEC_6_2",
                heading="Section 6.2 - Detention & Supplementary Rules (R26)",
                body=(
                    "Under R26 Section 6.2, students falling below 60% aggregate "
                    "attendance are detained and must re-register. Supplementary "
                    "examinations are conducted twice per academic year with a Rs. 750 "
                    "per-subject registration fee."
                ),
            ),
        ],
    ),
    SampleDocumentSpec(
        doc_id="CIRC_2025_04",
        filename="CIRC_2025_04.pdf",
        title="Exam Branch Circular CIRC_2025_04 - Revised R23 Medical Condonation",
        regulation="R23",
        doc_type="circular",
        supersedes_clause_id="R23_SEC_6_2",
        sections=[
            SampleSection(
                section_id="CIRC_2025_04",
                heading="Circular CIRC_2025_04 (Effective 2025-02-10, Supersedes R23_SEC_6_2)",
                body=(
                    "For all R23 regulation students (regular and lateral entry), the "
                    "minimum aggregate attendance required for condonation on genuine "
                    "medical grounds is lowered from 65% to 60%, subject to verification "
                    "and approval by the College Medical Board and payment of the "
                    "prescribed Rs. 1,000 condonation fee."
                ),
            ),
        ],
    ),
    SampleDocumentSpec(
        doc_id="CIRC_2025_09",
        filename="CIRC_2025_09.pdf",
        title="Exam Branch Circular CIRC_2025_09 - Expanded On-Duty Attendance (R23)",
        regulation="R23",
        doc_type="circular",
        supersedes_clause_id="R23_SEC_6_4",
        sections=[
            SampleSection(
                section_id="CIRC_2025_09",
                heading="Circular CIRC_2025_09 (Effective 2025-09-01, Supersedes R23_SEC_6_4)",
                body=(
                    "For R23 students representing the institution in NSS, university "
                    "sports, or national-level hackathons, the on-duty attendance "
                    "credit cap is increased from 5% to 10% per semester with prior "
                    "HOD approval."
                ),
            ),
        ],
    ),
    SampleDocumentSpec(
        doc_id="CIRC_2026_02",
        filename="CIRC_2026_02.pdf",
        title="Exam Branch Circular CIRC_2026_02 - R26 Internal Evaluation Revision",
        regulation="R26",
        doc_type="circular",
        supersedes_clause_id="R26_SEC_3_4",
        sections=[
            SampleSection(
                section_id="CIRC_2026_02",
                heading="Circular CIRC_2026_02 (Effective 2026-09-05, Supersedes R26_SEC_3_4)",
                body=(
                    "For R26 regulation students, Continuous Internal Evaluation (CIE) "
                    "is revised from 30 marks to 40 marks total, split as 25 marks for "
                    "mid-term examinations and 15 marks for continuous project and "
                    "assignment work. Semester End Examination (SEE) carries 60 marks."
                ),
            ),
        ],
    ),
]


def _render_pdf(pdf_path: Path, spec: SampleDocumentSpec) -> None:
    """Build a clean, multi-section PDF using ReportLab Platypus."""
    doc = SimpleDocTemplate(
        str(pdf_path),
        pagesize=A4,
        leftMargin=20 * mm,
        rightMargin=20 * mm,
        topMargin=20 * mm,
        bottomMargin=20 * mm,
        title=spec.title,
    )
    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        "DocTitle",
        parent=styles["Heading1"],
        fontSize=14,
        spaceAfter=6,
    )
    meta_style = ParagraphStyle(
        "DocMeta",
        parent=styles["Normal"],
        fontSize=9,
        spaceAfter=14,
    )
    sec_heading_style = ParagraphStyle(
        "SecHeading",
        parent=styles["Heading2"],
        fontSize=11,
        spaceAfter=4,
    )
    body_style = ParagraphStyle(
        "SecBody",
        parent=styles["Normal"],
        fontSize=10,
        leading=14,
        spaceAfter=12,
    )

    story = [
        Paragraph(f"ACADGUARD AI — {spec.regulation} OFFICIAL {spec.doc_type.upper()}", title_style),
        Paragraph(f"<b>Document ID:</b> {spec.doc_id} | <b>Title:</b> {spec.title}", meta_style),
    ]

    for sec in spec.sections:
        story.append(
            Paragraph(f"[SECTION_ID: {sec.section_id}] {sec.heading}", sec_heading_style)
        )
        story.append(Paragraph(sec.body, body_style))
        story.append(Spacer(1, 4))

    doc.build(story)


def generate_sample_pdfs(
    force: bool = True, output_dir: Optional[Path] = None
) -> List[SampleDocumentSpec]:
    """Generate synthetic demo PDFs into backend/data/sample_pdfs/ (never raw_pdfs/)."""
    target_dir = (output_dir or (settings.DATA_DIR / "sample_pdfs")).resolve()
    if target_dir == settings.PDFS_DIR.resolve():
        raise ValueError(
            "Refusing to write synthetic sample PDFs into backend/data/raw_pdfs/. "
            "Real college PDFs in raw_pdfs/ are protected."
        )
    target_dir.mkdir(parents=True, exist_ok=True)
    expected_filenames = {spec.filename for spec in SAMPLE_DOCUMENTS}

    for existing in target_dir.glob("*.pdf"):
        if existing.name not in expected_filenames:
            existing.unlink()

    for spec in SAMPLE_DOCUMENTS:
        pdf_path = target_dir / spec.filename
        if force or not pdf_path.exists():
            _render_pdf(pdf_path, spec)

    return SAMPLE_DOCUMENTS


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Generate synthetic demo PDFs.")
    parser.add_argument(
        "--demo",
        action="store_true",
        help="Required flag to write demo PDFs into backend/data/sample_pdfs/.",
    )
    args = parser.parse_args()
    if not args.demo:
        print("Refusing to run without --demo. Real PDFs in raw_pdfs/ are protected.")
        raise SystemExit(1)
    specs = generate_sample_pdfs(force=True)
    print(f"Generated {len(specs)} demo PDFs in {settings.DATA_DIR / 'sample_pdfs'}")
