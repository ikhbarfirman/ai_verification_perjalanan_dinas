from __future__ import annotations
import asyncio, json, re
from typing import List, Tuple
from ..clients.vllm_client import VLLMClient
from ..models.schemas import OCRDocument, DocumentAnalysis, CrossValidationResult, RemarkItem, ExpenseItem
from ..models.enums import VerificationStatus, Decision, FlagColor
from ..prompts.templates import (
    SYSTEM_PROMPT_EVIDENCE, SYSTEM_PROMPT_SPPD, SYSTEM_PROMPT_LAPORAN,
    SYSTEM_PROMPT_CROSS_VALIDATION, SYSTEM_PROMPT_FINAL, SYSTEM_PROMPT_CROSS_FINAL
)
from ..services.classification_service import ClassificationService
from ..services.rule_engine import rule_engine
from ..utils.json_parser import LLMJsonParser
from ..utils.logger import logger

def parse_remark_flexible(raw):
    try:
        if isinstance(raw, dict):
            ind = str(raw.get("indicator") or raw.get("id") or raw.get("code") or "E?").upper()
            status_raw = str(raw.get("status") or "VALID").upper().split()[0].split("(")[0].replace("-","_")
            if status_raw not in ["VALID","WARNING","ERROR","PENDING"]:
                status_raw = "VALID" if "VALID" in status_raw else "WARNING"

            return RemarkItem(
                indicator=ind,
                status=VerificationStatus(status_raw),
                description=str(raw.get("description") or raw.get("desc") or raw.get("message") or raw.get("title") or "")[:500],
                confidence=float(raw.get("confidence", raw.get("score", 0.85))),
                suggestion=str(raw.get("suggestion") or raw.get("fix") or raw.get("action") or "")[:300]
            )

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
    except Exception as e:
        logger.warning(f"Gagal parse remark {raw}: {e}")
        return RemarkItem(indicator="E?", status=VerificationStatus.WARNING, description=str(raw)[:500], confidence=0.6)
    return None

