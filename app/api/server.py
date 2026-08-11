from __future__ import annotations
import os, shutil, uuid, json
from datetime import datetime
from pathlib import Path
from fastapi import FastAPI, UploadFile, File, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware
import sys
sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from app.services.verification_engine import VerificationEngine
from app.services.report_service import ReportGenerator
from app.models.schemas import VerificationResult
from app.config import settings

app = FastAPI(title="Waruna LPPD AI Verifikasi", description="On-Premise 48GB RAM, No Cloud - HRIS Embed", version="2.0.0")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_credentials=True, allow_methods=["*"], allow_headers=["*"])

BASE_DIR = Path(__file__).parent.parent.parent
UPLOAD_DIR = BASE_DIR / "uploads"
REPORTS_DIR = BASE_DIR / "reports"
UPLOAD_DIR.mkdir(exist_ok=True)
REPORTS_DIR.mkdir(exist_ok=True)

engine = VerificationEngine()

@app.get("/api/health")
async def health():
    return {"status":"ok","on_premise":True,"ram":"48GB","volume_avg_per_day":settings.volume_per_day_avg,"volume_peak":settings.volume_per_day_peak,"volume_per_month":settings.volume_per_month,"docling":settings.docling_url,"vllm":settings.vllm_url}

@app.post("/api/v1/verify")
async def verify(
    employee_id: str = Form(...),
    employee_name: str = Form(...),
    submission_id: str = Form(default=""),
    lppd_type: str = Form(default="REGULAR"),
    dp_amount: int = Form(default=0),
    evidence: UploadFile = File(...),
    sppd: UploadFile = File(...),
    laporan: UploadFile = File(...)
):
    if not submission_id:
        submission_id = f"LPPD-{datetime.now().strftime('%Y%m%d')}-{uuid.uuid4().hex[:6].upper()}"
    sub_dir = UPLOAD_DIR / submission_id
    sub_dir.mkdir(parents=True, exist_ok=True)
    ev_path = sub_dir / f"evidence_{evidence.filename}"
    sppd_path = sub_dir / f"sppd_{sppd.filename}"
    lap_path = sub_dir / f"laporan_{laporan.filename}"
    for up, p in [(evidence,ev_path),(sppd,sppd_path),(laporan,lap_path)]:
        with open(p,"wb") as f: shutil.copyfileobj(up.file,f)

    try:
        result = await engine.verify_submission(submission_id, employee_id, employee_name, str(ev_path), str(sppd_path), str(lap_path), lppd_type, dp_amount)
        md_path, json_path = ReportGenerator.save(result, str(REPORTS_DIR))
        return {
            "submission_id": result.submission_id,
            "lppd_type": result.lppd_type.value,
            "ai_recommendation": result.ai_recommendation.value,
            "flag_color": result.flag_color.value,
            "confidence": result.overall_confidence,
            "reasoning": result.ai_recommendation_reason,
            "total_expenses": len(result.evidence_analysis.expenses) if result.evidence_analysis else 0,
            "categories": list(set([e.category.value for e in result.evidence_analysis.expenses])) if result.evidence_analysis and result.evidence_analysis.expenses else [],
            "total_realization": result.total_realization,
            "selisih_dp": result.selisih_dp,
            "cross_flags": [{"id":c.check_id,"status":c.status.value,"flag":c.flag_color.value,"desc":c.description} for c in result.cross_validations],
            "full_result": result.model_dump(mode="json")
        }
    except Exception as e:
        import traceback; traceback.print_exc()
        raise HTTPException(500, f"Verification failed: {e}")

# Webhook untuk HRIS - sesuai checklist: REST API + Webhook
@app.post("/api/v1/webhook/hris/lppd-settlement")
async def webhook_hris(request: Request):
    """
    Dipanggil HRIS saat status berubah jadi settlement
    Payload contoh:
    {
      "submission_id": "LPPD-2025-001",
      "employee_id": "EMP001",
      "employee_name": "Budi",
      "lppd_type": "REGULAR|DOCKING",
      "dp_amount": 5000000,
      "documents": {"evidence_url": "...", "sppd_url": "...", "laporan_url": "..."}
    }
    """
    data = await request.json()
    # Untuk demo, return accepted - nanti HRIS bisa download file dari URL dan forward ke /verify
    return {"received": True, "submission_id": data.get("submission_id"), "message": "Webhook received, trigger verification via /api/v1/verify", "on_premise": True}

