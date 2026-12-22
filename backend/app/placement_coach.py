"""Phase 7: Placement Coach (roadmaps, mock interviews, resume review, Python aptitude).

All outputs from this module carry the general career guidance disclaimer.
Placement eligibility questions (CGPA, backlog rules) MUST NOT be answered here;
they route through TwoGateRAG only.
"""

from __future__ import annotations

from functools import lru_cache
import json
from pathlib import Path
import random
import re
from typing import Any, Dict, List, Optional
import uuid

import httpx
from sqlalchemy.orm import Session

from app.config import settings
from app.database import GeneratedArtifact, User, UserUpload
from app.generator import generate_pdf_artifact
from app.user_docs import _extract_pages

ROLES_PATH = settings.DATA_DIR / "placement" / "roles.json"
CAREER_DISCLAIMER = (
    "General career guidance, not from your college regulations. "
    "For CGPA, credit, or backlog eligibility rules, ask in Regulations mode."
)

# In-memory bounded banks (avoids DB migrations for ephemeral practice sessions)
_APTITUDE_BANK: Dict[str, Dict[str, Any]] = {}
_INTERVIEW_SESSIONS: Dict[str, Dict[str, Any]] = {}


@lru_cache(maxsize=1)
def load_roles_data() -> Dict[str, Any]:
    """Load placement roles, roadmaps, and interview rubrics from roles.json."""
    with open(ROLES_PATH, "r", encoding="utf-8") as fh:
        return json.load(fh)


def list_roles() -> List[Dict[str, Any]]:
    """Return summary metadata for all supported placement roles."""
    data = load_roles_data()
    return [
        {
            "id": r["id"],
            "title": r["title"],
            "summary": r["summary"],
            "skills": r["skills"],
            "topics": r["topics"],
            "projects": r["projects"],
        }
        for r in data["roles"]
    ]


def get_role(role_id: str) -> Dict[str, Any]:
    """Look up a role by ID, raising ValueError if unknown."""
    for role in load_roles_data()["roles"]:
        if role["id"] == role_id:
            return role
    raise ValueError(f"Unknown placement role: {role_id}")


def get_role_roadmap(role_id: str, weeks: int = 8) -> Dict[str, Any]:
    """Return a 4-, 8-, or 12-week roadmap for the requested placement role."""
    role = get_role(role_id)
    key = str(weeks) if str(weeks) in role["roadmaps"] else "8"
    plan = role["roadmaps"][key]
    return {
        "role_id": role["id"],
        "role_title": role["title"],
        "weeks": int(key),
        "skills": role["skills"],
        "topics": role["topics"],
        "projects": role["projects"],
        "plan": plan,
        "disclaimer": CAREER_DISCLAIMER,
    }


def export_roadmap_pdf(
    role_id: str, weeks: int, user: User, db: Session
) -> GeneratedArtifact:
    """Export the chosen role roadmap as a pre-filled ReportLab PDF."""
    rm = get_role_roadmap(role_id, weeks)
    lines: List[str] = [
        f"Target Role: {rm['role_title']} ({rm['weeks']}-Week Roadmap)",
        "",
        "Core Skills: " + ", ".join(rm["skills"]),
        "Recommended Projects:",
        *[f"- {p}" for p in rm["projects"]],
        "",
        "Week-by-Week Plan:",
    ]
    for step in rm["plan"]:
        lines.append(f"{step['week']} — {step['focus']}")
        for t in step["tasks"]:
            lines.append(f"  • {t}")
        lines.append("")
    lines.append(f"Note: {CAREER_DISCLAIMER}")

    return generate_pdf_artifact(
        template="placement_roadmap",
        title=f"{rm['weeks']}-Week {rm['role_title']} Roadmap",
        content="\n".join(lines),
        details={"role": rm["role_id"], "weeks": rm["weeks"]},
        user=user,
        db=db,
    )


# ---------------------------------------------------------------------------
# Python-Computed Aptitude Practice (NEVER computed by the LLM)
# ---------------------------------------------------------------------------

def _make_options(correct_val: Any, distractors: List[Any], rng: random.Random) -> Dict[str, Any]:
    """Build 4 unique shuffled options labeled A-D and return (options, correct_label)."""
    seen = {str(correct_val)}
    pool = [str(correct_val)]
    for d in distractors:
        s = str(d)
        if s not in seen:
            seen.add(s)
            pool.append(s)
        if len(pool) == 4:
            break
    while len(pool) < 4:
        fallback = str(len(pool) + 7)
        if fallback not in seen:
            seen.add(fallback)
            pool.append(fallback)
    rng.shuffle(pool)
    labels = ["A", "B", "C", "D"]
    options = {labels[i]: pool[i] for i in range(4)}
    correct_label = next(lbl for lbl, val in options.items() if val == str(correct_val))
    return {"options": options, "correct_option": correct_label}


