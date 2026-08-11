from __future__ import annotations
import asyncio, json, re
from typing import List, Tuple
from ..clients.vllm_client import VLLMClient
from ..models.schemas import OCRDocument, DocumentAnalysis, CrossValidationResult, RemarkItem, ExpenseItem
from ..models.enums import VerificationStatus, Decision, ExpenseCategory, FlagColor
from ..prompts.templates import (
    SYSTEM_PROMPT_EVIDENCE, SYSTEM_PROMPT_SPPD, SYSTEM_PROMPT_LAPORAN,
    SYSTEM_PROMPT_CROSS_VALIDATION, SYSTEM_PROMPT_FINAL
)
from ..services.classification_service import ClassificationService
from ..services.rule_engine import rule_engine
from ..utils.json_parser import LLMJsonParser
from ..utils.logger import logger

def parse_remark_flexible(raw):
    if isinstance(raw, dict):
        try:
            if "status" in raw and isinstance(raw["status"], str):
                raw["status"] = raw["status"].upper().split()[0].split("(")[0].replace("-","_")
                if raw["status"] not in ["VALID","WARNING","ERROR","PENDING"]:
                    raw["status"] = "VALID"
            return RemarkItem(**raw)
        except: return None
    if isinstance(raw, str):
        text = raw.strip()
        m = re.match(r"(?P<ind>[A-Z]+\d+)\s*[-:—]+\s*(?P<title>[^:]+):\s*(?P<status>VALID|WARNING|ERROR)?\s*\(?-?\s*(?P<desc>.*)", text, re.I)
        if m:
            ind = m.group("ind").upper()
            st = (m.group("status") or "VALID").upper().split()[0]
            desc = m.group("desc").strip("() ").strip() or m.group("title").strip()
            return RemarkItem(indicator=ind, status=VerificationStatus(st), description=desc[:500], confidence=0.85)
        return RemarkItem(indicator="L?", status=VerificationStatus.VALID, description=text[:500], confidence=0.6)
    return None

