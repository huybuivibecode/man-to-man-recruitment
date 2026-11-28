"""NODE 1 - CHIA TÀI LIỆU THÀNH CHUNK.

Vai trò của node
================
Node này nhận các tài liệu Markdown trong thư mục ``knowledge`` và chia chúng
thành những đoạn nhỏ có ý nghĩa để chuyển sang Node Embedding.

Đầu vào
=======
- Đường dẫn một file Markdown hoặc thư mục ``knowledge``.
- Metadata YAML ở đầu tài liệu như ``doc_id``, ``company`` và ``doc_type``.
- Hai thông số cấu hình: ``max_chars=1400`` và ``overlap_chars=200``.

Phương pháp chunk
=================
Pipeline sử dụng phương pháp kết hợp:

1. Chia theo cấu trúc tiêu đề Markdown ``#``, ``##``, ``###``.
2. Nếu một mục dài hơn giới hạn, chia tiếp theo đoạn văn.
3. Giữ 200 ký tự cuối của chunk trước ở đầu chunk sau để bảo toàn ngữ cảnh.
4. Gắn tên tài liệu và tên mục vào đầu từng chunk.
5. Tạo ``chunk_id`` từ doc_id, thứ tự và SHA-1 của nội dung.

Đây là phương pháp chia theo cấu trúc và ngữ nghĩa gần đúng, không phải chia cố
định theo token. Nó phù hợp với JD, bảng lương, hồ sơ và FAQ vì các tài liệu này
có tiêu đề rõ ràng. Một nội dung về lương sẽ không bị trộn với yêu cầu hồ sơ nếu
chúng nằm ở hai mục Markdown khác nhau.

Đầu ra
======
Danh sách ``DocumentChunk``. Mỗi phần tử chứa nội dung, công ty, loại tài liệu,
tên mục, file nguồn và metadata về cách chunk.

Node kế tiếp
============
Đầu ra được chuyển sang ``embedding.py`` để tạo vector 768 chiều.
"""

from __future__ import annotations

import hashlib
import re
import unicodedata
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

import yaml


CITY_ALIASES = {
    "da nang": "Đà Nẵng",
    "quang nam": "Quảng Nam",
    "hai phong": "Hải Phòng",
    "bac ninh": "Bắc Ninh",
    "ha nam": "Hà Nam",
    "ninh binh": "Ninh Bình",
    "phu tho": "Phú Thọ",
    "vinh phuc": "Vĩnh Phúc",
    "nghe an": "Nghệ An",
}

INDUSTRIAL_ZONE_ALIASES = {
    "kcn hoa khanh": "KCN Hòa Khánh",
    "kcn thuy san tho quang": "KCN Thủy sản Thọ Quang",
    "kcn dien nam dien ngoc": "KCN Điện Nam - Điện Ngọc",
    "khu cong nghe cao": "Khu Công nghệ cao Đà Nẵng",
}


def _ascii_key(value: str) -> str:
    normalized = unicodedata.normalize("NFKD", value)
    return " ".join(
        "".join(char for char in normalized if not unicodedata.combining(char))
        .lower()
        .replace("đ", "d")
        .split()
    )


