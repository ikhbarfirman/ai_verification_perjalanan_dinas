from __future__ import annotations
"""
Mock data V2 - Sesuai checklist HR Waruna
- 1-20 lembar struk, klasifikasi boarding/toll/BBM, DP no tolerance, flag RED/YELLOW
"""
from datetime import datetime
from app.models.schemas import VerificationResult, DocumentAnalysis, RemarkItem, CrossValidationResult, ExpenseItem
from app.models.enums import VerificationStatus, Decision, FlagColor, ExpenseCategory, LPPDType

def create_mock_result() -> VerificationResult:
    result = VerificationResult(
        submission_id="PD-2026-001234",
        employee_id="EMP-88021",
        employee_name="Budi Santoso",
        submission_date=datetime.now(),
        lppd_type=LPPDType.REGULAR,
        dp_amount=5000000,
        total_realization=5050000,
        selisih_dp=50000,
        flag_color=FlagColor.YELLOW,
        ai_recommendation=Decision.REVIEW,
        ai_recommendation_reason="Mayoritas valid, tapi over limit dan cap belum ada. Mandatory boarding PP, toll, BBM sudah lengkap. Perlu REVIEW karena over plafond (RED) dan tgl hotel di luar -> YELLOW.",
        overall_confidence=0.87
    )

    # Evidence dengan 5 item klasifikasi (sesuai checklist: boarding PP, toll, BBM wajib)
    result.evidence_analysis = DocumentAnalysis(
        doc_type="Evidence Expenses",
        status=VerificationStatus.WARNING,
        remarks=[
            RemarkItem(indicator="E1", status=VerificationStatus.VALID, description="Bukti asli semua", confidence=0.92, sop_ref="E1", flag_color=FlagColor.GREEN),
            RemarkItem(indicator="E3", status=VerificationStatus.WARNING, description="Tgl hotel 19-07 di luar SPPD 14-18 -> YELLOW FLAG", confidence=0.90, suggestion="Cek apakah extend", sop_ref="C.2", flag_color=FlagColor.YELLOW),
            RemarkItem(indicator="E4", status=VerificationStatus.ERROR, description="Hotel Rp 850rb/malam over limit Supervisor Rp 600rb -> RED FLAG", confidence=0.90, suggestion="Ajukan exceptional approval", sop_ref="E4", flag_color=FlagColor.RED),
        ],
        extracted_data={"merchant_name": "Hotel Grand Mercure Bandung", "amount": "Rp 5.050.000", "location": "Bandung"},
        expenses=[
            ExpenseItem(category=ExpenseCategory.BOARDING_PASS, merchant_name="Garuda Indonesia", transaction_date="14-07-2026", amount=1500000, file_name="bp_berangkat.pdf", page_number=1, confidence=0.95, description="CGK-BDO"),
            ExpenseItem(category=ExpenseCategory.BOARDING_PASS, merchant_name="Garuda Indonesia", transaction_date="18-07-2026", amount=1500000, file_name="bp_pulang.pdf", page_number=2, confidence=0.95, description="BDO-CGK"),
            ExpenseItem(category=ExpenseCategory.TOLL, merchant_name="Jasa Marga", transaction_date="14-07-2026", amount=50000, file_name="toll_cikampek.pdf", page_number=3, confidence=0.9),
            ExpenseItem(category=ExpenseCategory.BBM, merchant_name="Pertamina SPBU", transaction_date="15-07-2026", amount=300000, file_name="bbm_pertamina.pdf", page_number=4, confidence=0.9),
            ExpenseItem(category=ExpenseCategory.HOTEL, merchant_name="Grand Mercure Bandung", transaction_date="15-07-2026", amount=1700000, file_name="hotel.pdf", page_number=5, confidence=0.92),
        ]
    )

    result.sppd_analysis = DocumentAnalysis(
        doc_type="SPPD",
        status=VerificationStatus.VALID,
        remarks=[
            RemarkItem(indicator="S1", status=VerificationStatus.VALID, description="Identitas lengkap Budi Santoso NIK 88021", confidence=0.96, sop_ref="S1", flag_color=FlagColor.GREEN),
            RemarkItem(indicator="S6", status=VerificationStatus.VALID, description="Stempel kapal terdeteksi (MANDATORY)", confidence=0.9, sop_ref="S6", flag_color=FlagColor.GREEN),
        ],
        extracted_data={"employee_name": "Budi Santoso", "destination": "Bandung", "sppd_number": "SPPD/IT/2026/0714", "departure_date": "14-07-2026", "return_date": "18-07-2026", "position": "Supervisor IT"}
    )

    result.laporan_analysis = DocumentAnalysis(
        doc_type="Laporan Pekerjaan",
        status=VerificationStatus.VALID,
        remarks=[
            RemarkItem(indicator="L1", status=VerificationStatus.VALID, description="Nama & NIK sesuai SPPD", confidence=0.95, sop_ref="L1", flag_color=FlagColor.GREEN),
            RemarkItem(indicator="L4", status=VerificationStatus.WARNING, description="Cap tujuan tidak terdeteksi (Rekomendasi)", confidence=0.6, suggestion="Minta cap menyusul", sop_ref="L4", flag_color=FlagColor.YELLOW),
        ],
        extracted_data={"period": "14-18 Juli 2026", "duration_days": 5, "has_signature": True}
    )

    result.cross_validations = [
        CrossValidationResult(check_id="MANDATORY-1", check_name="Boarding Pass PP", status=VerificationStatus.VALID, description="Ditemukan 2 boarding pass berangkat & pulang - MANDATORY OK", confidence=1.0, flag_color=FlagColor.GREEN, sop_ref="C.1"),
        CrossValidationResult(check_id="MANDATORY-2", check_name="Struk Toll", status=VerificationStatus.VALID, description="Struk toll ditemukan", confidence=0.9, flag_color=FlagColor.GREEN, sop_ref="C.1"),
        CrossValidationResult(check_id="MANDATORY-3", check_name="Struk BBM", status=VerificationStatus.VALID, description="Struk BBM ditemukan", confidence=0.9, flag_color=FlagColor.GREEN, sop_ref="C.1"),
        CrossValidationResult(check_id="CV1-DATE", check_name="Tanggal Hotel vs SPPD", status=VerificationStatus.WARNING, description="Tgl hotel 19-07 di luar rentang 14-18 -> YELLOW FLAG (sesuai SOP Waruna hotel luar)", confidence=0.9, flag_color=FlagColor.YELLOW, sop_ref="CV1"),
        CrossValidationResult(check_id="CV6", check_name="Plafon Biaya", status=VerificationStatus.ERROR, description="HOTEL Rp 1.700.000 over limit Supervisor Rp 600rb -> RED FLAG, biaya tidak sesuai plafond", confidence=0.92, flag_color=FlagColor.RED, sop_ref="C.2"),
        CrossValidationResult(check_id="DP-CHECK", check_name="DP vs Realisasi", status=VerificationStatus.WARNING, description="DP Rp 5.000.000 vs Realisasi Rp 5.050.000 selisih Rp 50.000 (No tolerance)", confidence=0.9, flag_color=FlagColor.YELLOW, sop_ref="C.2"),
    ]

    return result
