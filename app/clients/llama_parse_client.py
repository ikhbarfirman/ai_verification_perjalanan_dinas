from __future__ import annotations
import os
from llama_parse import LlamaParse
from ..models.schemas import OCRDocument
from ..utils.logger import logger


class LlamaParseOCRClient:
    """Async wrapper around LlamaParse for document OCR extraction."""

    def __init__(
        self,
        api_key: str | None = None,
        result_type: str = "markdown",
        language: str = "id",
    ):
        self.api_key = api_key or os.getenv("LLAMA_CLOUD_API_KEY")
        if not self.api_key:
            raise ValueError(
                "LlamaParse API key required. Pass api_key=... or set LLAMA_CLOUD_API_KEY."
            )

        self.parser = LlamaParse(
            api_key=self.api_key,
            result_type=result_type,
            verbose=True,
            language=language,
        )
        self.result_type = result_type

    async def extract_document(self, file_path: str, doc_type: str) -> OCRDocument:
        """Extract text from a single document using LlamaParse."""
        logger.info(f"📄 LlamaParse extracting: {doc_type} — {file_path}")

        try:
            documents = await self.parser.aload_data(file_path)

            full_text = "\n\n".join(doc.text for doc in documents)
            file_name = file_path.split("/")[-1]

            # Build a raw_json payload from LlamaParse metadata if available
            raw_json = {
                "source": "llama_parse",
                "result_type": self.result_type,
                "page_count": len(documents),
                "pages": [
                    {
                        "page_number": i + 1,
                        "text_length": len(doc.text),
                        "metadata": doc.metadata if hasattr(doc, "metadata") else {},
                    }
                    for i, doc in enumerate(documents)
                ],
            }

            return OCRDocument(
                file_name=file_name,
                doc_type=doc_type,
                markdown=full_text,
                raw_text=full_text,
                page_count=len(documents),
                raw_json=raw_json,  # <-- FIXED: was missing
            )

        except Exception as e:
            logger.error(f"❌ LlamaParse failed for {doc_type}: {e}")
            return OCRDocument(
                file_name=file_path.split("/")[-1],
                doc_type=doc_type,
                markdown="",
                raw_text="",
                page_count=0,
                raw_json={"source": "llama_parse", "error": str(e)},  # <-- FIXED
                error=str(e),
            )