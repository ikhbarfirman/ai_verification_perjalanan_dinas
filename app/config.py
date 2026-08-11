from __future__ import annotations
import os
try:
    from dotenv import load_dotenv
    env_path = os.path.join(os.path.dirname(os.path.dirname(__file__)), ".env")
    load_dotenv(dotenv_path=env_path, override=False)
except:
    pass

class Settings:
    def __init__(self):
        self.docling_url = os.getenv("DOCLING_URL","http://localhost:5001/v1")
        raw = os.getenv("DOCLING_API_KEY","").strip().strip('"').strip("'")
        self.docling_api_key = raw if raw else None
        self.vllm_url = os.getenv("VLLM_URL","http://localhost:8000/v1")
        self.vllm_api_key = os.getenv("VLLM_API_KEY","EMPTY")
        self.vllm_model = os.getenv("VLLM_MODEL","google/gemma-4-12B-it")
        self.max_tokens = int(os.getenv("MAX_TOKENS","4096"))
        self.temperature = float(os.getenv("TEMPERATURE","0.2"))
        self.log_level = os.getenv("LOG_LEVEL","INFO")
        # Business rules dari checklist HR
        self.volume_per_day_avg = 13
        self.volume_per_day_peak = 40
        self.volume_per_month = 282
        # Plafon sesuai SOP
        self.plafon = {
            "Staff": {"transport":500000,"hotel":400000,"makan":150000,"lainnya":100000,"toll":300000,"bbm":500000},
            "Supervisor": {"transport":750000,"hotel":600000,"makan":200000,"lainnya":150000,"toll":500000,"bbm":750000},
            "Manager": {"transport":1000000,"hotel":800000,"makan":250000,"lainnya":200000,"toll":750000,"bbm":1000000},
        }
        self.ocr_timeout = 180
        self.llm_timeout = 300

settings = Settings()
