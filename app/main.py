"""
Main entry - async
"""
import os
import sys
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

def run_mock():
    from app.services.report_service import ReportGenerator
    from tests.mocks import create_mock_result
    result = create_mock_result()
    md, js = ReportGenerator.save(result, output_dir="./reports")
    print(f"✅ Mock report saved:\n - {md}\n - {js}")
    print("\n" + ReportGenerator.generate_markdown(result)[:3000])

async def run_real():
    from app.services.verification_engine import VerificationEngine
    from app.services.report_service import ReportGenerator
    engine = VerificationEngine()
    result = await engine.verify_submission(
        submission_id="PD-2026-001234",
        employee_id="EMP-88021",
        employee_name="Budi Santoso",
        evidence_path="input_doc/Kwitansi_Grand_Mercure_Bandung.pdf",
        sppd_path="input_doc/Surat_Perintah_Perjalanan_Dinas_SPPD.pdf",
        laporan_path="input_doc/Laporan_Hasil_Perjalanan_Dinas.pdf",
    )
    md, js = ReportGenerator.save(result)
    print(f"Saved: {md}, {js}")

if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--mock", action="store_true")
    parser.add_argument("--real", action="store_true")
    args = parser.parse_args()

    if args.real:
        import asyncio
        asyncio.run(run_real())
    else:
        run_mock()
