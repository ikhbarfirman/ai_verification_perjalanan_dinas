from __future__ import annotations
import asyncio
from ..clients.docling_client import DoclingOCRClient
from ..clients.llama_parse_client import LlamaParseOCRClient
from ..models.schemas import OCRDocument
from ..models.enums import LPPDType
from ..utils.logger import logger

# # Using DOCLING
# class OCRService:
#     def __init__(self, docling_client=None):
#         self.docling = docling_client or DoclingOCRClient()

#     async def extract_all(self, evidence_path: str, sppd_path: str, laporan_path: str, lppd_type: LPPDType = LPPDType.REGULAR) -> dict:
#         logger.info(f"🚀 OCR Parallel - LPPD Type: {lppd_type.value} (evidence bisa 1-20 lembar)")
#         # Untuk docking, timeout lebih panjang karena 20 lembar
#         timeout_factor = 2 if lppd_type == LPPDType.DOCKING else 1
        
#         results = await asyncio.gather(
#             self.docling.extract_document(evidence_path, "Evidence Expenses"),
#             self.docling.extract_document(sppd_path, "SPPD"),
#             self.docling.extract_document(laporan_path, "Laporan"),
#         )
#         # Hitung quality score sederhana dari markdown length
#         for r in results:
#             # Jika hasil OCR pendek padahal file besar, kemungkinan buram/miring
#             if len(r.markdown) < 100:
#                 r.quality_score = 0.5
#                 logger.warning(f"⚠️ Quality rendah untuk {r.doc_type}: {r.file_name} - kemungkinan scan miring/buram (sesuai checklist HR)")
#             else:
#                 r.quality_score = 0.95

#         return {
#             "evidence": results[0],
#             "sppd": results[1],
#             "laporan": results[2]
#         }

# Using LlamaParse
class OCRService:
    def __init__(self, llama_client: LlamaParseOCRClient | None = None):
        self.parser = llama_client or LlamaParseOCRClient()

    async def extract_all(
        self,
        evidence_path: str,
        sppd_path: str,
        laporan_path: str,
        lppd_type: LPPDType = LPPDType.REGULAR,
    ) -> dict:
        logger.info(f"🚀 OCR Parallel (LlamaParse) — LPPD Type: {lppd_type.value}")

        timeout_factor = 2 if lppd_type == LPPDType.DOCKING else 1
        timeout = 120 * timeout_factor

        results = await asyncio.gather(
            asyncio.wait_for(
                self.parser.extract_document(evidence_path, "Evidence Expenses"),
                timeout=timeout,
            ),
            asyncio.wait_for(
                self.parser.extract_document(sppd_path, "SPPD"),
                timeout=timeout,
            ),
            asyncio.wait_for(
                self.parser.extract_document(laporan_path, "Laporan"),
                timeout=timeout,
            ),
        )

        for r in results:
            if len(r.markdown) < 100:
                r.quality_score = 0.5
                logger.warning(
                    f"⚠️ Low quality for {r.doc_type}: {r.file_name} — "
                    "likely blurry/tilted scan (per HR checklist)"
                )
            else:
                r.quality_score = 0.95

        return {
            "evidence": results[0],
            "sppd": results[1],
            "laporan": results[2],
        }