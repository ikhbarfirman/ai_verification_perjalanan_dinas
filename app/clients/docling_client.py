from __future__ import annotations
import os
import json
import httpx
from tenacity import retry, stop_after_attempt, wait_exponential
from ..config import settings
from ..utils.logger import logger
from ..models.schemas import OCRDocument


def _local_fallback_extract(file_path: str) -> tuple[str, int]:
    """Local fallback: extract raw text from PDF without fake data."""
    text = ""
    page_count = 0

    try:
        import pdfplumber
        with pdfplumber.open(file_path) as pdf:
            page_count = len(pdf.pages)
            for i, page in enumerate(pdf.pages[:50]):
                page_text = page.extract_text() or ""
                if page_text.strip():
                    text += f"\n\n--- Page {i + 1} ---\n\n{page_text}"
        if text.strip():
            logger.info(f"[Fallback] pdfplumber: {page_count} pages, {len(text)} chars")
            return text, page_count
    except Exception as e:
        logger.warning(f"[Fallback] pdfplumber failed: {e}")

    try:
        import fitz
        doc = fitz.open(file_path)
        page_count = len(doc)
        for i in range(min(len(doc), 50)):
            page_text = doc[i].get_text()
            if page_text.strip():
                text += f"\n\n--- Page {i + 1} ---\n\n{page_text}"
        doc.close()
        if text.strip():
            logger.info(f"[Fallback] PyMuPDF: {page_count} pages, {len(text)} chars")
            return text, page_count
    except Exception as e:
        logger.warning(f"[Fallback] PyMuPDF failed: {e}")

    return "[EXTRACTION FAILED] No readable text found.", 0


