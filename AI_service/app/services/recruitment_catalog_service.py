from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from typing import Any


def _normalize(value: str) -> str:
    value = unicodedata.normalize("NFKD", value or "")
    value = "".join(char for char in value if not unicodedata.combining(char))
    value = value.lower().replace("đ", "d")
    return " ".join(re.sub(r"[^a-z0-9]+", " ", value).split())


@dataclass(slots=True)
class CatalogSelection:
    catalog: list[dict[str, Any]]
    location_label: str | None
    matched_jobs: list[dict[str, Any]]
    total_jobs: int

    @property
    def location_detected(self) -> bool:
        return bool(self.location_label)


def select_jobs_for_location(
    message: str,
    catalog: list[dict[str, Any]],
    job_interests: list[dict[str, Any]] | None = None,
) -> CatalogSelection:
    """Rule-based location filter; the LLM never chooses which companies survive."""
    normalized_message = _normalize(message)
    rejected_ids = {
        str(item.get("job_opening_id"))
        for item in (job_interests or [])
        if item.get("interest_status") in {"rejected_by_candidate", "not_interested"}
    }
    candidates: list[tuple[int, str, dict[str, Any], dict[str, Any]]] = []
    labels: list[tuple[int, str]] = []
    for company in catalog:
        for job in company.get("job_openings") or []:
            if str(job.get("id")) in rejected_ids:
                continue
            location = job.get("recruitment_locations") or {}
            fields = (
                (4, location.get("industrial_zone")),
                (3, location.get("district")),
                (2, location.get("city")),
                (2, location.get("province")),
            )
            matches = [
                (score, str(label))
                for score, label in fields
                if label and _normalize(str(label)) in normalized_message
            ]
            if not matches:
                continue
            score, label = max(matches, key=lambda item: (item[0], len(item[1])))
            labels.append((score, label))
            candidates.append((score, str(company.get("company_name") or ""), company, job))

    if not candidates:
        return CatalogSelection([], None, [], 0)

    highest_scope = max(score for score, *_ in candidates)
    candidates = [item for item in candidates if item[0] == highest_scope]
    location_label = max(
        (label for score, label in labels if score == highest_scope),
        key=len,
    )
    candidates.sort(key=lambda item: (_normalize(item[1]), _normalize(str(item[3].get("job_title") or ""))))

    filtered: list[dict[str, Any]] = []
    jobs: list[dict[str, Any]] = []
    for _, _, company, job in candidates:
        company_copy = {key: value for key, value in company.items() if key != "job_openings"}
        company_copy["job_openings"] = [job]
        filtered.append(company_copy)
        jobs.append({"company": company_copy, "job": job})
    return CatalogSelection(filtered, location_label, jobs, len(jobs))


def discovery_message(selection: CatalogSelection, limit: int = 10) -> str | None:
    if not selection.location_detected or not selection.matched_jobs:
        return None
    visible = selection.matched_jobs[:limit]
    items = []
    for item in visible:
        company = item["company"]
        job = item["job"]
        location = job.get("recruitment_locations") or {}
        company_name = company.get("short_name") or company.get("company_name")
        job_title = str(job.get("job_title") or "việc làm").strip()
        place = location.get("industrial_zone") or location.get("district") or location.get("city")
        details = f"{job_title} – {place}" if place else job_title
        items.append(f"• {company_name} ({details})")
    remainder = selection.total_jobs - len(visible)
    paragraphs = [f"Tại {selection.location_label} hiện có:", "\n".join(items)]
    if remainder > 0:
        paragraphs.append(f"Ngoài ra còn {remainder} công việc khác trong khu vực.")
    paragraphs.append("Bạn muốn tìm hiểu công việc nào ạ?")
    return "\n\n".join(paragraphs)
