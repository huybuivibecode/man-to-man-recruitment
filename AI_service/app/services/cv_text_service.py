from io import BytesIO
from pathlib import Path

from docx import Document
from pypdf import PdfReader


class CVTextService:
    """Extracts text from supported CV files without making recruitment decisions."""

    SUPPORTED = {".pdf", ".docx", ".txt"}

    def extract(self, filename: str, content: bytes) -> str:
        suffix = Path(filename).suffix.lower()
        if suffix == ".pdf":
            return "\n".join(page.extract_text() or "" for page in PdfReader(BytesIO(content)).pages).strip()
        if suffix == ".docx":
            return "\n".join(paragraph.text for paragraph in Document(BytesIO(content)).paragraphs).strip()
        if suffix == ".txt":
            return content.decode("utf-8", errors="replace").strip()
        return ""

    def is_cv(self, filename: str, content_type: str) -> bool:
        return Path(filename).suffix.lower() in self.SUPPORTED or content_type in {
            "application/pdf", "application/vnd.openxmlformats-officedocument.wordprocessingml.document", "text/plain"
        }
