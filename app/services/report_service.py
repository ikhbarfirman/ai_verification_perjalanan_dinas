from __future__ import annotations
import os
import json
from ..models.schemas import VerificationResult
from ..models.enums import VerificationStatus, FlagColor

class ReportGenerator:
    @staticmethod
    def _icon(status):
        if status == VerificationStatus.VALID:
            return "✅"
        elif status == VerificationStatus.WARNING:
            return "⚠️"
        elif status == VerificationStatus.ERROR:
            return "❌"
        return "⏳"

    @staticmethod
    def _flag_icon(flag):
        if not flag:
            return ""
        fv = flag.value if hasattr(flag, "value") else str(flag)
        if fv == "GREEN":
            return "🟢"
        if fv == "YELLOW":
            return "🟡"
        if fv == "RED":
            return "🔴"
        return fv

    @staticmethod
    def _safe_amount(val):
        try:
            return f"Rp {int(val):,}".replace(",", ".")
        except:
            return str(val) if val is not None else "Rp 0"

    @staticmethod
    def generate_markdown(result: VerificationResult) -> str:
        lppd_type_str = result.lppd_type.value if hasattr(result.lppd_type, "value") else str(result.lppd_type)
        flag_icon = ReportGenerator._flag_icon(result.flag_color)
        ai_rec = result.ai_recommendation.value if hasattr(result.ai_recommendation, "value") else str(result.ai_recommendation)
        date_str = result.submission_date.strftime("%d-%m-%Y %H:%M") if result.submission_date else "-"

        report = f"""# 📋 LAPORAN VERIFIKASI LPPD - Waruna

| Field | Value |
|-------|-------|
| Submission ID | `{result.submission_id}` |
| LPPD Type | {lppd_type_str} (Regular 1-10, Docking 1-20) |
| Nama | {result.employee_name} |
| NIK | {result.employee_id} |
| DP Awal | {ReportGenerator._safe_amount(result.dp_amount)} |
| Total Realisasi | {ReportGenerator._safe_amount(result.total_realization)} |
| Selisih DP | {ReportGenerator._safe_amount(result.selisih_dp)} (No tolerance) |
| Flag Overall | {flag_icon} {result.flag_color.value if hasattr(result.flag_color, "value") else result.flag_color} |
| Tanggal | {date_str} |

## 🤖 AI Recommendation: **{ai_rec}** ({result.overall_confidence:.0%}) {flag_icon}
> {result.ai_recommendation_reason}

---
"""

        # Evidence with classification table
        if result.evidence_analysis:
            ev = result.evidence_analysis
            report += f"\n## 📄 1. EVIDENCE EXPENSES - {ev.status.value} (Total {len(ev.expenses)} item)\n"
            if ev.expenses:
                report += "\n### 🏷️ Klasifikasi (Wajib HR: Boarding PP, Toll, BBM)\n"
                report += "| # | Kategori | Merchant | Tanggal | Nominal | Conf |\n|---|---|---|---|---|---|\n"
                for idx, exp in enumerate(ev.expenses, 1):
                    cat = exp.category.value if hasattr(exp.category, "value") else str(exp.category)
                    report += f"| {idx} | {cat} | {exp.merchant_name[:20]} | {exp.transaction_date} | {ReportGenerator._safe_amount(exp.amount)} | {exp.confidence:.0%} |\n"
                cats = [e.category.value if hasattr(e.category, "value") else str(e.category) for e in ev.expenses]
                bp = cats.count("BOARDING_PASS")
                toll = cats.count("TOLL")
                bbm = cats.count("BBM")
                ok = "✅ Lengkap" if bp >= 2 and (toll + bbm) >= 1 else "⚠️ Belum lengkap"
                report += f"\n**Mandatory:** Boarding {bp}/2 PP, Toll {toll}, BBM {bbm} - {ok}\n"

            report += "\n| Indikator | Status | Deskripsi | Saran | Flag |\n|---|---|---|---|---|\n"
            for r in ev.remarks:
                report += f"| {r.indicator} | {ReportGenerator._icon(r.status)} {r.status.value} | {r.description} | {r.suggestion} | {ReportGenerator._flag_icon(r.flag_color)} |\n"
            report += f"\n```json\n{json.dumps(ev.extracted_data, indent=2, ensure_ascii=False)}\n```\n"

        for attr, title in [("sppd_analysis", "2. SPPD (Stempel Kapal Wajib)"), ("laporan_analysis", "3. LAPORAN")]:
            doc = getattr(result, attr)
            if not doc:
                continue
            report += f"\n## 📄 {title} - {doc.status.value}\n"
            report += "| Indikator | Status | Deskripsi | Saran | Flag |\n|---|---|---|---|---|\n"
            for r in doc.remarks:
                report += f"| {r.indicator} | {ReportGenerator._icon(r.status)} {r.status.value} | {r.description} | {r.suggestion} | {ReportGenerator._flag_icon(r.flag_color)} |\n"
            report += f"\n```json\n{json.dumps(doc.extracted_data, indent=2, ensure_ascii=False)}\n```\n"

        report += "\n## 🔗 CROSS-VALIDATION & MANDATORY\n| Check | Nama | Status | Deskripsi | Flag | Conf |\n|---|---|---|---|---|---|\n"
        for cc in result.cross_validations:
            report += f"| {cc.check_id} | {cc.check_name} | {ReportGenerator._icon(cc.status)} {cc.status.value} | {cc.description} | {ReportGenerator._flag_icon(cc.flag_color)} | {cc.confidence:.0%} |\n"

        human_dec = result.human_decision.value if hasattr(result.human_decision, "value") else str(result.human_decision)
        report += f"""
---
## 👤 HUMAN DECISION (Embed HRIS)
| Keputusan | {human_dec} |
| Verifikator | {result.verifier_id or '-'} |
| Catatan | {result.human_remarks or '-'} |

> On-Premise 48GB, no cloud, pakta integritas. Volume 13/hari peak 40. Kualitas buram/miring auto-detect.
> RED: tgl beda periode, over plafond, tidak asli, boarding PP tidak ada. YELLOW: hotel di luar SPPD.
"""
        return report

    @staticmethod
    def save(result: VerificationResult, output_dir: str = "./reports"):
        os.makedirs(output_dir, exist_ok=True)
        md_path = f"{output_dir}/report_{result.submission_id}.md"
        json_path = f"{output_dir}/report_{result.submission_id}.json"
        with open(md_path, "w", encoding="utf-8") as f:
            f.write(ReportGenerator.generate_markdown(result))
        with open(json_path, "w", encoding="utf-8") as f:
            json.dump(result.model_dump(mode="json"), f, indent=2, ensure_ascii=False)
        return md_path, json_path
