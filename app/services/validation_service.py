from __future__ import annotations
"""
Validation Service - Implementasi kriteria GAGAL/ANOMALI dari HR

Dari dokumen requirement:
- LPPD direvisi jika tgl kwitansi tidak sesuai tgl periode dinas
- Biaya tidak sesuai plafond
- Kwitansi tidak asli (fisik)
- Tgl hotel di luar SPPD -> YELLOW FLAG (bukan RED)
- Tidak ada toleransi DP vs realisasi
"""
from datetime import datetime
from typing import List
from ..models.schemas import ExpenseItem, VerificationResult, CrossValidationResult, RemarkItem
from ..models.enums import VerificationStatus, FlagColor, Decision, ExpenseCategory
from ..utils.logger import logger
import re

class ValidationService:
    
    def validate_date_compliance(self, expenses: List[ExpenseItem], sppd_start: str, sppd_end: str) -> List[CrossValidationResult]:
        """Kriteria: tgl kwitansi tidak sesuai tgl periode dinas -> REVISI"""
        results = []
        
        def parse_date(s):
            if not s: return None
            for fmt in ["%d-%m-%Y", "%d/%m/%Y", "%d %B %Y", "%Y-%m-%d", "%d-%m-%y"]:
                try:
                    # handle "15 Juli 2026"
                    if any(bulan in s.lower() for bulan in ["januari","februari","maret","april","mei","juni","juli","agustus","september","oktober","november","desember"]):
                        # simple mapping
                        months = {"januari":1,"februari":2,"maret":3,"april":4,"mei":5,"juni":6,"juli":7,"agustus":8,"september":9,"oktober":10,"november":11,"desember":12}
                        parts = s.lower().split()
                        if len(parts) >=3:
                            day = int(re.search(r'\d+', parts[0]).group())
                            month = months.get(parts[1], 7)
                            year = int(parts[2])
                            return datetime(year, month, day)
                    return datetime.strptime(s.strip(), fmt)
                except:
                    continue
            return None
        
        start = parse_date(sppd_start)
        end = parse_date(sppd_end)
        
        if not start or not end:
            return [CrossValidationResult(
                check_id="CV1", check_name="Tanggal vs Periode Dinas",
                status=VerificationStatus.WARNING,
                flag_color=FlagColor.YELLOW,
                description=f"Tidak bisa parse periode SPPD ({sppd_start} s/d {sppd_end}), cek manual",
                confidence=0.6,
                sop_ref="CV1"
            )]
        
        for exp in expenses:
            exp_date = parse_date(exp.transaction_date)
            if not exp_date:
                continue
                
            if exp_date < start or exp_date > end:
                # Requirement HR: tgl hotel di luar SPPD -> YELLOW FLAG
                # Tapi jika kwitansi lain di luar periode -> REVISI (RED)
                is_hotel = exp.category == ExpenseCategory.HOTEL
                flag = FlagColor.YELLOW if is_hotel else FlagColor.RED
                status = VerificationStatus.WARNING if is_hotel else VerificationStatus.ERROR
                
                results.append(CrossValidationResult(
                    check_id="CV1-DATE",
                    check_name=f"Tanggal {exp.category.value} vs Periode",
                    status=status,
                    flag_color=flag,
                    description=f"{exp.file_name} tgl {exp.transaction_date} di luar periode dinas {sppd_start} s/d {sppd_end} - {'YELLOW FLAG (hotel)' if is_hotel else 'REVISI - tgl tidak sesuai'}",
                    confidence=0.95,
                    sop_ref="C.2 - Kriteria Gagal"
                ))
        
        if not results:
            results.append(CrossValidationResult(
                check_id="CV1", check_name="Tanggal vs Periode Dinas",
                status=VerificationStatus.VALID,
                flag_color=FlagColor.GREEN,
                description=f"Semua {len(expenses)} bukti dalam rentang periode {sppd_start} s/d {sppd_end}",
                confidence=1.0,
                sop_ref="CV1"
            ))
        return results

    def validate_plafond(self, expenses: List[ExpenseItem], grade: str = "Supervisor", plafond_config: dict = None) -> List[CrossValidationResult]:
        """Biaya tidak sesuai plafond -> REVISI (RED)"""
        if plafond_config is None:
            # Default dari SOP
            plafond_config = {
                "Staff": {"hotel_per_day": 400000, "transport": 500000, "meal_per_day": 150000},
                "Supervisor": {"hotel_per_day": 600000, "transport": 750000, "meal_per_day": 200000},
                "Manager": {"hotel_per_day": 800000, "transport": 1000000, "meal_per_day": 250000}
            }
        
        limits = plafond_config.get(grade, plafond_config["Supervisor"])
        results = []
        
        for exp in expenses:
            limit = None
            if exp.category == ExpenseCategory.HOTEL:
                limit = limits.get("hotel_per_day")
            elif exp.category in [ExpenseCategory.TOLL, ExpenseCategory.BBM, ExpenseCategory.TRANSPORT, ExpenseCategory.BOARDING_PASS]:
                limit = limits.get("transport")
            elif exp.category == ExpenseCategory.MEAL:
                limit = limits.get("meal_per_day")
            
            if limit and exp.amount > 0 and exp.amount > limit:
                results.append(CrossValidationResult(
                    check_id=f"CV6-{exp.expense_id}",
                    check_name=f"Plafond {exp.category.value}",
                    status=VerificationStatus.ERROR,
                    flag_color=FlagColor.RED,
                    description=f"{exp.category.value} Rp {exp.amount:,} melebihi plafond {grade} Rp {limit:,}/hari - REVISI",
                    confidence=0.9,
                    sop_ref="C.2 & 6.1"
                ))
        
        if not results:
            total = sum(e.amount for e in expenses)
            results.append(CrossValidationResult(
                check_id="CV6", check_name="Plafond",
                status=VerificationStatus.VALID,
                flag_color=FlagColor.GREEN,
                description=f"Total Rp {total:,} sesuai plafond {grade}",
                confidence=0.9,
                sop_ref="CV6"
            ))
        return results

    def validate_dp_tolerance(self, dp_amount: int, total_realization: int) -> CrossValidationResult:
        """Tidak ada toleransi DP vs realisasi - harus sama atau selisih dijelaskan"""
        selisih = total_realization - dp_amount
        
        if selisih == 0:
            return CrossValidationResult(
                check_id="DP-01", check_name="DP vs Realisasi",
                status=VerificationStatus.VALID,
                flag_color=FlagColor.GREEN,
                description=f"DP Rp {dp_amount:,} = Realisasi Rp {total_realization:,} (sesuai, no tolerance)",
                confidence=1.0,
                sop_ref="C.2 - Tidak ada toleransi"
            )
        else:
            # Selisih harus di-refund atau tambah bayar, tapi tetap VALID dengan catatan
            return CrossValidationResult(
                check_id="DP-01", check_name="DP vs Realisasi",
                status=VerificationStatus.WARNING,
                flag_color=FlagColor.YELLOW,
                description=f"DP Rp {dp_amount:,} vs Realisasi Rp {total_realization:,} selisih Rp {selisih:,} - perlu proses refund/tambahan",
                confidence=0.9,
                sop_ref="C.2"
            )

    def validate_originality(self, expenses: List[ExpenseItem]) -> List[RemarkItem]:
        """Dokumen fisik kwitansi tidak asli -> REVISI"""
        remarks = []
        for exp in expenses:
            if not exp.is_original:
                remarks.append(RemarkItem(
                    indicator=f"{exp.expense_id}-ORIG",
                    status=VerificationStatus.ERROR,
                    flag_color=FlagColor.RED,
                    description=f"{exp.file_name} terdeteksi bukan asli (fotokopi) - REVISI",
                    confidence=0.8,
                    suggestion="Upload bukti asli / legalisir",
                    sop_ref="C.2 - Kwitansi tidak asli"
                ))
        return remarks

validation_service = ValidationService()
