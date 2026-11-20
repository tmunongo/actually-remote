"""Small deterministic title hints for navigation, never eligibility evidence."""

import re

ROLE_RULES = (
    ("sales", r"\b(sales|account executive|business development|solutions engineer)\b"),
    ("design", r"\b(design|designer|ux|ui)\b"),
    ("data", r"\b(data|analytics|analyst|machine learning|scientist)\b"),
    (
        "engineering",
        r"\b(engineer|engineering|developer|software|devops|sre|security|architect|qa)\b",
    ),
    ("product", r"\b(product|program manager)\b"),
    ("marketing", r"\b(marketing|content|copywriter|growth|brand)\b"),
    ("support", r"\b(support|customer success|customer experience)\b"),
    ("people", r"\b(people|recruiter|recruiting|talent|human resources)\b"),
    ("finance", r"\b(finance|financial|accountant|accounting|payroll|tax)\b"),
    ("operations", r"\b(operations|legal|counsel|compliance|administrative|assistant)\b"),
)
SENIORITY_RULES = (
    ("executive", r"\b(chief|ceo|cto|cfo|vice president|vp)\b"),
    ("director", r"\b(director|head of)\b"),
    ("manager", r"\b(manager|management)\b"),
    ("staff", r"\b(staff|principal|distinguished)\b"),
    ("lead", r"\blead\b"),
    ("senior", r"\b(senior|sr\.?)\b"),
    ("junior", r"\b(junior|jr\.?|entry.level|graduate)\b"),
    ("intern", r"\b(intern|internship|apprentice)\b"),
)


def classify_title(title: str) -> tuple[str, str]:
    def find(rules, fallback):
        return next(
            (label for label, expression in rules if re.search(expression, title, re.I)), fallback
        )

    return find(ROLE_RULES, "other"), find(SENIORITY_RULES, "unknown")