def generate_aptitude_question(
    topic: str = "mixed", seed: Optional[int] = None
) -> Dict[str, Any]:
    """Generate an aptitude question whose answer is computed deterministically in Python."""
    rng = random.Random(seed)
    topics = ["percentages", "time_work", "speed_distance", "profit_loss", "series"]
    chosen = topic if topic in topics else rng.choice(topics)

    if chosen == "percentages":
        base = rng.choice([200, 250, 400, 500, 600, 800])
        inc = rng.choice([10, 15, 20, 25, 30])
        ans = int(base * (100 + inc) / 100)
        q_text = f"A student's monthly coding score of {base} increases by {inc}%. What is the new score?"
        expl = f"New score = {base} + ({inc}% of {base}) = {base} + {int(base * inc / 100)} = {ans}."
        opt_info = _make_options(ans, [ans + 10, ans - 15, base + inc], rng)

    elif chosen == "time_work":
        a_days = rng.choice([10, 12, 15, 20])
        b_days = rng.choice([15, 20, 30, 60])
        if a_days == b_days:
            b_days += 10
        # Combined days = (a*b)/(a+b)
        num = a_days * b_days
        den = a_days + b_days
        val = round(num / den, 2)
        ans = int(val) if val == int(val) else val
        q_text = (
            f"Alice can finish a module in {a_days} days and Bob in {b_days} days. "
            f"Working together, in how many days will they finish it?"
        )
        expl = (
            f"1-day work = 1/{a_days} + 1/{b_days} = {den}/{num}. "
            f"Total days = {num}/{den} = {ans} days."
        )
        opt_info = _make_options(
            ans,
            [round(ans + 2, 2), round(max(1, ans - 1.5), 2), round((a_days + b_days) / 2, 2)],
            rng,
        )

    elif chosen == "speed_distance":
        speed = rng.choice([45, 54, 60, 72, 90])
        hours = rng.choice([2, 3, 4, 5])
        dist = speed * hours
        q_text = f"A train travels at {speed} km/h for {hours} hours. What total distance (in km) does it cover?"
        expl = f"Distance = Speed × Time = {speed} × {hours} = {dist} km."
        opt_info = _make_options(dist, [dist + speed, dist - 20, speed + hours], rng)

    elif chosen == "profit_loss":
        cp = rng.choice([400, 500, 800, 1000, 1200])
        pct = rng.choice([10, 15, 20, 25])
        sp = int(cp * (100 + pct) / 100)
        q_text = f"An item bought for Rs. {cp} is sold at a {pct}% profit. What is the selling price (in Rs.)?"
        expl = f"SP = CP × (1 + {pct}/100) = {cp} + {int(cp * pct / 100)} = Rs. {sp}."
        opt_info = _make_options(sp, [sp + 50, sp - 40, cp + pct], rng)

    else:  # series
        start = rng.randint(2, 9)
        diff = rng.randint(3, 7)
        step = rng.randint(2, 4)
        terms = [start]
        cur_diff = diff
        for _ in range(4):
            terms.append(terms[-1] + cur_diff)
            cur_diff += step
        ans = terms[-1]
        shown = ", ".join(str(x) for x in terms[:-1])
        q_text = f"Find the next number in the series: {shown}, ?"
        expl = (
            f"Differences increase by +{step} each step "
            f"({diff}, {diff + step}, {diff + 2*step}, {diff + 3*step}). "
            f"So {terms[-2]} + {diff + 3*step} = {ans}."
        )
        opt_info = _make_options(ans, [ans + step, ans - step, ans + 2 * step], rng)

    qid = uuid.uuid4().hex[:12]
    if len(_APTITUDE_BANK) >= 500:
        _APTITUDE_BANK.pop(next(iter(_APTITUDE_BANK)))
    _APTITUDE_BANK[qid] = {
        "question": q_text,
        "topic": chosen,
        "options": opt_info["options"],
        "correct_option": opt_info["correct_option"],
        "correct_value": opt_info["options"][opt_info["correct_option"]],
        "explanation": expl,
    }
    return {
        "question_id": qid,
        "topic": chosen,
        "question": q_text,
        "options": opt_info["options"],
        "computed_by": "python_deterministic",
        "disclaimer": CAREER_DISCLAIMER,
    }


