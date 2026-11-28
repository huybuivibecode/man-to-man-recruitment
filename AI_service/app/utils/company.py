import re


COMPANY_PATTERNS = {
    "murata": re.compile(r"\bmurata\b", re.IGNORECASE),
    "daiwa": re.compile(r"\bdaiwa\b", re.IGNORECASE),
}


def detect_company(text: str) -> str | None:
    """Return the explicitly mentioned supported company, if any."""

    mentions = [
        (match.start(), company)
        for company, pattern in COMPANY_PATTERNS.items()
        for match in pattern.finditer(text or "")
    ]
    return max(mentions)[1] if mentions else None
