from __future__ import annotations

import re
from datetime import datetime
from zoneinfo import ZoneInfo


VIETNAM_TZ = ZoneInfo("Asia/Ho_Chi_Minh")


def merge_availability_notes(previous: str | None, current: str | None) -> str | None:
    old = str(previous or "").strip()
    new = str(current or "").strip()
    if not new:
        return old or None
    if not old or new.lower() in old.lower():
        return new if not old else old
    if old.lower() in new.lower():
        return new
    return f"{old} - {new}"


def normalize_interview_datetime(
    proposed: str | None,
    availability_note: str | None,
    *,
    now: datetime | None = None,
) -> str | None:
    """Resolve an interview time without trusting a hallucinated past year."""
    current = now or datetime.now(VIETNAM_TZ)
    if current.tzinfo is None:
        current = current.replace(tzinfo=VIETNAM_TZ)
    else:
        current = current.astimezone(VIETNAM_TZ)

    proposed_text = str(proposed or "").strip()
    note = str(availability_note or "").strip().lower()

    parsed: datetime | None = None
    if proposed_text:
        try:
            parsed = datetime.fromisoformat(proposed_text.replace("Z", "+00:00"))
            parsed = parsed.replace(tzinfo=VIETNAM_TZ) if parsed.tzinfo is None else parsed.astimezone(VIETNAM_TZ)
        except ValueError:
            parsed = None

    day = month = hour = minute = None
    full_date = re.search(r"(?<!\d)(\d{1,2})\s*/\s*(\d{1,2})(?:\s*/\s*(\d{2,4}))?", note)
    if full_date:
        day, month = int(full_date.group(1)), int(full_date.group(2))
    else:
        month_match = re.search(r"th[aá]ng\s*(\d{1,2})", note)
        day_match = re.search(r"ng[aà]y\s*(\d{1,2})", note)
        if not day_match and month_match:
            day_match = re.search(r"(?:^|\D)(\d{1,2})(?:\s*(?:đi|l[uú]c|bu[oổ]i)|\s*$)", note)
        month = int(month_match.group(1)) if month_match else None
        day = int(day_match.group(1)) if day_match else None

    for time_match in re.finditer(
        r"(?<!\d)(\d{1,2})(?:(?:\s*:\s*(\d{1,2}))|(?:\s*h\s*(\d{1,2})?))\s*(?:gi[oờ])?",
        note,
    ):
        raw_time = time_match.group(0)
        if ":" in raw_time or "h" in raw_time or "giờ" in raw_time:
            hour = int(time_match.group(1))
            minute = int(time_match.group(2) or time_match.group(3) or 0)

    if day and month and hour is not None:
        year = current.year
        try:
            resolved = datetime(year, month, day, hour, minute or 0, tzinfo=VIETNAM_TZ)
            if resolved < current:
                resolved = resolved.replace(year=year + 1)
            return resolved.isoformat()
        except ValueError:
            return None

    if parsed and parsed >= current:
        return parsed.isoformat()
    return None