def check_aptitude_answer(question_id: str, selected_option: str) -> Dict[str, Any]:
    """Verify an aptitude answer deterministically in Python."""
    item = _APTITUDE_BANK.get(question_id)
    if item is None:
        raise ValueError("Aptitude question expired or not found. Generate a new one.")
    sel = selected_option.strip().upper()
    is_correct = sel == item["correct_option"]
    return {
        "question_id": question_id,
        "selected_option": sel,
        "correct_option": item["correct_option"],
        "correct_value": item["correct_value"],
        "is_correct": is_correct,
        "explanation": item["explanation"],
        "computed_by": "python_deterministic",
    }


# ---------------------------------------------------------------------------
# Mock Interview (1 question at a time, rubric scoring, session summary)
# ---------------------------------------------------------------------------

def start_mock_interview(user_id: int, role_id: str) -> Dict[str, Any]:
    """Start a 1-question-at-a-time mock interview session for the selected role."""
    role = get_role(role_id)
    questions = role["interview_questions"][:3]
    interview_id = uuid.uuid4().hex[:12]
    if len(_INTERVIEW_SESSIONS) >= 200:
        _INTERVIEW_SESSIONS.pop(next(iter(_INTERVIEW_SESSIONS)))
    _INTERVIEW_SESSIONS[interview_id] = {
        "user_id": user_id,
        "role_id": role["id"],
        "role_title": role["title"],
        "questions": questions,
        "index": 0,
        "evaluations": [],
    }
    return {
        "interview_id": interview_id,
        "role_id": role["id"],
        "role_title": role["title"],
        "question_number": 1,
        "total_questions": len(questions),
        "question": questions[0]["question"],
        "disclaimer": CAREER_DISCLAIMER,
    }


def _score_with_rubric(question: str, expected_points: List[str], answer: str) -> Dict[str, Any]:
    """Score an interview answer against rubric points via Ollama, with deterministic fallback."""
    ans_low = (answer or "").lower()
    matched = [pt for pt in expected_points if any(w in ans_low for w in re.findall(r"[a-z0-9]+", pt.lower()) if len(w) > 3)]
    word_count = len(re.findall(r"\w+", answer or ""))

    # Deterministic baseline rubric (0-10 each)
    completeness = min(10, max(2, round(10 * len(matched) / max(1, len(expected_points)))))
    clarity = min(10, 4 + (3 if word_count >= 20 else 1) + (3 if word_count >= 45 else 0))
    technical_accuracy = min(10, max(3, completeness))
    feedback = (
        f"Covered {len(matched)}/{len(expected_points)} rubric points. "
        + (f"Good coverage of: {', '.join(matched[:2])}." if matched else "Try to include concrete technical details.")
    )
    missing = [pt for pt in expected_points if pt not in matched]
    if missing:
        feedback += f" Missing points to mention: {', '.join(missing[:2])}."

    # Optional Ollama refinement if online (short 15s timeout, no hang)
    try:
        prompt = (
            "Score this mock interview answer briefly in JSON with keys: "
            "clarity (0-10), technical_accuracy (0-10), completeness (0-10), feedback (1-2 sentences in simple English).\n"
            f"Question: {question}\n"
            f"Expected points: {', '.join(expected_points)}\n"
            f"Candidate answer: {answer[:800]}"
        )
        with httpx.Client(
            timeout=httpx.Timeout(connect=3.0, read=15.0, write=5.0, pool=3.0),
            transport=httpx.HTTPTransport(retries=0),
        ) as client:
            resp = client.post(
                f"{settings.OLLAMA_HOST}/api/chat",
                json={
                    "model": settings.OLLAMA_MODEL,
                    "messages": [{"role": "user", "content": prompt}],
                    "stream": False,
                    "keep_alive": settings.OLLAMA_KEEP_ALIVE,
                    "options": {"temperature": 0.2, "num_predict": 160, "num_ctx": 1536},
                },
            )
            if resp.status_code == 200:
                raw = resp.json().get("message", {}).get("content", "")
                match = re.search(r"\{[\s\S]*\}", raw)
                if match:
                    parsed = json.loads(match.group(0))
                    clarity = max(0, min(10, int(parsed.get("clarity", clarity))))
                    technical_accuracy = max(0, min(10, int(parsed.get("technical_accuracy", technical_accuracy))))
                    completeness = max(0, min(10, int(parsed.get("completeness", completeness))))
                    if parsed.get("feedback"):
                        feedback = str(parsed["feedback"]).strip()
    except Exception:
        pass

    return {
        "clarity": clarity,
        "technical_accuracy": technical_accuracy,
        "completeness": completeness,
        "total": clarity + technical_accuracy + completeness,
        "max_total": 30,
        "feedback": feedback,
    }


