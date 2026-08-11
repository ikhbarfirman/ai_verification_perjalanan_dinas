from __future__ import annotations
"""
Klasifikasi Pengeluaran - WAJIB sesuai checklist HR Waruna:
Boarding Pass, Toll, BBM, Struk Pembayaran, Hotel, dll
"""
import re
from typing import List
from ..models.schemas import ExpenseItem
from ..models.enums import ExpenseCategory
from ..clients.vllm_client import VLLMClient
from ..utils.json_parser import LLMJsonParser
from ..utils.logger import logger

SYSTEM_PROMPT_CLASSIFY = """Anda adalah classifier struk perjalanan dinas.

Kategori WAJIB:
- BOARDING_PASS: boarding pass pesawat/kapal berangkat & pulang (MANDATORY)
- TOLL: struk toll
- BBM: struk bensin/SPBU
- HOTEL: kwitansi hotel/penginapan
- MEAL: struk makan
- TRANSPORT: taxi, ojek, bus
- PAYMENT_RECEIPT: struk pembayaran umum (MANDATORY)
- OTHER: lainnya
- UNKNOWN: tidak jelas

Output WAJIB JSON:
{
  "expenses": [
    {
      "page": 1,
      "category": "BOARDING_PASS",
      "merchant_name": "Garuda Indonesia",
      "transaction_date": "15-03-2025",
      "amount_raw": "Rp 1.200.000",
      "amount": 1200000,
      "location": "CGK-SUB",
      "is_original": true,
      "confidence": 0.95,
      "description": "Boarding pass CGK-SUB"
    }
  ]
}

Aturan:
- 1 halaman bisa 1 expense, tapi 1 PDF 10-20 halaman bisa banyak expense
- Boarding pass berangkat & pulang itu MANDATORY - harus ada 2
- Tanggal format DD-MM-YYYY
- amount harus angka tanpa titik/koma
"""

class ClassificationService:
    def __init__(self, vllm_client=None):
        self.vllm = vllm_client or VLLMClient()
        self.parser = LLMJsonParser()

    async def classify_expenses(self, ocr_markdown: str, file_name: str = "") -> List[ExpenseItem]:
        """Klasifikasi multi-lembar struk (1-20 halaman)"""
        logger.info(f"🏷️ Classifying expenses from {file_name} ({len(ocr_markdown)} chars)")

        # Heuristic cepat untuk hemat LLM token jika struk jelas
        heuristic = self._heuristic_classify(ocr_markdown)

        # LLM untuk yang kompleks
        user_prompt = f"""Klasifikasikan semua bukti pengeluaran dari OCR berikut:

            File: {file_name}
            --- OCR ---
            {ocr_markdown[:10000]}
            --- END ---

            Output JSON expenses array sesuai format."""

        try:
            raw = await self.vllm.chat_completion(SYSTEM_PROMPT_CLASSIFY, user_prompt, max_tokens=4096)
            parsed = self.parser.extract(raw)
            expenses = []
            for idx, item in enumerate(parsed.get("expenses", [])):
                try:
                    # Normalisasi amount
                    amount_raw = str(item.get("amount_raw","") or item.get("amount","0"))
                    amount = item.get("amount", 0)
                    if isinstance(amount, str):
                        amount = int(re.sub(r"[^0-9]","", amount) or 0)
                    if amount == 0 and amount_raw:
                        amount = int(re.sub(r"[^0-9]","", amount_raw) or 0)
                    
                    cat_str = str(item.get("category","UNKNOWN")).upper()
                    # mapping
                    if "BOARDING" in cat_str: cat = ExpenseCategory.BOARDING_PASS
                    elif "TOLL" in cat_str: cat = ExpenseCategory.TOLL
                    elif "BBM" in cat_str or "BENSIN" in cat_str or "FUEL" in cat_str: cat = ExpenseCategory.BBM
                    elif "HOTEL" in cat_str: cat = ExpenseCategory.HOTEL
                    elif "MEAL" in cat_str or "MAKAN" in cat_str: cat = ExpenseCategory.MEAL
                    elif "TRANSPORT" in cat_str: cat = ExpenseCategory.TRANSPORT
                    elif "PAYMENT" in cat_str: cat = ExpenseCategory.PAYMENT_RECEIPT
                    else: cat = ExpenseCategory.OTHER

                    expenses.append(ExpenseItem(
                        category=cat,
                        file_name=file_name,
                        page_number=item.get("page", idx+1),
                        merchant_name=item.get("merchant_name","")[:100],
                        transaction_date=item.get("transaction_date",""),
                        amount=amount,
                        amount_raw=amount_raw,
                        location=item.get("location","")[:100],
                        description=item.get("description","")[:200],
                        is_original=item.get("is_original", True),
                        confidence=float(item.get("confidence",0.85))
                    ))
                except Exception as e:
                    logger.warning(f"Skip expense item {item}: {e}")
                    continue
            
            if expenses:
                return expenses
        except Exception as e:
            logger.warning(f"LLM classification failed, fallback heuristic: {e}")

        return heuristic

    def _heuristic_classify(self, text: str) -> List[ExpenseItem]:
        """Fallback heuristic cepat tanpa LLM"""
        t = text.lower()
        expenses = []
        # Simple keyword matching
        if "boarding" in t or "garuda" in t or "lion" in t or "batik" in t:
            expenses.append(ExpenseItem(category=ExpenseCategory.BOARDING_PASS, description="Boarding pass detected via keyword", confidence=0.6, amount_raw=text[:50]))
        if "toll" in t or "jasa marga" in t or "gerbang tol" in t:
            expenses.append(ExpenseItem(category=ExpenseCategory.TOLL, description="Toll receipt", confidence=0.6))
        if "spbu" in t or "pertamina" in t or "bbm" in t or "bensin" in t or "solar" in t:
            expenses.append(ExpenseItem(category=ExpenseCategory.BBM, description="BBM receipt", confidence=0.6))
        if "hotel" in t or "penginapan" in t:
            expenses.append(ExpenseItem(category=ExpenseCategory.HOTEL, description="Hotel", confidence=0.6))
        if not expenses:
            expenses.append(ExpenseItem(category=ExpenseCategory.UNKNOWN, description="Unknown - need LLM", confidence=0.3))
        return expenses
