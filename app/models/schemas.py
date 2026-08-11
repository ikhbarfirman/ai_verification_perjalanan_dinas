from __future__ import annotations
from datetime import datetime
from typing import List, Dict, Optional, Any
from pydantic import BaseModel, Field, field_validator
from .enums import VerificationStatus, Decision, ExpenseCategory, LPPDType, FlagColor

class RemarkItem(BaseModel):
    indicator: str
    status: VerificationStatus
    description: str
    confidence: float = Field(ge=0.0, le=1.0)
    suggestion: str = ""
    sop_ref: str = ""
    flag_color: FlagColor = FlagColor.GREEN

    @field_validator("status", mode="before")
    @classmethod
    def norm_status(cls, v):
        if isinstance(v, str):
            vc = v.upper().split()[0].split("(")[0].replace("-", "_")
            m = {"NOT_FOUND": "WARNING", "MISSING": "WARNING", "N_A": "WARNING", "INVALID": "ERROR", "OK": "VALID"}
            return m.get(vc, vc if vc in ["VALID", "WARNING", "ERROR", "PENDING"] else "WARNING")
        return v

    @field_validator("confidence", mode="before")
    @classmethod
    def norm_conf(cls, v):
        if isinstance(v, (int, float)) and v > 1:
            return v / 100.0
        if v == 0:
            return 0.85
        return v

class ExpenseItem(BaseModel):
    expense_id: str = Field(default_factory=lambda: f"EXP-{datetime.now().strftime('%H%M%S%f')[-8:]}")
    category: ExpenseCategory = ExpenseCategory.UNKNOWN
    file_name: str = ""
    page_number: int = 1
    merchant_name: str = ""
    transaction_date: str = ""
    amount: int = 0
    amount_raw: str = ""
    location: str = ""
    description: str = ""
    is_original: bool = True
    confidence: float = 0.0
    remarks: List[RemarkItem] = Field(default_factory=list)

class DocumentAnalysis(BaseModel):
    doc_type: str
    status: VerificationStatus = VerificationStatus.PENDING
    remarks: List[RemarkItem] = Field(default_factory=list)
    extracted_data: Dict[str, Any] = Field(default_factory=dict)
    raw_text: str = ""
    summary: str = ""
    expenses: List[ExpenseItem] = Field(default_factory=list)

class CrossValidationResult(BaseModel):
    check_id: str
    check_name: str
    status: VerificationStatus
    description: str
    confidence: float = Field(ge=0.0, le=1.0)
    flag_color: FlagColor = FlagColor.GREEN
    sop_ref: str = ""

    @field_validator("status", mode="before")
    @classmethod
    def norm_status(cls, v):
        if isinstance(v, str):
            vc = v.upper().split()[0].split("(")[0].replace("-", "_")
            m = {"NOT_FOUND": "WARNING", "MISSING": "WARNING", "NOT_DETECTED": "WARNING", "N_A": "WARNING", "INVALID": "ERROR", "OK": "VALID"}
            if vc in ["VALID", "WARNING", "ERROR", "PENDING"]:
                return vc
            return m.get(vc, "WARNING")
        return v

    @field_validator("confidence", mode="before")
    @classmethod
    def norm_conf(cls, v):
        if isinstance(v, (int, float)) and v > 1:
            return v / 100.0
        if v == 0:
            return 0.85
        return v

class OCRDocument(BaseModel):
    doc_type: str
    markdown: str
    raw_json: Dict[str, Any]
    file_name: str = ""
    file_path: str = ""
    page_count: int = 1
    quality_score: float = 1.0

class VerificationResult(BaseModel):
    submission_id: str
    employee_id: str
    employee_name: str
    submission_date: datetime = Field(default_factory=datetime.now)
    lppd_type: LPPDType = LPPDType.REGULAR
    evidence_analysis: Optional[DocumentAnalysis] = None
    sppd_analysis: Optional[DocumentAnalysis] = None
    laporan_analysis: Optional[DocumentAnalysis] = None
    cross_validations: List[CrossValidationResult] = Field(default_factory=list)
    ai_recommendation: Decision = Decision.PENDING
    ai_recommendation_reason: str = ""
    overall_confidence: float = 0.0
    flag_color: FlagColor = FlagColor.GREEN
    dp_amount: int = 0
    total_realization: int = 0
    selisih_dp: int = 0
    human_decision: Decision = Decision.PENDING
    human_remarks: str = ""
    verifier_id: str = ""
    verification_timestamp: Optional[datetime] = None