def submit_mock_answer(interview_id: str, user_id: int, answer: str) -> Dict[str, Any]:
    """Evaluate the current mock interview answer and return next question or final summary."""
    sess = _INTERVIEW_SESSIONS.get(interview_id)
    if sess is None or sess["user_id"] != user_id:
        raise ValueError("Mock interview session not found.")

    idx = sess["index"]
    if idx >= len(sess["questions"]):
        raise ValueError("This mock interview session is already complete.")

    q_obj = sess["questions"][idx]
    score = _score_with_rubric(q_obj["question"], q_obj["expected_points"], answer)
    sess["evaluations"].append(
        {
            "question_number": idx + 1,
            "question": q_obj["question"],
            "score": score,
        }
    )
    sess["index"] += 1

    if sess["index"] < len(sess["questions"]):
        next_q = sess["questions"][sess["index"]]
        return {
            "interview_id": interview_id,
            "completed": False,
            "evaluation": score,
            "next_question_number": sess["index"] + 1,
            "total_questions": len(sess["questions"]),
            "next_question": next_q["question"],
            "disclaimer": CAREER_DISCLAIMER,
        }

    evals = sess["evaluations"]
    total_scored = sum(e["score"]["total"] for e in evals)
    max_possible = sum(e["score"]["max_total"] for e in evals)
    pct = round(100 * total_scored / max(1, max_possible), 1)
    return {
        "interview_id": interview_id,
        "completed": True,
        "evaluation": score,
        "summary": {
            "role_title": sess["role_title"],
            "total_score": total_scored,
            "max_score": max_possible,
            "percentage": pct,
            "per_question": evals,
            "next_step": (
                "Strong performance! Focus on timed company mocks."
                if pct >= 70
                else "Review the missing rubric points above and practice speaking through examples."
            ),
        },
        "disclaimer": CAREER_DISCLAIMER,
    }


# ---------------------------------------------------------------------------
# Resume Review from an Uploaded Resume
# ---------------------------------------------------------------------------

def review_uploaded_resume(
    file_id: int, role_id: str, user: User, db: Session
) -> Dict[str, Any]:
    """Review an owned uploaded resume against target role skills and projects."""
    row = db.query(UserUpload).filter(UserUpload.id == file_id).first()
    if row is None or row.user_id != user.id:
        raise ValueError("Uploaded resume not found for your account.")

    role = get_role(role_id)
    _, pages = _extract_pages(row.filename, Path(row.file_path).read_bytes())
    resume_text = "\n".join(p[1] for p in pages)[:3500]
    resume_low = resume_text.lower()

    matched_skills = [
        s for s in role["skills"]
        if any(tok in resume_low for tok in re.findall(r"[a-z0-9\+\#]+", s.lower()) if len(tok) > 1)
    ]
    missing_skills = [s for s in role["skills"] if s not in matched_skills]

    review_text = (
        f"**Target Role:** {role['title']}\n\n"
        f"**Matched Skills ({len(matched_skills)}/{len(role['skills'])}):** "
        + (", ".join(matched_skills) if matched_skills else "None detected yet")
        + "\n\n**Skills to Add / Highlight:** "
        + (", ".join(missing_skills) if missing_skills else "Great coverage!")
        + "\n\n**Next Steps:** Quantify project outcomes (e.g., latency, users, accuracy) "
        "and keep your resume to 1 page."
    )

    try:
        prompt = (
            f"Review this student resume for a {role['title']} role in simple English (under 160 words). "
            "Use short bullets for: 1) Strengths, 2) Missing skills/gaps, 3) 2 concrete bullet-point fixes.\n\n"
            f"Target skills: {', '.join(role['skills'])}\n\n"
            f"Resume excerpt:\n{resume_text[:2500]}"
        )
        with httpx.Client(
            timeout=httpx.Timeout(connect=3.0, read=25.0, write=5.0, pool=3.0),
            transport=httpx.HTTPTransport(retries=0),
        ) as client:
            resp = client.post(
                f"{settings.OLLAMA_HOST}/api/chat",
                json={
                    "model": settings.OLLAMA_MODEL,
                    "messages": [{"role": "user", "content": prompt}],
                    "stream": False,
                    "keep_alive": settings.OLLAMA_KEEP_ALIVE,
                    "options": {"temperature": 0.3, "num_predict": 260, "num_ctx": 2048},
                },
            )
            if resp.status_code == 200:
                content = resp.json().get("message", {}).get("content", "").strip()
                if content:
                    review_text = content
    except Exception:
        pass

    return {
        "file_id": row.id,
        "filename": row.filename,
        "role_id": role["id"],
        "role_title": role["title"],
        "matched_skills": matched_skills,
        "missing_skills": missing_skills,
        "review": review_text,
        "disclaimer": CAREER_DISCLAIMER,
    }
