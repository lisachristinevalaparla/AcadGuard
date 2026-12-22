"""Cohort and regulation detector for student registration numbers."""

import json
import re
from typing import Any, Dict, List, Optional

from app.config import settings


def load_cohort_registry() -> Dict[str, Any]:
    """Load cohort_registry.json from disk."""
    with settings.COHORT_REGISTRY_PATH.open("r", encoding="utf-8") as fh:
        return json.load(fh)


def get_supported_regulations() -> List[str]:
    """Return list of all supported academic regulations."""
    registry = load_cohort_registry()
    return list(registry.get("supported_regulations", ["R19", "R20", "R23", "R26"]))


def add_supported_regulation(regulation: str) -> List[str]:
    """Register a new regulation (e.g. R29) in cohort_registry.json if absent."""
    reg_upper = regulation.strip().upper()
    registry = load_cohort_registry()
    regs: List[str] = registry.setdefault("supported_regulations", [])
    if reg_upper not in regs:
        regs.append(reg_upper)
        with settings.COHORT_REGISTRY_PATH.open("w", encoding="utf-8") as fh:
            json.dump(registry, fh, indent=2)
    return regs


def parse_regd_no(regd_no: Optional[str]) -> Dict[str, Any]:
    """Parse a student Regd. No. into cohort regulation, entry type, and admission year.

    Expected pattern from cohort_registry.json: YY + 'FE' + (1A|5A) + 4 alphanumeric chars.
    Returns dict: {regd_no, valid, entry_type, regulation, admission_year, message}.
    """
    if not regd_no or not isinstance(regd_no, str):
        return {
            "regd_no": "",
            "valid": False,
            "entry_type": None,
            "regulation": None,
            "admission_year": None,
            "message": "Registration number cannot be empty.",
        }

    normalized = regd_no.strip().upper()
    registry = load_cohort_registry()
    pattern_str = registry.get("regd_no_regex", r"^(\d{2})FE(1A|5A)([A-Z0-9]{4})$")
    match = re.match(pattern_str, normalized)

    if not match:
        return {
            "regd_no": normalized,
            "valid": False,
            "entry_type": None,
            "regulation": None,
            "admission_year": None,
            "message": (
                "Invalid Regd. No. format. Expected YY + FE + 1A/5A + 4 alphanumeric "
                "characters (e.g., 23FE1A0542 or 24FE5A4210)."
            ),
        }

    year_prefix, entry_code, _ = match.groups()
    admission_year = 2000 + int(year_prefix)

    entry_codes = registry.get("entry_codes", {"1A": "regular", "5A": "lateral"})
    entry_type = entry_codes.get(entry_code, "regular")

    prefix_map = (
        registry.get("regular_prefix_to_reg", {})
        if entry_type == "regular"
        else registry.get("lateral_prefix_to_reg", {})
    )
    regulation = prefix_map.get(year_prefix)

    if not regulation:
        return {
            "regd_no": normalized,
            "valid": False,
            "entry_type": entry_type,
            "regulation": None,
            "admission_year": admission_year,
            "message": (
                f"Admission year '{admission_year}' (prefix '{year_prefix}', {entry_type} entry) "
                "is not yet mapped in cohort_registry.json (future or legacy cohort). "
                "Please select your regulation manually."
            ),
        }

    assumed_cfg = registry.get("assumed_mappings", {})
    assumed_list = (
        assumed_cfg.get("regular_prefixes", [])
        if entry_type == "regular"
        else assumed_cfg.get("lateral_prefixes", [])
    )
    confidence = "assumed" if year_prefix in assumed_list else "exact"

    return {
        "regd_no": normalized,
        "valid": True,
        "entry_type": entry_type,
        "regulation": regulation,
        "admission_year": admission_year,
        "confidence": confidence,
        "message": f"Detected {regulation} ({entry_type} entry, admitted {admission_year}).",
    }


REGULATION_SENSITIVE_TERMS = {
    "attendance",
    "condonation",
    "detention",
    "detained",
    "credit",
    "credits",
    "promotion",
    "grade",
    "grading",
    "internal",
    "external",
    "marks",
    "supplementary",
    "backlog",
    "grace",
    "exam",
    "exams",
    "regulation",
    "regulations",
    "circular",
    "pass",
    "fee",
    "capstone",
    "on-duty",
    "r19",
    "r20",
    "r23",
    "r26",
}


def is_regulation_sensitive(question: str) -> bool:
    """Return True if the question depends on cohort-specific academic rules."""
    if not question or not question.strip():
        return False
    tokens = set(re.findall(r"[a-z0-9\-]+", question.lower()))
    return bool(tokens & REGULATION_SENSITIVE_TERMS)


def resolve_profile(user_or_none: Any, question: str) -> Dict[str, Any]:
    """Resolve active regulation from user profile or trigger Gate 1 Clarification."""
    supported = get_supported_regulations()
    regulation: Optional[str] = None
    regd_no: Optional[str] = None

    if isinstance(user_or_none, str) and user_or_none.strip():
        regulation = user_or_none.strip().upper()
    elif isinstance(user_or_none, dict):
        regulation = user_or_none.get("regulation")
        regd_no = user_or_none.get("regd_no")
    elif user_or_none is not None:
        regulation = getattr(user_or_none, "regulation", None)
        regd_no = getattr(user_or_none, "regd_no", None)

    if not regulation and regd_no:
        parsed = parse_regd_no(regd_no)
        if parsed["valid"]:
            regulation = parsed["regulation"]

    if regulation and str(regulation).strip():
        return {
            "regulation": str(regulation).strip().upper(),
            "needs_clarification": False,
            "available_regulations": supported,
            "reason": "Resolved from student cohort profile.",
        }

    if is_regulation_sensitive(question):
        return {
            "regulation": None,
            "needs_clarification": True,
            "available_regulations": supported,
            "reason": "Regulation is missing for a regulation-sensitive academic query.",
        }

    return {
        "regulation": None,
        "needs_clarification": False,
        "available_regulations": supported,
        "reason": "General query without cohort-specific dependency.",
    }
