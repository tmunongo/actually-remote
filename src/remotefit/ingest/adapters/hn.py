"""Monthly employer posts from the official Hacker News Firebase API."""

import asyncio
import html
import re
from collections.abc import Awaitable, Callable, Iterator
from datetime import UTC, datetime
from itertools import batched
from typing import Any

from selectolax.lexbor import LexborHTMLParser

from remotefit.domain.jobs import Board, JobRecord, RawJob
from remotefit.domain.roles import classify_title
from remotefit.ingest.adapters.base import location_workplace, normalized, records
from remotefit.services.eligibility_config import load_gazetteer

API = "https://hacker-news.firebaseio.com/v0"
SPACED_DASH = re.compile(r"\s+[-–—]\s+")
HIRING = re.compile(
    r"\b(?:is hiring|are hiring|we.re hiring|we are looking for|open (?:roles?|positions?)"
    r"|to apply|apply here|join our team)\b",
    re.I,
)
CLOSED = re.compile(
    r"\b(?:no longer (?:hiring|taking applications|accepting applications)"
    r"|(?:role|position)s? (?:has been|have been|is|are) filled|applications (?:are )?closed)\b",
    re.I,
)


def item_ids(value: Any) -> list[int]:
    if not isinstance(value, list) or any(type(i) is not int or i <= 0 for i in value):
        raise ValueError("Invalid Hacker News item IDs")
    if len(set(value)) != len(value):
        raise ValueError("Duplicate Hacker News item IDs")
    return value


async def fetch_thread(profile_url: str, get_json: Callable[[str], Awaitable[Any]]) -> list[dict]:
    async def item(item_id: int) -> dict:
        row = await get_json(f"{API}/item/{item_id}.json")
        if not isinstance(row, dict) or row.get("id") != item_id:
            raise ValueError("Missing Hacker News item")
        return row

    profile = await get_json(profile_url)
    if profile["id"] != "whoishiring":
        raise ValueError("Unexpected Hacker News user")
    for story_id in sorted(item_ids(profile["submitted"]), reverse=True):
        story = await item(story_id)
        if story.get("dead") or story.get("deleted") or story["type"] != "story":
            continue
        if story["by"] != "whoishiring":
            continue
        published = datetime.fromtimestamp(story["time"], UTC)
        if story["title"].casefold() == f"Ask HN: Who is hiring? ({published:%B %Y})".casefold():
            break
    else:
        raise ValueError("No monthly Hacker News hiring thread found")

    # A newly published thread can have zero comments and no kids field.
    kids = item_ids(story.get("kids", [] if story.get("descendants") == 0 else None))
    if not kids and story.get("descendants", 0) > 0:
        raise ValueError("Hacker News thread is missing its comments")
    comments = []
    for batch in batched(kids, 16, strict=False):
        async with asyncio.TaskGroup() as group:
            tasks = [group.create_task(item(comment_id)) for comment_id in batch]
        for task in tasks:
            comment = task.result()
            if comment.get("dead") or comment.get("deleted"):
                continue
            if comment.get("parent") != story_id or comment.get("type") != "comment":
                raise ValueError("Unexpected item in Hacker News hiring thread")
            # Replies do not change the employer's post or its content hash.
            comments.append({key: value for key, value in comment.items() if key != "kids"})
    return comments


def headings(markup: str) -> Iterator[str]:
    # HN uses paragraphs for new lines and inline anchors inside pipe-delimited headers.
    for fragment in re.split(r"</?p\b[^>]*>|<br\b[^>]*>|\n", markup, flags=re.I):
        body = LexborHTMLParser(fragment).body
        if body and (line := " ".join(body.text().split())):
            yield line


class HackerNews:
    def endpoint(self, board: Board) -> str:
        if board.token != "whoishiring":
            raise ValueError("Unsupported Hacker News feed")
        return f"{API}/user/whoishiring.json"

    def list_jobs(self, board: Board, payload: Any) -> list[RawJob]:
        result = []
        for raw in records(board, payload):
            markup = raw.payload["text"]
            heading = next(headings(markup), "")
            if (
                not heading
                or CLOSED.search(heading)
                or re.match(
                    r"^(?:location\s*:|seeking (?:work|freelance)|who.s hiring\b)", heading, re.I
                )
            ):
                continue
            if (
                "|" in heading
                or SPACED_DASH.search(heading)
                or HIRING.search(html.unescape(markup))
            ):
                result.append(raw)
        return result

    def normalize(self, raw: RawJob) -> JobRecord:
        post = raw.payload
        lines = headings(post["text"])
        heading = next(lines)
        if heading.lower().startswith("apply ") and (second := next(lines, "")) and "|" in second:
            heading = second
        fields = heading.split("|") if "|" in heading else SPACED_DASH.split(heading)
        company = ""
        if len(fields) > 1:
            company = fields.pop(0).strip()
        else:
            # Some employers use a sentence instead of a delimited header.
            intro = re.match(r"^(.{1,100}?)\s+(?:is|are) hiring\b\s*(.*)", heading, re.I)
            if intro:
                company = intro[1]
                fields = [intro[2]]
        locations = []
        roles = []
        workplace_fields = []
        gazetteer = load_gazetteer()
        for part in fields:
            field = re.split(r"(?<=[.!?])\s", part.strip(), maxsplit=1)[0]
            if (
                not field
                or len(field) > 160
                or re.search(r"https?://|^(?:[$€£]|salary\b|compensation\b)", field, re.I)
            ):
                continue
            workplace_fields.append(field)
            if classify_title(field) != ("other", "unknown") or re.search(
                r"\b(?:engineers|devs?|developers|designers|consultants?|administrators?)\b",
                field,
                re.I,
            ):
                roles.append(field)
            elif (
                location_workplace(field) != "unknown"
                or gazetteer.regions_in(field)
                or gazetteer.countries_in(field.casefold(), location=True)
                or (field.isupper() and gazetteer.countries_in(field, location=True))
                or re.search(r"\b(?:worldwide|anywhere|global|time ?zones?|UTC|GMT)\b", field, re.I)
            ):
                locations.append(field)
        location = " | ".join(locations) or None
        return normalized(
            raw,
            title=" / ".join(roles)[:200] or "Open positions",
            company_name=company[:160] or "Employer unspecified",
            url=f"https://news.ycombinator.com/item?id={post['id']}",
            markup=post["text"],
            location_raw=location,
            workplace_type=location_workplace(" | ".join(workplace_fields)),
            posted_at=datetime.fromtimestamp(post["time"], UTC).isoformat(),
        )
