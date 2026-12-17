"""Optional local photorealistic inpainting backend.

Model weights are downloaded on first use. No external paid API is called.
"""
from __future__ import annotations
import os
from functools import lru_cache

MODEL_ID = os.getenv("SR_INPAINT_MODEL", "diffusers/stable-diffusion-xl-1.0-inpainting-0.1")

@lru_cache(maxsize=1)
def get_pipeline():
    try:
        import torch
        from diffusers import StableDiffusionXLInpaintPipeline
    except Exception as exc:
        raise RuntimeError(
            "AI-генерация не установлена. Установите backend/requirements-ai.txt. "
            f"Причина: {type(exc).__name__}: {str(exc)[:160]}"
        ) from exc

    allow_cpu = os.getenv("SR_ALLOW_CPU_AI", "0").lower() in {"1", "true", "yes"}
    if not torch.cuda.is_available() and not allow_cpu:
        raise RuntimeError(
            "Для локальной SDXL Inpainting нужна NVIDIA GPU с CUDA. "
            "Для медленного CPU-теста задайте SR_ALLOW_CPU_AI=1."
        )
    dtype = torch.float16 if torch.cuda.is_available() else torch.float32
    pipe = StableDiffusionXLInpaintPipeline.from_pretrained(
        MODEL_ID,
        torch_dtype=dtype,
        use_safetensors=True,
        variant="fp16" if dtype == torch.float16 else None,
    )
    if torch.cuda.is_available():
        pipe.to("cuda")
        try:
            pipe.enable_xformers_memory_efficient_attention()
        except Exception:
            pipe.enable_attention_slicing()
    else:
        pipe.to("cpu")
        pipe.enable_attention_slicing()
    return pipe