def _slug(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", _ascii_key(value)).strip("-")


def extract_recruitment_scope(frontmatter: dict[str, Any], body: str) -> dict[str, Any]:
    """Trích xuất phạm vi địa lý tối thiểu để lọc JD theo thành phố.

    Nội dung nghiệp vụ như lương, ca và thưởng không được tách thành cột. Chúng
    tiếp tục nằm trong chunk để RAG trả lời. Hàm này chỉ chuẩn hóa company, city,
    khu vực và mã công việc từ YAML frontmatter.
    """
    raw_location = str(frontmatter.get("location") or "").strip()
    location_head, _, location_detail = raw_location.partition(",")
    raw_cities = [part.strip() for part in location_head.split("/") if part.strip()]
    cities = [CITY_ALIASES.get(_ascii_key(city), city) for city in raw_cities]
    primary_city = cities[0] if cities else None

    company_code = str(frontmatter.get("company") or "all").strip().lower()
    company_match = re.search(
        r"^(?:Doanh nghiệp|Nhà máy):\s*\*\*(.+?)\*\*",
        body,
        re.MULTILINE | re.IGNORECASE,
    )
    company_name = (
        company_match.group(1).strip(" —-")
        if company_match
        else company_code.replace("-", " ").title()
    )
    job_code = str(frontmatter.get("doc_id") or "").strip() or None
    position = str(frontmatter.get("position") or "").strip() or None
    title_match = re.search(
        r"^#\s*JD tuyển dụng\s*[—-]\s*(.+?)\s+Công ty\b",
        body,
        re.MULTILINE | re.IGNORECASE,
    )
    job_title = title_match.group(1).strip() if title_match else None
    raw_industrial_zone = location_detail.strip()
    industrial_zone = (
        INDUSTRIAL_ZONE_ALIASES.get(_ascii_key(raw_industrial_zone), raw_industrial_zone)
        if raw_industrial_zone
        else None
    )
    location_code = (
        _slug(f"{primary_city}-{industrial_zone}")
        if primary_city
        else None
    )
    return {
        "company_code": company_code,
        "company_name": company_name,
        "city": primary_city,
        "cities": cities,
        "location_raw": raw_location or None,
        "location_code": location_code,
        "industrial_zone": industrial_zone,
        "job_code": job_code,
        "position": position,
        "job_title": job_title,
    }


@dataclass(slots=True)
class DocumentChunk:
    chunk_id: str
    document_id: str
    title: str
    section_title: str
    company: str
    document_type: str
    content: str
    source_file: str
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def parse_markdown(file_path: Path) -> tuple[dict[str, Any], str]:
    """NODE 1.1: tách YAML frontmatter và phần nội dung Markdown."""
    text = file_path.read_text(encoding="utf-8-sig")
    match = re.match(r"^---\s*\r?\n(.*?)\r?\n---\s*\r?\n?(.*)$", text, re.DOTALL)
    if not match:
        return {}, text.strip()
    metadata = yaml.safe_load(match.group(1)) or {}
    if not isinstance(metadata, dict):
        raise ValueError(f"YAML frontmatter must be an object: {file_path}")
    return metadata, match.group(2).strip()


def _sections(body: str, fallback_title: str) -> tuple[str, list[tuple[str, str]]]:
    """NODE 1.2: chia nội dung thành các mục dựa trên heading Markdown."""
    main_title = fallback_title
    current_section = fallback_title
    current_lines: list[str] = []
    result: list[tuple[str, str]] = []

    def flush() -> None:
        content = "\n".join(current_lines).strip()
        if content:
            result.append((current_section, content))
        current_lines.clear()

    for line in body.splitlines():
        heading = re.match(r"^(#{1,3})\s+(.+?)\s*$", line)
        if not heading:
            current_lines.append(line)
            continue
        flush()
        heading_text = heading.group(2).strip()
        if len(heading.group(1)) == 1:
            main_title = heading_text
        current_section = heading_text
    flush()
    return main_title, result


def _split_long_section(text: str, max_chars: int, overlap_chars: int) -> list[str]:
    """NODE 1.3: chia mục dài theo đoạn văn và thêm phần giao nhau."""
    if len(text) <= max_chars:
        return [text]

    paragraphs = [part.strip() for part in re.split(r"\n\s*\n", text) if part.strip()]
    pieces: list[str] = []
    current = ""
    for paragraph in paragraphs:
        candidates = [paragraph[i : i + max_chars] for i in range(0, len(paragraph), max_chars)]
        for candidate in candidates:
            combined = f"{current}\n\n{candidate}".strip() if current else candidate
            if current and len(combined) > max_chars:
                pieces.append(current)
                overlap = current[-overlap_chars:].lstrip() if overlap_chars else ""
                current = f"{overlap}\n\n{candidate}".strip()
            else:
                current = combined
    if current:
        pieces.append(current)
    return pieces


def chunk_file(
    file_path: Path,
    *,
    max_chars: int = 1400,
    overlap_chars: int = 200,
) -> list[DocumentChunk]:
    """NODE 1.4: tạo toàn bộ chunk có metadata và ID ổn định cho một file."""
    if max_chars <= 0 or overlap_chars < 0 or overlap_chars >= max_chars:
        raise ValueError("Require max_chars > 0 and 0 <= overlap_chars < max_chars")

    frontmatter, body = parse_markdown(file_path)
    scope = extract_recruitment_scope(frontmatter, body)
    document_id = str(frontmatter.get("doc_id") or file_path.stem)
    company = str(frontmatter.get("company") or "all")
    document_type = str(frontmatter.get("doc_type") or "general")
    main_title, sections = _sections(body, file_path.stem)
    chunks: list[DocumentChunk] = []

    for section_title, section_text in sections:
        prefix = f"# {main_title}\n## {section_title}\n\n"
        content_limit = max(200, max_chars - len(prefix))
        for part in _split_long_section(section_text, content_limit, overlap_chars):
            content = f"{prefix}{part}".strip()
            index = len(chunks) + 1
            digest = hashlib.sha1(content.encode("utf-8")).hexdigest()[:10]
            chunk_id = f"{document_id}-{index:03d}-{digest}"
            metadata = {
                **frontmatter,
                **scope,
                "source_file": file_path.name,
                "section_title": section_title,
                "chunk_index": index,
                "chunk_method": "markdown_heading_paragraph_overlap",
                "max_chars": max_chars,
                "overlap_chars": overlap_chars,
            }
            chunks.append(
                DocumentChunk(
                    chunk_id=chunk_id,
                    document_id=document_id,
                    title=main_title,
                    section_title=section_title,
                    company=company,
                    document_type=document_type,
                    content=content,
                    source_file=file_path.name,
                    metadata=metadata,
                )
            )
    return chunks


def chunk_knowledge_directory(knowledge_dir: Path) -> list[DocumentChunk]:
    """NODE 1.5: chunk mọi file Markdown, trừ README, trong kho tri thức."""
    if not knowledge_dir.is_dir():
        raise FileNotFoundError(f"Knowledge directory not found: {knowledge_dir}")
    chunks: list[DocumentChunk] = []
    for file_path in sorted(knowledge_dir.glob("*.md")):
        if file_path.name.lower() != "readme.md":
            chunks.extend(chunk_file(file_path))
    return chunks