@app.get("/api/v1/submissions")
async def list_sub():
    reports=[]
    for jf in REPORTS_DIR.glob("*.json"):
        try:
            d=json.loads(jf.read_text())
            reports.append({"submission_id":d.get("submission_id"),"employee_name":d.get("employee_name"),"lppd_type":d.get("lppd_type"),"ai_recommendation":d.get("ai_recommendation"),"flag_color":d.get("flag_color"),"total_realization":d.get("total_realization"),"submission_date":d.get("submission_date"),"human_decision":d.get("human_decision","PENDING")})
        except: continue
    reports.sort(key=lambda x: x.get("submission_date",""), reverse=True)
    return {"total":len(reports),"volume_info":{"avg_per_day":13,"peak_per_day":40,"per_month":282},"data":reports}

@app.get("/api/v1/reports/{submission_id}")
async def get_report(submission_id: str):
    jp = REPORTS_DIR / f"report_{submission_id}.json"
    mp = REPORTS_DIR / f"report_{submission_id}.md"
    if not jp.exists(): raise HTTPException(404,"Not found")
    return {"json": json.loads(jp.read_text()), "markdown": mp.read_text() if mp.exists() else ""}

@app.post("/api/v1/human-decision")
async def human_dec(submission_id: str = Form(...), decision: str = Form(...), remarks: str = Form(default=""), verifier_id: str = Form(...)):
    jp = REPORTS_DIR / f"report_{submission_id}.json"
    if not jp.exists(): raise HTTPException(404,"Not found")
    data = json.loads(jp.read_text())
    data["human_decision"]=decision.upper()
    data["human_remarks"]=remarks
    data["verifier_id"]=verifier_id
    data["verification_timestamp"]=datetime.now().isoformat()
    jp.write_text(json.dumps(data,indent=2,ensure_ascii=False), encoding="utf-8")
    try:
        from app.models.schemas import VerificationResult
        result = VerificationResult.model_validate(data)
        ReportGenerator.save(result, str(REPORTS_DIR))
    except: pass
    return {"message":f"Decision {decision} saved","data":data}

# Embed endpoint untuk HRIS internal - sesuai checklist: dashboard disematkan
@app.get("/api/v1/embed/{submission_id}", response_class=HTMLResponse)
async def embed_view(submission_id: str):
    """Endpoint yang di-embed via iframe di HRIS internal"""
    jp = REPORTS_DIR / f"report_{submission_id}.json"
    if not jp.exists():
        return HTMLResponse(f"<h3>LPPD {submission_id} tidak ditemukan</h3>", status_code=404)
    data = json.loads(jp.read_text())
    # Simplified embed HTML
    flag = data.get("flag_color","GREEN")
    color = "green" if flag=="GREEN" else "orange" if flag=="YELLOW" else "red"
    html = f"""
    <html><head><style>body{{font-family:sans-serif;padding:16px}} .flag{{background:{color};color:white;padding:4px 8px;border-radius:4px}}</style></head>
    <body>
    <h3>Verifikasi LPPD {submission_id} <span class="flag">{flag} {data.get('ai_recommendation')}</span></h3>
    <p><b>{data.get('employee_name')}</b> - Total Realisasi: Rp {data.get('total_realization',0):,}</p>
    <p>Confidence: {data.get('overall_confidence',0)*100:.0f}%</p>
    <p>Reason: {data.get('ai_recommendation_reason','')}</p>
    <h4>Expenses: {len(data.get('evidence_analysis',{}).get('expenses',[]))} item</h4>
    <ul>{''.join([f"<li>{e.get('category')} - Rp {e.get('amount',0):,} - {e.get('merchant_name','')}</li>" for e in data.get('evidence_analysis',{}).get('expenses',[])])}</ul>
    <h4>Cross Checks</h4>
    <ul>{''.join([f"<li>{c.get('check_id')} {c.get('status')} {c.get('flag_color')} - {c.get('description')}</li>" for c in data.get('cross_validations',[])])}</ul>
    <p><small>On-Premise 48GB - No Cloud - Sesuai pakta integritas</small></p>
    </body></html>
    """
    return HTMLResponse(html)

app.mount("/reports", StaticFiles(directory=str(REPORTS_DIR)), name="reports")
app.mount("/static", StaticFiles(directory=str(BASE_DIR / "static"), html=True), name="static")

@app.get("/", response_class=HTMLResponse)
async def dash():
    p = BASE_DIR / "static" / "index.html"
    if p.exists(): return HTMLResponse(p.read_text(encoding="utf-8"))
    return HTMLResponse("<h1>Dashboard - /static/index.html not found</h1>")

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("app.api.server:app", host="0.0.0.0", port=8001, reload=True)
