"""
Model Interface for Noise-Aware Text-to-SQL.

Uses local Ollama inference with the exact baseline model:
  - qwen2.5-coder:1.5b (Qwen2.5-Coder-1.5B-Instruct, 4-bit quantized GGUF)
"""
from __future__ import annotations

import json
import time
import urllib.request
from abc import ABC, abstractmethod

from src.prompt_builder import PromptBuilder


class SQLGenerator(ABC):
    """Base class for SQL generation."""
    backend_name: str = "ollama"
    model_display_name: str = "qwen2.5-coder:1.5b"

    @abstractmethod
    def generate(self, question: str, schema_context: str, dialect: str = "sqlite") -> dict:
        ...

    def get_info(self) -> dict:
        return {"backend": self.backend_name, "model": self.model_display_name}


class OllamaGenerator(SQLGenerator):
    """Fast local SLM inference via Ollama (qwen2.5-coder:1.5b).

    Runs 4-bit quantized GGUF on CPU in ~3-10s per query (~1.1 GB RAM).
    """
    backend_name = "ollama"

    def __init__(
        self,
        model_name: str = "qwen2.5-coder:1.5b",
        base_url: str = "http://127.0.0.1:11434",
        max_new_tokens: int = 256,
    ):
        self.pb = PromptBuilder()
        self.model_name = model_name
        self.model_display_name = f"{model_name} (Ollama)"
        self.base_url = base_url.rstrip("/")
        self.max_new_tokens = max_new_tokens

    def generate(self, question: str, schema_context: str, dialect: str = "sqlite") -> dict:
        payload = {
            "model": self.model_name,
            "stream": False,
            "format": "json",
            "options": {
                "temperature": 0.0,
                "num_ctx": 4096,
                "num_predict": self.max_new_tokens,
            },
            "messages": [
                {"role": "system", "content": self.pb.build_system_prompt()},
                {
                    "role": "user",
                    "content": (
                        f"### SQL Dialect\n{dialect.upper()}\n\n"
                        f"### Retrieved Database Schema\n```sql\n{schema_context}\n```\n\n"
                        f"### Natural Language Question\n{question}\n\n"
                        f"### Response (JSON)\n"
                    ),
                },
            ],
        }
        req = urllib.request.Request(
            f"{self.base_url}/api/chat",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        t0 = time.perf_counter()
        try:
            with urllib.request.urlopen(req, timeout=180) as resp:
                data = json.loads(resp.read().decode("utf-8"))
        except Exception as exc:
            raise RuntimeError(
                f"Ollama inference failed at {self.base_url} for model '{self.model_name}'. "
                f"Ensure Ollama is running and you ran `ollama pull {self.model_name}`. Error: {exc}"
            ) from exc

        latency = time.perf_counter() - t0
        raw = data.get("message", {}).get("content", "")
        parsed = self.pb.parse_model_output(raw)
        return {
            **parsed,
            "confidence": 0.80 if not parsed["abstained"] else 0.70,
            "raw_output": raw,
            "latency_seconds": round(latency, 3),
            "model": self.model_display_name,
            "backend": "ollama",
        }


def get_generator(backend: str = "ollama", **kw) -> SQLGenerator:
    """Create the local Ollama SLM generator."""
    return OllamaGenerator(**kw)
