import re
from html import escape

from remotefit.career.models import CareerProfile


def compose_resume(
    profile: CareerProfile,
    selected: dict[str, str] | None = None,
    summary: str | None = None,
    skills: list[str] | None = None,
) -> str:
    parts = [
        f"# {escape(profile.name)}",
        "\n".join(f"- {c}" for c in profile.contacts),
        summary if summary is not None else profile.summary,
    ]
    for section in ("Experience", "Projects", "Education"):
        blocks = []
        for block in profile.blocks:
            if block.section != section or (selected is None and not block.in_base):
                continue
            bullets = [
                b
                for b in block.bullets
                if b.enabled and (b.in_base if selected is None else b.id in selected)
            ]
            if selected is not None:
                ordering = {key: index for index, key in enumerate(selected)}
                bullets.sort(key=lambda bullet: ordering[bullet.id])
            if (
                selected is not None
                and not bullets
                and not (section == "Education" and block.in_base)
            ):
                continue
            heading = block.heading
            if section == "Projects":
                heading = re.sub(r"^\s*[0-9]+[.)]\s+(?=\S)", "", heading)
            text = f"### <span>{escape(heading)}</span> <span>{escape(block.dates)}</span>\n\n"
            if section == "Projects" and block.headline:
                text += f"<p>{escape(block.headline)}</p>\n\n"
            text += "\n".join(
                f"- {selected[b.id] if selected is not None else b.text}" for b in bullets
            )
            blocks.append(text)
        if blocks:
            parts.append(f"## {section}\n\n" + "\n\n".join(blocks))
    chosen_skills = skills if skills is not None else profile.skills
    if chosen_skills:
        parts.append("## Skills\n\n" + "\n".join(f"- {s}" for s in chosen_skills))
    return "\n\n".join(p for p in parts if p).strip() + "\n"