class AnalysisService:
    def __init__(self, vllm_client=None):
        self.vllm = vllm_client or VLLMClient()
        self.parser = LLMJsonParser()
        self.classifier = ClassificationService(self.vllm)

    async def _analyze_generic(self, ocr_doc: OCRDocument, system_prompt: str, label: str, with_classification: bool = True) -> DocumentAnalysis:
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

        # FIX UTAMA: handle extracted_data yang kadang list
        raw_extracted = parsed.get("extracted_data", {})
        if isinstance(raw_extracted, list):
            logger.warning(f"{label} LLM returned extracted_data as list, auto-fix to dict")
            raw_extracted = {"raw_items": raw_extracted} # bungkus jadi dict biar gak ValidationError
        if not isinstance(raw_extracted, dict):
            raw_extracted = {}

        # Jika evidence, lakukan klasifikasi multi-lembar
        expenses = []
        if with_classification and "Evidence" in label:
            expenses = await self.classifier.classify_expenses(extracted_text, ocr_doc.file_name)

        return DocumentAnalysis(
            doc_type=label,
            status=VerificationStatus(status_str),
            remarks=remarks,
            extracted_data=raw_extracted,
            raw_text=extracted_text[:2000],
            summary=parsed.get("summary",""),
            expenses=expenses
        )

    # async def analyze_evidence(self, ocr_doc): return await self._analyze_generic(ocr_doc, SYSTEM_PROMPT_EVIDENCE, "Evidence Expenses")
    async def analyze_evidence(self, ocr_doc):
        # Jalanin LLM dan classifier BARENG, jangan nunggu
        extracted_text = ocr_doc.markdown or json.dumps(ocr_doc.raw_json)[:8000]
        
        llm_task = asyncio.create_task(
            self._analyze_generic(ocr_doc, SYSTEM_PROMPT_EVIDENCE, "Evidence Expenses", with_classification=False)
        )
        cls_task = asyncio.create_task(
            self.classifier.classify_expenses(extracted_text, ocr_doc.file_name)
        )
        
        doc_analysis, expenses = await asyncio.gather(llm_task, cls_task)
        doc_analysis.expenses = expenses
        return doc_analysis

    # dan _analyze_generic tambahin param with_classification=False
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

    def _parse_cross_flexible(self, raw: dict):
        if not isinstance(raw, dict):
            return None
        try:
            # Normalisasi biar gak crash kalau LLM lupa field
            check_id = str(raw.get("check_id") or raw.get("id") or "CV?").upper()
            check_name = str(raw.get("check_name") or raw.get("name") or check_id)

            status_raw = str(raw.get("status", "WARNING")).upper().split()[0]
            if status_raw not in ["VALID","WARNING","ERROR","PENDING"]:
                status_raw = "WARNING"

            flag_raw = str(raw.get("flag_color") or raw.get("flag") or "YELLOW").upper()
            if flag_raw not in ["GREEN","YELLOW","RED"]:
                flag_raw = "YELLOW"

            return CrossValidationResult(
                check_id=check_id,
                check_name=check_name,
                status=VerificationStatus(status_raw),
                flag_color=FlagColor(flag_raw),
                description=str(raw.get("description", ""))[:500],
                confidence=float(raw.get("confidence", 0.85))
            )
        except Exception as e:
            logger.warning(f"Skip cross invalid {raw}: {e}")
            return None

    async def cross_validate_and_recommend(self, evidence, sppd, laporan, dp_amount=0):
        # 1. Deterministic dulu - GRATIS
        deterministic = []
        deterministic.extend(rule_engine.check_mandatory_expenses(evidence.expenses))
        deterministic.append(rule_engine.check_cv1_date_with_flag(evidence, sppd))
        deterministic.append(rule_engine.check_plafon(evidence, sppd))

        if dp_amount > 0:
            total = sum(e.amount for e in evidence.expenses)
            deterministic.append(rule_engine.check_dp_no_tolerance(dp_amount, total))

        # Satu call LLM untuk cross + final
        user_prompt = f"""
            DETERMINISTIC SUDAH: {[c.check_id for c in deterministic]}
            EVIDENCE: {json.dumps(evidence.extracted_data, ensure_ascii=False)[:2000]} Cats: {[e.category.value for e in evidence.expenses]}
            SPPD: {json.dumps(sppd.extracted_data, ensure_ascii=False)[:2000]}
            LAPORAN: {json.dumps(laporan.extracted_data, ensure_ascii=False)[:2000]}
            REMARKS: {[f'{r.indicator}:{r.status.value}' for r in evidence.remarks+sppd.remarks+laporan.remarks]}
        """

        raw = await self.vllm.chat_completion(SYSTEM_PROMPT_CROSS_FINAL, user_prompt, max_tokens=1024)
        parsed = self.parser.extract(raw)

        llm_checks = [CrossValidationResult(**cc) for cc in parsed.get("cross_checks", []) if cc.get("check_id") not in {c.check_id for c in deterministic}]

        for cc in parsed.get("cross_checks", []):
            obj = self._parse_cross_flexible(cc)
            if obj and obj.check_id not in {c.check_id for c in deterministic}:
                llm_checks.append(obj)        

        rec_str = str(parsed.get("recommendation","REVIEW")).upper()

        combined = deterministic + llm_checks
        cross_validation = sorted(
            {item.check_id: item for item in combined}.values(),
            key=lambda x: x.check_id
        )
        return cross_validation, Decision(rec_str), parsed.get("reasoning",""), float(parsed.get("confidence",0.7))

    # async def cross_validate(self, evidence, sppd, laporan, dp_amount=0):
    #     logger.info("🔗 Cross-validation + Rule Engine (sesuai checklist HR)")
    #     # Deterministic dulu (GRATIS & 100% akurat)
    #     deterministic = []

    #     # CEK rule engine (ada di rule engine.py)
    #     deterministic.extend(rule_engine.check_mandatory_expenses(evidence.expenses))
    #     deterministic.append(rule_engine.check_cv1_date_with_flag(evidence, sppd))
    #     deterministic.append(rule_engine.check_plafon(evidence, sppd))

    #     print("Deterministic:\n", deterministic)

    #     if dp_amount>0:
    #         total = sum(e.amount for e in evidence.expenses) or evidence.extracted_data.get("amount",0)
    #         if isinstance(total, str):
    #             import re
    #             total = int(re.sub(r"[^0-9]","",total) or 0)
    #         deterministic.append(rule_engine.check_dp_no_tolerance(dp_amount, total))

    #     # LLM untuk yang butuh reasoning
    #     user_prompt = f"""
    #             EVIDENCE: {json.dumps(evidence.extracted_data, ensure_ascii=False)} Expenses: {[e.category.value for e in evidence.expenses]}
    #             SPPD: {json.dumps(sppd.extracted_data, ensure_ascii=False)}
    #             LAPORAN: {json.dumps(laporan.extracted_data, ensure_ascii=False)}
    #             Deterministic sudah: {[c.check_id for c in deterministic]}

    #             Lengkapi CV2, CV3, CV4, CV5 yang belum. Output JSON cross_checks.
    #             """
    #     try:
    #         raw = await self.vllm.chat_completion(SYSTEM_PROMPT_CROSS_VALIDATION, user_prompt)
    #         parsed = self.parser.extract(raw)
    #         llm_checks = []
    #         for cc in parsed.get("cross_checks",[]):
    #             try:
    #                 if isinstance(cc, dict):
    #                     llm_checks.append(CrossValidationResult(**cc))
    #             except Exception as e:
    #                 logger.warning(f"Skip cross {cc}: {e}")
    #     except:
    #         llm_checks = []

    #     # Gabung, hindari duplikat check_id
    #     all_ids = {c.check_id for c in deterministic}
    #     final = deterministic + [c for c in llm_checks if c.check_id not in all_ids]
    #     return final

    # async def final_recommendation(self, evidence, sppd, laporan, cross):
    #     all_remarks = []
    #     for doc in [evidence, sppd, laporan]:
    #         for r in doc.remarks:
    #             all_remarks.append(f"[{doc.doc_type}] {r.indicator}: {r.status.value} - {r.description}")
    #     for c in cross:
    #         all_remarks.append(f"[{c.flag_color.value}] {c.check_id}: {c.status.value} - {c.description}")

    #     user_prompt = f"""
    #                     ALL REMARKS:
    #                     {chr(10).join(all_remarks)}

    #                     Statuses: Evidence={evidence.status.value}, SPPD={sppd.status.value}, Laporan={laporan.status.value}
    #                     Cross: {', '.join([f'{c.check_id}:{c.status.value}({c.flag_color.value})' for c in cross])}

    #                     Aturan:
    #                     - RED FLAG (GAGAL/REJECT): tgl kwitansi != periode, over plafond, boarding pass PP tidak sesuai
    #                     - YELLOW FLAG (REVIEW): tgl hotel di luar SPPD, toll/BBM tidak ada
    #                     - APPROVE jika semua WAJIB VALID

    #                     Output JSON recommendation.
    #                     """
    #     raw = await self.vllm.chat_completion(SYSTEM_PROMPT_FINAL, user_prompt, max_tokens=1024)
    #     parsed = self.parser.extract(raw)
    #     rec_str = str(parsed.get("recommendation","REVIEW")).upper().split()[0]
    #     if rec_str not in ["APPROVE","REVIEW","REJECT"]: rec_str="REVIEW"
    #     return (Decision(rec_str), parsed.get("reasoning",""), float(parsed.get("confidence",0.5)))
