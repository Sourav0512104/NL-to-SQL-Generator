"""
Model Interface for Noise-Aware Text-to-SQL.

Uses local HuggingFace Small Language Model inference:
  - Baseline (Phase 1): Qwen/Qwen2.5-Coder-1.5B-Instruct (~3.1 GB RAM in bfloat16)
  - Fine-Tuned (Phase 2): Same model + PEFT/LoRA adapter
"""
from __future__ import annotations

import time
from abc import ABC, abstractmethod

from src.prompt_builder import PromptBuilder


class SQLGenerator(ABC):
    """Base class for SQL generation."""
    backend_name: str = "huggingface"
    model_display_name: str = "Qwen2.5-Coder-1.5B-Instruct"

    @abstractmethod
    def generate(self, question: str, schema_context: str, dialect: str = "sqlite") -> dict:
        ...

    def get_info(self) -> dict:
        return {"backend": self.backend_name, "model": self.model_display_name}


class HuggingFaceGenerator(SQLGenerator):
    """Local SLM inference using HuggingFace Transformers.

    Default model: Qwen/Qwen2.5-Coder-1.5B-Instruct
      - Fits in ~3.1 GB RAM using torch.bfloat16 on an 8 GB RAM CPU system
      - Supports PEFT/LoRA adapter loading for Phase-2 fine-tuning
    """
    backend_name = "huggingface"

    def __init__(
        self,
        model_name: str = "Qwen/Qwen2.5-Coder-1.5B-Instruct",
        adapter_path: str | None = None,
        quantize: bool = False,
        device: str = "auto",
        max_new_tokens: int = 256,
    ):
        import torch
        from transformers import AutoModelForCausalLM, AutoTokenizer

        self.pb = PromptBuilder()
        self.max_new_tokens = max_new_tokens
        self.model_display_name = model_name.split("/")[-1]

        if device == "auto":
            device = "cuda" if torch.cuda.is_available() else "cpu"
        self._device = device

        kw: dict = {"low_cpu_mem_usage": True}
        if device == "cuda":
            kw["device_map"] = "auto"
            if quantize:
                try:
                    from transformers import BitsAndBytesConfig
                    kw["quantization_config"] = BitsAndBytesConfig(
                        load_in_4bit=True,
                        bnb_4bit_compute_dtype=torch.float16,
                        bnb_4bit_quant_type="nf4",
                    )
                except Exception:
                    pass
        else:
            # bfloat16 halves CPU RAM (~3.1 GB for 1.5B instead of ~6.2 GB in float32)
            kw["torch_dtype"] = torch.bfloat16

        print(f"[SLM] Loading {model_name} on {device}...")
        self.tokenizer = AutoTokenizer.from_pretrained(model_name, trust_remote_code=True)
        base = AutoModelForCausalLM.from_pretrained(model_name, trust_remote_code=True, **kw)

        if adapter_path:
            from peft import PeftModel
            self.model = PeftModel.from_pretrained(base, adapter_path)
        else:
            self.model = base

        if device == "cpu":
            self.model = self.model.to("cpu")

        self.model.eval()
        print(f"[SLM] {model_name} loaded successfully on {device}")

    def generate(self, question: str, schema_context: str, dialect: str = "sqlite") -> dict:
        import torch

        if getattr(self.tokenizer, "chat_template", None):
            messages = [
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
            ]
            prompt = self.tokenizer.apply_chat_template(
                messages, tokenize=False, add_generation_prompt=True
            )
        else:
            prompt = self.pb.build_prompt(question, schema_context, dialect=dialect)

        inputs = self.tokenizer(
            prompt, return_tensors="pt", truncation=True, max_length=3072
        )
        if self._device == "cpu":
            inputs = {k: v.to("cpu") for k, v in inputs.items()}
        else:
            inputs = {k: v.to(self.model.device) for k, v in inputs.items()}

        t0 = time.perf_counter()
        with torch.no_grad():
            out = self.model.generate(
                **inputs,
                max_new_tokens=self.max_new_tokens,
                do_sample=False,
                pad_token_id=self.tokenizer.eos_token_id,
                num_beams=1,
            )
        latency = time.perf_counter() - t0
        raw = self.tokenizer.decode(
            out[0][inputs["input_ids"].shape[1]:], skip_special_tokens=True
        )
        parsed = self.pb.parse_model_output(raw)
        return {
            **parsed,
            "confidence": 0.80 if not parsed["abstained"] else 0.70,
            "raw_output": raw,
            "latency_seconds": round(latency, 3),
            "model": self.model_display_name,
            "backend": "huggingface",
        }


def get_generator(backend: str = "huggingface", **kw) -> SQLGenerator:
    """Create the local HuggingFace SLM generator."""
    return HuggingFaceGenerator(**kw)
