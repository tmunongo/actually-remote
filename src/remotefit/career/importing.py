"""Deterministic import: preserve wording and flag facts needing human review."""

import re

from selectolax.lexbor import LexborHTMLParser

from remotefit.career.models import Achievement, CareerBlock, CareerProfile


def plain(value: str) -> str:
    return LexborHTMLParser(value).text().strip()


def lines(value: str) -> list[str]:
    folded: list[str] = []
    in_bullet = False
    for raw in re.sub(r"<!--.*?-->", "", value, flags=re.S).splitlines():
        stripped = raw.strip()
        if re.match(r"^[-*] ", stripped):
            folded.append(raw)
            in_bullet = True
        elif in_bullet and stripped and not stripped.startswith(("#", "---", "```")):
            folded[-1] += " " + stripped
        else:
            folded.append(raw)
            in_bullet = False
    return folded


def parse_resume(source: str) -> CareerProfile:
    profile = CareerProfile()
    section = ""
    block = None
    for raw in lines(source):
        line = raw.strip()
        if not line:
            continue
        if line.startswith("# "):
            profile.name = plain(line[2:])
        elif line.startswith("## "):
            section = line[3:].strip().lower()
            block = None
        elif line.startswith("### "):
            heading = line[4:]
            spans = re.findall(r"<span[^>]*>(.*?)</span>", heading)
            block = CareerBlock(
                section="Education"
                if "education" in section
                else "Projects"
                if "project" in section
                else "Experience",
                heading=plain(spans[0] if spans else heading),
                dates=plain(spans[1]) if len(spans) > 1 else "",
            )
            profile.blocks.append(block)
        elif (
            block
            and block.section == "Projects"
            and not block.bullets
            and not block.headline
            and line.startswith("<p>")
            and line.endswith("</p>")
        ):
            block.headline = plain(line)
        elif re.match(r"^[-*] ", line):
            text = line[2:].strip()
            if not section:
                profile.contacts.append(text)
            elif "skill" in section:
                profile.skills.append(text)
            elif block:
                block.bullets.append(Achievement(text=text))
        elif not section and not line.startswith("<!--"):
            profile.summary += (" " if profile.summary else "") + line
    if not profile.name:
        raise ValueError("The base résumé needs a # Name heading")
    return CareerProfile.model_validate(profile.model_dump())


def _match(profile: CareerProfile, heading: str) -> CareerBlock | None:
    words = set(re.findall(r"[a-z]{4,}", heading.lower())) - {
        "software",
        "engineer",
        "engineering",
        "full",
        "stack",
        "product",
        "technical",
        "university",
    }
    ranked = [
        (len(words & set(re.findall(r"[a-z]{4,}", b.heading.lower()))), b) for b in profile.blocks
    ]
    ranked.sort(key=lambda item: item[0], reverse=True)
    return ranked[0][1] if ranked and ranked[0][0] else None


def import_career(base: str, bank: str) -> dict:
    if len(base) + len(bank) > 1_000_000:
        raise ValueError("Import is too large; use at most 1 MB of Markdown")
    profile = parse_resume(base)
    warnings = []
    current = None
    section = "Experience"
    matched_parent = False
    category = ""
    skip = False
    for raw in lines(bank):
        line = raw.strip()
        if line.startswith("## "):
            heading = plain(line[3:])
            skip = any(
                word in heading.lower() for word in ("linkedin", "executive profile", "skills &")
            )
            section = (
                "Education"
                if "education" in heading.lower()
                else "Projects"
                if any(w in heading.lower() for w in ("project", "writing", "publication"))
                else "Experience"
            )
            current = _match(profile, heading) if not skip else None
            matched_parent = current is not None
            category = ""
        elif skip:
            continue
        elif line.startswith("### "):
            heading = plain(line[4:])
            if not matched_parent and not heading.lower().startswith(("key ", "core ")):
                current = _match(profile, heading)
                if current is None:
                    current = CareerBlock(section=section, heading=heading, in_base=False)
                    profile.blocks.append(current)
                    warnings.append(f"Check the heading and dates for {heading}.")
            category = heading
        elif line.startswith("#### "):
            category = plain(line[5:])
        elif current and re.match(r"^[-*] ", line):
            text = line[2:].strip()
            metadata = re.match(r"\*\*([^*]+):\*\*\s*(.*)", text)
            if metadata:
                key, value = metadata.groups()
                if key in {"Tenure", "Graduation"}:
                    if current.dates and current.dates != value:
                        warnings.append(
                            f"{current.heading}: base dates are '{current.dates}'; "
                            f"bank says '{value}'. Base dates retained."
                        )
                    elif not current.dates:
                        current.dates = value
                    continue
                if key in {"Role", "Environment", "Tech Stack", "Focus", "Location", "Degree"}:
                    continue
            if text and text not in {b.text for b in current.bullets}:
                current.bullets.append(
                    Achievement(text=text, tags=[category] if category else [], in_base=False)
                )
    return {
        "profile": profile.model_dump(),
        "warnings": warnings,
        "base_source": base,
        "bank_source": bank,
    }
