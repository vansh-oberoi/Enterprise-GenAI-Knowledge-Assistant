"""Optional local CPU-only OpenAI-compatible test provider (no Ollama required).

Designed only for single-user local testing, not production exposure. The
default application provider remains Ollama qwen2.5:3b.
"""
import os
from threading import Lock
from uuid import uuid4
import time

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

MODEL = os.getenv("DEMO_HF_MODEL", "Qwen/Qwen2.5-0.5B-Instruct")
app = FastAPI(title="Local Transformers demo provider")
_lock = Lock()
_model = _tokenizer = None


def load_model():
    global _model, _tokenizer
    if _model is None:
        import torch
        from transformers import AutoModelForCausalLM, AutoTokenizer
        torch.set_num_threads(max(1, int(os.getenv("DEMO_CPU_THREADS", "3"))))
        _tokenizer = AutoTokenizer.from_pretrained(MODEL)
        _model = AutoModelForCausalLM.from_pretrained(MODEL, torch_dtype=torch.float32)
        _model.eval()


class Request(BaseModel):
    model: str
    messages: list[dict[str, str]]
    max_tokens: int = Field(default=128, ge=1, le=512)
    temperature: float = 0.0
    stream: bool = False


@app.get("/health")
def health():
    return {"status": "ok", "model": MODEL}


@app.post("/v1/chat/completions")
def completions(request: Request):
    if request.model != MODEL or request.stream:
        raise HTTPException(400, "Unsupported model or streaming request")
    with _lock:
        load_model()
        import torch
        message_text = _tokenizer.apply_chat_template(request.messages, tokenize=False, add_generation_prompt=True)
        encoded = _tokenizer(message_text, return_tensors="pt", truncation=False)
        if encoded["input_ids"].shape[1] > 8192:
            raise HTTPException(413, "Prompt exceeds local provider token limit")
        with torch.inference_mode():
            result = _model.generate(**encoded, max_new_tokens=min(request.max_tokens, 128),
                                     do_sample=False, pad_token_id=_tokenizer.eos_token_id)
        output_ids = result[0, encoded["input_ids"].shape[1]:]
        reply = _tokenizer.decode(output_ids, skip_special_tokens=True)
    return {"id": "chatcmpl-"+uuid4().hex, "object": "chat.completion", "created": int(time.time()),
            "model": MODEL, "choices":[{"index":0, "message":{"role":"assistant","content":reply},
                                       "finish_reason":"stop"}],
            "usage":{"prompt_tokens":int(encoded["input_ids"].shape[1]),
                     "completion_tokens":len(output_ids),
                     "total_tokens":int(encoded["input_ids"].shape[1])+len(output_ids)}}
