from __future__ import annotations
from datetime import datetime
from ..models.schemas import VerificationResult
from ..models.enums import LPPDType
from ..services.ocr_service import OCRService
from ..services.analysis_service import AnalysisService
from ..utils.logger import logger

class VerificationEngine:
    def __init__(self, ocr_service=None, analysis_service=None):
        self.ocr = ocr_service or OCRService()
        self.analysis = analysis_service or AnalysisService()

    async def verify_submission(self, submission_id: str, employee_id: str, employee_name: str,
                                evidence_path: str, sppd_path: str, laporan_path: str,
                                lppd_type: str = "REGULAR", dp_amount: int = 0) -> VerificationResult:
        try:
            lppd_enum = LPPDType(lppd_type.upper())
        except:
            lppd_enum = LPPDType.REGULAR

        result = VerificationResult(
            submission_id=submission_id,
            employee_id=employee_id,
            employee_name=employee_name,
            submission_date=datetime.now(),
            lppd_type=lppd_enum,
            dp_amount=dp_amount
        )

        logger.info(f"{'='*60}")
        logger.info(f"🚀 VERIFIKASI: {submission_id} | {employee_name} | Type: {lppd_enum.value} | DP: {dp_amount}")
        logger.info(f"{'='*60}")

        ocr_results = await self.ocr.extract_all(evidence_path, sppd_path, laporan_path, lppd_enum)
        analysis_results = await self.analysis.analyze_all(ocr_results)
        result.evidence_analysis = analysis_results["evidence"]
        result.sppd_analysis = analysis_results["sppd"]
        result.laporan_analysis = analysis_results["laporan"]

        # Total realization dari expenses yang sudah diklasifikasi
        total = sum(e.amount for e in result.evidence_analysis.expenses) if result.evidence_analysis.expenses else 0
        result.total_realization = total
        result.selisih_dp = total - dp_amount

        # result.cross_validations = await self.analysis.cross_validate(
        #     result.evidence_analysis, result.sppd_analysis, result.laporan_analysis, dp_amount
        # )

        # rec, reason, conf = await self.analysis.final_recommendation(
        #     result.evidence_analysis, result.sppd_analysis, result.laporan_analysis, result.cross_validations
        # )

        result.cross_validations, rec, reason, conf = await self.analysis.cross_validate_and_recommend(
            result.evidence_analysis, result.sppd_analysis, result.laporan_analysis, dp_amount
)
        result.ai_recommendation = rec
        result.ai_recommendation_reason = reason
        result.overall_confidence = conf

        # Tentukan flag color overall
        from ..models.enums import FlagColor
        has_red = any(c.flag_color == FlagColor.RED for c in result.cross_validations) or any(r.flag_color == FlagColor.RED for r in (result.evidence_analysis.remarks + result.sppd_analysis.remarks + result.laporan_analysis.remarks))
        has_yellow = any(c.flag_color == FlagColor.YELLOW for c in result.cross_validations)
        if has_red:
            result.flag_color = FlagColor.RED
        elif has_yellow:
            result.flag_color = FlagColor.YELLOW
        else:
            result.flag_color = FlagColor.GREEN

        logger.info(f"✅ DONE: {rec.value} ({conf:.0%}) Flag: {result.flag_color.value} Total: Rp {total:,}")
        return result
