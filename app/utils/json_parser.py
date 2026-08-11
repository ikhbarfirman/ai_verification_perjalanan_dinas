"""
Robust JSON extractor dari output LLM.
LLM sering ngasih ```json ...``` + teks liar.
"""
import json
import re
from typing import Dict, Any

class LLMJsonParser:
    @staticmethod
    def extract(text: str) -> Dict[str, Any]:
        """
        Coba 4 strategi berurutan:
        1. Langsung json.loads
        2. Extract dari code block ```json
        3. Cari balanced braces { }
        4. Raise error informatif
        """
        text = text.strip()

        # 1. Direct parse
        try:
            return json.loads(text)
        except:
            pass

        # 2. From code block ```json ... ```
        code_block_pattern = r"```(?:json)?\s*([\s\S]*?)\s*```"
        matches = re.findall(code_block_pattern, text, re.IGNORECASE)
        for match in matches:
            try:
                return json.loads(match.strip())
            except:
                continue

        # 3. Balanced braces search (paling robust)
        # Cari { ... } dengan stack
        start = text.find("{")
        if start != -1:
            stack = 0
            for i in range(start, len(text)):
                if text[i] == "{":
                    stack += 1
                elif text[i] == "}":
                    stack -= 1
                    if stack == 0:
                        candidate = text[start:i+1]
                        try:
                            return json.loads(candidate)
                        except:
                            # coba bersihkan trailing comma bug LLM
                            cleaned = re.sub(r",\s*}", "}", candidate)
                            cleaned = re.sub(r",\s*]", "]", cleaned)
                            try:
                                return json.loads(cleaned)
                            except:
                                continue
                        break
        
        # 4. Last resort: cari JSON object terbesar dengan regex non-greedy + DOTALL
        try:
            json_match = re.search(r"\{.*\}", text, re.DOTALL)
            if json_match:
                return json.loads(json_match.group(0))
        except:
            pass

        raise ValueError(f"Gagal extract JSON dari LLM response. Preview: {text[:500]}...")