class DoclingOCRClient:
    def __init__(self, base_url: str | None = None, api_key: str | None = None):
        self.base_url = (base_url or settings.docling_url).rstrip("/")
        self.api_key = api_key or settings.docling_api_key
        self.headers = {}
        if self.api_key:
            self.headers["X-Api-Key"] = self.api_key
        self.use_fallback = os.getenv("USE_LOCAL_OCR_FALLBACK", "true").lower() == "true"

    def _parse_docling_response(self, result: dict | list, doc_type: str) -> tuple[str, str, int, dict]:
        """
        Aggressively parse various Docling response formats.
        Returns: (markdown, raw_text, page_count, metadata)
        """
        markdown_parts = []
        raw_parts = []
        page_count = 1
        metadata = {}

        # --- Format 1: Nested document object ---
        if isinstance(result, dict) and "document" in result:
            doc = result["document"]
            if isinstance(doc, dict):
                markdown_parts.append(doc.get("md_content") or doc.get("markdown") or doc.get("text", ""))
                page_count = doc.get("page_count", page_count)
                if "pages" in doc and isinstance(doc["pages"], list):
                    for i, page in enumerate(doc["pages"]):
                        if isinstance(page, dict):
                            page_md = page.get("md_content") or page.get("markdown") or page.get("text", "")
                            if page_md:
                                markdown_parts.append(f"\n\n--- Page {i+1} ---\n\n{page_md}")
                metadata = doc.get("metadata", {})

        # --- Format 2: Flat response with md_content ---
        if isinstance(result, dict):
            flat_md = result.get("md_content") or result.get("markdown") or result.get("text", "")
            if flat_md and not any(flat_md in part for part in markdown_parts):
                markdown_parts.append(flat_md)
            page_count = result.get("page_count") or result.get("num_pages", page_count)
            metadata = result.get("metadata", metadata)

        # --- Format 3: List of pages ---
        if isinstance(result, list):
            page_count = len(result)
            for i, page in enumerate(result):
                if isinstance(page, dict):
                    page_md = page.get("md_content") or page.get("markdown") or page.get("text", "")
                    if page_md:
                        markdown_parts.append(f"\n\n--- Page {i+1} ---\n\n{page_md}")
                elif isinstance(page, str):
                    markdown_parts.append(f"\n\n--- Page {i+1} ---\n\n{page}")

        # --- Format 4: Deep nested text extraction ---
        if isinstance(result, dict) and not any(markdown_parts):
            # Try to find any string field that looks like markdown
            def _deep_extract(obj, depth=0):
                found = []
                if depth > 5:
                    return found
                if isinstance(obj, dict):
                    for k, v in obj.items():
                        if k in ("md_content", "markdown", "text", "content", "body") and isinstance(v, str) and len(v) > 20:
                            found.append(v)
                        elif isinstance(v, (dict, list)):
                            found.extend(_deep_extract(v, depth+1))
                elif isinstance(obj, list):
                    for item in obj:
                        found.extend(_deep_extract(item, depth+1))
                return found

            deep_texts = _deep_extract(result)
            if deep_texts:
                markdown_parts.extend(deep_texts[:10])  # limit to avoid noise

        # Combine everything
        full_markdown = "\n\n".join(p for p in markdown_parts if p.strip())
        
        # If still empty, dump the response as string
        if not full_markdown.strip():
            full_markdown = f"[DOCLING RAW RESPONSE]\n{json.dumps(result, indent=2, ensure_ascii=False)[:20000]}"

        # Build raw_text (strip markdown syntax for LLM consumption)
        raw_text = full_markdown
        for char in "#*`>_-":
            raw_text = raw_text.replace(char, " ")
        raw_text = " ".join(raw_text.split())  # normalize whitespace

        return full_markdown, raw_text, page_count, metadata

    @retry(stop=stop_after_attempt(3), wait=wait_exponential(multiplier=1, min=2, max=10))
    async def extract_document(self, file_path: str, doc_type: str = "Unknown") -> OCRDocument:
        if not os.path.exists(file_path):
            raise FileNotFoundError(f"File not found: {file_path}")

        file_name = os.path.basename(file_path)
        url = f"{self.base_url}/convert/file"
        
        # Dynamic timeout: larger files get more time
        file_size = os.path.getsize(file_path)
        timeout = max(settings.ocr_timeout, 30 + (file_size // (500 * 1024)) * 15)  # +15s per 500KB
        logger.info(f"[Docling] {doc_type}: {file_path} ({file_size/1024:.0f}KB) -> {url} (timeout={timeout}s)")

        try:
            async with httpx.AsyncClient(timeout=timeout) as client:
                with open(file_path, "rb") as f:
                    files = {"files": (file_name, f, "application/pdf")}
                    response = await client.post(url, headers=self.headers, files=files)

            if response.status_code != 200:
                logger.error(f"[Docling] HTTP {response.status_code} for {doc_type}: {response.text[:300]}")
                if self.use_fallback:
                    md, pages = _local_fallback_extract(file_path)
                    return OCRDocument(
                        file_name=file_name,
                        doc_type=doc_type,
                        markdown=md,
                        raw_text=md,
                        raw_json={"fallback": True, "http_status": response.status_code, "docling_response": response.text[:1000]},
                        page_count=pages,
                        quality_score=0.5,
                    )
                raise RuntimeError(f"Docling HTTP {response.status_code}")

            result = response.json()
            markdown, raw_text, page_count, metadata = self._parse_docling_response(result, doc_type)

            # Quality heuristic
            quality = 0.95 if len(markdown) > 500 else 0.8 if len(markdown) > 100 else 0.5
            if page_count > 1 and len(markdown) < page_count * 50:
                quality = 0.4  # Suspiciously little text per page
                logger.warning(f"[Docling] Low text density for {doc_type}: {len(markdown)} chars across {page_count} pages")

            return OCRDocument(
                file_name=file_name,
                doc_type=doc_type,
                markdown=markdown,
                raw_text=raw_text,
                raw_json={"docling_response": result, "parsed_metadata": metadata},
                page_count=page_count,
                quality_score=quality,
            )

        except (httpx.ConnectError, httpx.ConnectTimeout, httpx.ReadTimeout, httpx.WriteTimeout) as e:
            logger.error(f"[Docling] Timeout/Connection: {e}")
            if self.use_fallback:
                md, pages = _local_fallback_extract(file_path)
                return OCRDocument(
                    file_name=file_name,
                    doc_type=doc_type,
                    markdown=md,
                    raw_text=md,
                    raw_json={"fallback": True, "error": str(e), "error_type": type(e).__name__},
                    page_count=pages,
                    quality_score=0.4,
                )
            raise

        except Exception as e:
            logger.error(f"[Docling] Unexpected error: {e}")
            if self.use_fallback:
                md, pages = _local_fallback_extract(file_path)
                return OCRDocument(
                    file_name=file_name,
                    doc_type=doc_type,
                    markdown=md,
                    raw_text=md,
                    raw_json={"fallback": True, "error": str(e), "error_type": type(e).__name__},
                    page_count=pages,
                    quality_score=0.4,
                )
            raise