class AnalysisService:
    def __init__(self, vllm_client=None):
        self.vllm = vllm_client or VLLMClient()
        self.parser = LLMJsonParser()
        self.classifier = ClassificationService(self.vllm)

    async def _analyze_generic(self, ocr_doc: OCRDocument, system_prompt: str, label: str) -> DocumentAnalysis:
        logger.info(f"🔍 Analyzing {label}... quality={ocr_doc.quality_score}")
        extracted_text = ocr_doc.markdown or json.dumps(ocr_doc.raw_json)[:8000]
        if ocr_doc.quality_score < 0.7:
            extracted_text = f"[WARNING: Dokumen kualitas rendah, scan miring/buram]\n{extracted_text}"

        user_prompt = f"""OCR {label} (LPPD Type bisa regular/docking, kualitas variatif):
                --- OCR ---
                {extracted_text[:8000]}
                --- END ---
                Output HANYA JSON valid."""

        raw_response = await self.vllm.chat_completion(system_prompt, user_prompt)
        try:
            parsed = self.parser.extract(raw_response)
        except Exception as e:
            logger.error(f"Parse fail {label}: {e}")
            return DocumentAnalysis(doc_type=label, status=VerificationStatus.PENDING, raw_text=extracted_text[:2000], summary=f"Parse error: {e}")

        remarks = []
        for r in parsed.get("remarks", []):
            item = parse_remark_flexible(r)
            if item: remarks.append(item)

        status_str = str(parsed.get("overall_status","PENDING")).upper().split()[0].split("(")[0]
        if status_str not in ["VALID","WARNING","ERROR","PENDING"]: status_str="WARNING" if remarks else "PENDING"

        # Jika evidence, lakukan klasifikasi multi-lembar
        expenses = []
        if "Evidence" in label:
            expenses = await self.classifier.classify_expenses(extracted_text, ocr_doc.file_name)

        return DocumentAnalysis(
            doc_type=label,
            status=VerificationStatus(status_str),
            remarks=remarks,
            extracted_data=parsed.get("extracted_data",{}),
            raw_text=extracted_text[:2000],
            summary=parsed.get("summary",""),
            expenses=expenses
        )

    async def analyze_evidence(self, ocr_doc): return await self._analyze_generic(ocr_doc, SYSTEM_PROMPT_EVIDENCE, "Evidence Expenses")
    async def analyze_sppd(self, ocr_doc): return await self._analyze_generic(ocr_doc, SYSTEM_PROMPT_SPPD, "SPPD")
    async def analyze_laporan(self, ocr_doc): return await self._analyze_generic(ocr_doc, SYSTEM_PROMPT_LAPORAN, "Laporan Pekerjaan")

    async def analyze_all(self, ocr_results):
        logger.info("🤖 Parallel LLM analysis + Classification (1-20 lembar)")
        results = await asyncio.gather(
            self.analyze_evidence(ocr_results["evidence"]),
            self.analyze_sppd(ocr_results["sppd"]),
            self.analyze_laporan(ocr_results["laporan"]),
        )
        return {"evidence": results[0], "sppd": results[1], "laporan": results[2]}

    async def cross_validate(self, evidence, sppd, laporan, dp_amount=0):
        logger.info("🔗 Cross-validation + Rule Engine (sesuai checklist HR)")
        # Deterministic dulu (GRATIS & 100% akurat)
        deterministic = []

        # CEK rule engine (ada di rule engine.py)
        deterministic.extend(rule_engine.check_mandatory_expenses(evidence.expenses))
        deterministic.append(rule_engine.check_cv1_date_with_flag(evidence, sppd))
        deterministic.append(rule_engine.check_plafon(evidence, sppd))
        deterministic.append(rule_engine.check_keaslian(evidence))

        print("Deterministic:\n", deterministic)

        if dp_amount>0:
            total = sum(e.amount for e in evidence.expenses) or evidence.extracted_data.get("amount",0)
            if isinstance(total, str):
                import re
                total = int(re.sub(r"[^0-9]","",total) or 0)
            deterministic.append(rule_engine.check_dp_no_tolerance(dp_amount, total))

        # LLM untuk yang butuh reasoning
        user_prompt = f"""
                EVIDENCE: {json.dumps(evidence.extracted_data, ensure_ascii=False)} Expenses: {[e.category.value for e in evidence.expenses]}
                SPPD: {json.dumps(sppd.extracted_data, ensure_ascii=False)}
                LAPORAN: {json.dumps(laporan.extracted_data, ensure_ascii=False)}
                Deterministic sudah: {[c.check_id for c in deterministic]}

                Lengkapi CV2, CV3, CV4, CV5 yang belum. Output JSON cross_checks.
                """
        try:
            raw = await self.vllm.chat_completion(SYSTEM_PROMPT_CROSS_VALIDATION, user_prompt)
            parsed = self.parser.extract(raw)
            llm_checks = []
            for cc in parsed.get("cross_checks",[]):
                try:
                    if isinstance(cc, dict):
                        llm_checks.append(CrossValidationResult(**cc))
                except Exception as e:
                    logger.warning(f"Skip cross {cc}: {e}")
        except:
            llm_checks = []

        # Gabung, hindari duplikat check_id
        all_ids = {c.check_id for c in deterministic}
        final = deterministic + [c for c in llm_checks if c.check_id not in all_ids]
        return final

    async def final_recommendation(self, evidence, sppd, laporan, cross):
        all_remarks = []
        for doc in [evidence, sppd, laporan]:
            for r in doc.remarks:
                all_remarks.append(f"[{doc.doc_type}] {r.indicator}: {r.status.value} - {r.description}")
        for c in cross:
            all_remarks.append(f"[{c.flag_color.value}] {c.check_id}: {c.status.value} - {c.description}")

        user_prompt = f"""
                        ALL REMARKS:
                        {chr(10).join(all_remarks)}

                        Statuses: Evidence={evidence.status.value}, SPPD={sppd.status.value}, Laporan={laporan.status.value}
                        Cross: {', '.join([f'{c.check_id}:{c.status.value}({c.flag_color.value})' for c in cross])}

                        Aturan Waruna:
                        - RED FLAG (GAGAL/REJECT): tgl kwitansi != periode, over plafond, tidak asli, boarding pass PP tidak sesuai
                        - YELLOW FLAG (REVIEW): tgl hotel di luar SPPD, toll/BBM tidak ada
                        - APPROVE jika semua WAJIB VALID

                        Output JSON recommendation.
                        """
        raw = await self.vllm.chat_completion(SYSTEM_PROMPT_FINAL, user_prompt, max_tokens=1024)
        parsed = self.parser.extract(raw)
        rec_str = str(parsed.get("recommendation","REVIEW")).upper().split()[0]
        if rec_str not in ["APPROVE","REVIEW","REJECT"]: rec_str="REVIEW"
        return (Decision(rec_str), parsed.get("reasoning",""), float(parsed.get("confidence",0.5)))
