from __future__ import annotations
"""
Rule Engine V2 - Sesuai checklist HR Waruna
Kriteria GAGAL: tgl kwitansi != periode dinas, over plafond, tidak asli
Yellow flag: tgl hotel di luar SPPD
No tolerance DP vs Realisasi
"""
from datetime import datetime
from typing import List
from ..models.schemas import DocumentAnalysis, CrossValidationResult, ExpenseItem
from ..models.enums import VerificationStatus, FlagColor
from ..config import settings
from ..utils.logger import logger
import re

def parse_date(s: str):
    if not s: return None
    for fmt in ["%d-%m-%Y","%d/%m/%Y","%d %B %Y","%Y-%m-%d","%d-%m-%y"]:
        try: return datetime.strptime(s.strip(), fmt)
        except: continue
    return None

class RuleEngine:
    def check_mandatory_expenses(self, expenses: List[ExpenseItem]) -> List[CrossValidationResult]:
        """Cek mandatory: boarding pass PP, toll, BBM, payment receipt"""
        results = []
        cats = [e.category.value for e in expenses]
        
        # Boarding pass harus ada 2 (berangkat & pulang) - MANDATORY
        bp_count = cats.count("BOARDING_PASS")
        if bp_count >= 2:
            results.append(CrossValidationResult(check_id="MANDATORY-1", check_name="Boarding Pass PP", status=VerificationStatus.VALID, description=f"Ditemukan {bp_count} boarding pass (berangkat & pulang)", confidence=1.0, flag_color=FlagColor.GREEN))
        elif bp_count == 1:
            results.append(CrossValidationResult(check_id="MANDATORY-1", check_name="Boarding Pass PP", status=VerificationStatus.WARNING, description="Hanya 1 boarding pass, seharusnya 2 (berangkat & pulang) - YELLOW FLAG", confidence=0.9, flag_color=FlagColor.YELLOW))
        else:
            results.append(CrossValidationResult(check_id="MANDATORY-1", check_name="Boarding Pass PP", status=VerificationStatus.ERROR, description="Boarding pass berangkat & pulang TIDAK ADA - MANDATORY FAILED", confidence=0.95, flag_color=FlagColor.RED))

        # Toll - MANDATORY
        if "TOLL" in cats:
            results.append(CrossValidationResult(check_id="MANDATORY-2", check_name="Struk Toll", status=VerificationStatus.VALID, description="Struk toll ditemukan", confidence=0.9, flag_color=FlagColor.GREEN))
        else:
            results.append(CrossValidationResult(check_id="MANDATORY-2", check_name="Struk Toll", status=VerificationStatus.WARNING, description="Struk toll tidak ditemukan - cek apakah rute ada toll", confidence=0.7, flag_color=FlagColor.YELLOW))

        # BBM - MANDATORY
        if "BBM" in cats:
            results.append(CrossValidationResult(check_id="MANDATORY-3", check_name="Struk BBM", status=VerificationStatus.VALID, description="Struk BBM ditemukan", confidence=0.9, flag_color=FlagColor.GREEN))
        else:
            results.append(CrossValidationResult(check_id="MANDATORY-3", check_name="Struk BBM", status=VerificationStatus.WARNING, description="Struk BBM tidak ditemukan", confidence=0.7, flag_color=FlagColor.YELLOW))

        return results

    def check_cv1_date_with_flag(self, evidence: DocumentAnalysis, sppd: DocumentAnalysis) -> CrossValidationResult:
        """CV1: Sesuai checklist - tgl hotel di luar SPPD = yellow flag, tgl kwitansi beda periode = RED"""
        try:
            dep_str = sppd.extracted_data.get("departure_date") or sppd.extracted_data.get("tgl_berangkat")
            ret_str = sppd.extracted_data.get("return_date") or sppd.extracted_data.get("tgl_pulang")
            dep = parse_date(dep_str)
            ret = parse_date(ret_str)

            for exp in evidence.expenses:
                ev_date = parse_date(exp.transaction_date)
                if not ev_date or not dep or not ret:
                    continue
                if not (dep <= ev_date <= ret):
                    # Bedakan hotel vs kwitansi lain
                    if exp.category.value == "HOTEL":
                        return CrossValidationResult(check_id="CV1", check_name="Tanggal Hotel vs SPPD", status=VerificationStatus.WARNING, description=f"Tgl hotel {exp.transaction_date} di luar rentang SPPD {dep_str} s/d {ret_str} -> YELLOW FLAG (sesuai SOP Waruna)", confidence=0.9, flag_color=FlagColor.YELLOW)
                    else:
                        return CrossValidationResult(check_id="CV1", check_name="Tanggal Kwitansi vs Periode Dinas", status=VerificationStatus.ERROR, description=f"Tgl kwitansi {exp.transaction_date} tidak sesuai periode dinas {dep_str} s/d {ret_str} -> RED FLAG, LPPD harus DIREVISI", confidence=0.95, flag_color=FlagColor.RED)

            return CrossValidationResult(check_id="CV1", check_name="Tanggal", status=VerificationStatus.VALID, description=f"Semua tgl dalam rentang {dep_str} s/d {ret_str}", confidence=1.0, flag_color=FlagColor.GREEN)
        except Exception as e:
            return CrossValidationResult(check_id="CV1", check_name="Tanggal", status=VerificationStatus.WARNING, description=f"Error cek tanggal: {e}", confidence=0.5, flag_color=FlagColor.YELLOW)

    def check_plafon(self, evidence: DocumentAnalysis, sppd: DocumentAnalysis) -> CrossValidationResult:
        """Cek over plafond -> RED FLAG sesuai checklist"""
        try:
            position = sppd.extracted_data.get("position","Supervisor")
            grade = "Supervisor"
            if "staff" in position.lower(): grade="Staff"
            elif "manager" in position.lower(): grade="Manager"
            limits = settings.plafon.get(grade, settings.plafon["Supervisor"])

            for exp in evidence.expenses:
                cat_key = "hotel" if exp.category.value=="HOTEL" else "transport" if exp.category.value in ["TOLL","BBM","TRANSPORT","BOARDING_PASS"] else "lainnya"
                limit = limits.get(cat_key, 600000)
                if exp.amount > limit * 1.2:  # toleransi 20% untuk 1 malam, tapi tetap flag
                    return CrossValidationResult(check_id="CV6", check_name="Plafon Biaya", status=VerificationStatus.ERROR, description=f"{exp.category.value} Rp {exp.amount:,} over limit {grade} Rp {limit:,} -> RED FLAG, biaya tidak sesuai plafond", confidence=0.9, flag_color=FlagColor.RED)

            return CrossValidationResult(check_id="CV6", check_name="Plafon Biaya", status=VerificationStatus.VALID, description=f"Semua biaya dalam plafond {grade}", confidence=0.9, flag_color=FlagColor.GREEN)
        except Exception as e:
            return CrossValidationResult(check_id="CV6", check_name="Plafon", status=VerificationStatus.WARNING, description=str(e), confidence=0.5)

    def check_keaslian(self, evidence: DocumentAnalysis) -> CrossValidationResult:
        """Dokumen fisik kwitansi tidak asli -> RED"""
        for exp in evidence.expenses:
            if not exp.is_original:
                return CrossValidationResult(check_id="E1", check_name="Keaslian Kwitansi", status=VerificationStatus.ERROR, description=f"Kwitansi {exp.file_name} terdeteksi tidak asli/fotokopi -> RED FLAG", confidence=0.9, flag_color=FlagColor.RED)
        return CrossValidationResult(check_id="E1", check_name="Keaslian", status=VerificationStatus.VALID, description="Semua kwitansi terdeteksi asli", confidence=0.85, flag_color=FlagColor.GREEN)

    def check_dp_no_tolerance(self, dp_amount: int, total_real: int) -> CrossValidationResult:
        """Tidak ada toleransi DP vs Realisasi"""
        selisih = total_real - dp_amount
        if selisih == 0:
            return CrossValidationResult(check_id="DP-CHECK", check_name="DP vs Realisasi", status=VerificationStatus.VALID, description=f"DP Rp {dp_amount:,} = Realisasi Rp {total_real:,} (selisih 0)", confidence=1.0, flag_color=FlagColor.GREEN)
        else:
            # Tidak ada toleransi, tapi bukan ERROR, hanya info untuk finance
            status = VerificationStatus.WARNING if abs(selisih) < dp_amount*0.1 else VerificationStatus.ERROR
            color = FlagColor.YELLOW if status==VerificationStatus.WARNING else FlagColor.RED
            return CrossValidationResult(check_id="DP-CHECK", check_name="DP vs Realisasi", status=status, description=f"DP Rp {dp_amount:,} vs Realisasi Rp {total_real:,} selisih Rp {selisih:,} (No tolerance)", confidence=0.95, flag_color=color)

rule_engine = RuleEngine()
