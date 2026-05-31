# JARVIS Drawing V9 — Plan

## Current System (V8) — How It Works
1. User says "draw me a dog"
2. `handle_draw()` web-searches for a description of the subject
3. `_build_drawing_recipe()` parses the description into a structured recipe
   (detects category: animal/person/vehicle/building/plant/abstract)
4. `_recipe_to_pil_code()` converts the recipe into PIL Python code using
   primitive shapes (ellipses, rects, lines, polygons)
5. The generated PIL code runs in a subprocess and displays in a tkinter window

## Problem with V8
- Output is crude geometric shapes — recognizable but not impressive
- Every subject is drawn with the same set of primitives regardless of complexity
- No shading, gradients, textures, or detail
- Rule-based: the code always produces similar-looking results for the same category
- Cannot draw things outside its hardcoded category list in any meaningful way

---

## Recommended Approach — V9: Stable Diffusion Local (Best Option)

### Why Stable Diffusion
- **Fully local** — runs on Gerald's GPU, nothing sent to any server
- **Photorealistic or artistic output** — vastly better than PIL primitives
- **Same formula JARVIS already uses** — generates and runs code in subprocess
- **Already has a GPU** — CUDA 12.4, confirmed working
- **One-time model download** (~2-4GB), cached forever after
- **Fast on GPU** — 2-5 seconds per image with the right model
- **Keeps JARVIS's existing formula** — generate code → run subprocess → show in tkinter

### Recommended Model: `SDXL-Turbo` or `SD 1.5`
| Model | Size | Speed | Quality | VRAM needed |
|-------|------|-------|---------|-------------|
| `SD 1.5` | 2GB | ~3s/img | Good | 4GB |
| `SDXL-Turbo` | 4GB | ~2s/img | Excellent | 6GB |
| `SDXL 1.0` | 6.5GB | ~8s/img | Best | 8GB |

**Recommend starting with SD 1.5** — fastest, lowest VRAM, best compatibility.
Upgrade to SDXL-Turbo once confirmed working.

### Installation
```powershell
conda activate jarvis
pip install diffusers transformers accelerate torch torchvision
pip install invisible-watermark  # optional, suppresses a warning
```

Models download automatically on first use via HuggingFace and cache to:
`C:\Users\netge\.cache\huggingface\hub\`

---

## Implementation Plan

### Core Drawing Engine: `modules/jarvis_drawing_v9.py`

**Self-contained module, no piggybacking on V8.**

#### Section 1 — Imports & Setup
```python
import os, subprocess, sys, re, random, time, requests
from pathlib import Path

# Lazy-load diffusers pipeline — only imported when first draw is requested
_pipe = None

def _load_pipeline():
    global _pipe
    if _pipe is None:
        from diffusers import StableDiffusionPipeline
        import torch
        _pipe = StableDiffusionPipeline.from_pretrained(
            "runwayml/stable-diffusion-v1-5",
            torch_dtype=torch.float16
        ).to("cuda")
        _pipe.enable_attention_slicing()  # reduces VRAM usage
    return _pipe
```

#### Section 2 — Prompt Builder
`_build_prompt(subject, description, style) -> str`

Converts the subject + web description into a rich SD prompt:
```python
def _build_prompt(subject: str, description: str, style: str = "digital art") -> str:
    base = f"{subject}, {description[:200]}"
    quality_tags = "highly detailed, sharp focus, professional, 4k"
    style_tags = {
        "digital art":    "digital art, concept art, artstation",
        "realistic":      "photorealistic, hyperrealistic, dslr photo",
        "watercolor":     "watercolor painting, soft edges, artistic",
        "sketch":         "pencil sketch, hand drawn, black and white",
        "cartoon":        "cartoon style, vibrant colors, cel shaded",
        "oil painting":   "oil painting, classical art, museum quality",
    }.get(style, "digital art, concept art")
    negative = "blurry, bad anatomy, ugly, watermark, text, deformed, low quality"
    return f"{base}, {style_tags}, {quality_tags}", negative
```

#### Section 3 — Web Description Fetcher
`_fetch_description(subject) -> str`

Same DDG + Wikipedia fallback JARVIS already uses in V8 — copied verbatim.

#### Section 4 — Style Detector
`_detect_style(query) -> str`

Detect if user asked for a specific art style:
```python
def _detect_style(query: str) -> str:
    q = query.lower()
    if any(w in q for w in ["realistic", "photo", "real"]):     return "realistic"
    if any(w in q for w in ["watercolor", "watercolour"]):      return "watercolor"
    if any(w in q for w in ["sketch", "pencil", "line art"]):   return "sketch"
    if any(w in q for w in ["cartoon", "animated", "anime"]):   return "cartoon"
    if any(w in q for w in ["oil", "painting", "classical"]):   return "oil painting"
    return "digital art"  # default
```

#### Section 5 — Main Draw Function
`draw_v9(subject, description, style, output_path) -> str`

```python
def draw_v9(subject: str, description: str, style: str, output_path: str) -> str:
    pipe = _load_pipeline()
    prompt, negative_prompt = _build_prompt(subject, description, style)
    
    image = pipe(
        prompt=prompt,
        negative_prompt=negative_prompt,
        num_inference_steps=25,      # 20-30 steps = good quality/speed balance
        guidance_scale=7.5,
        width=512, height=512,
    ).images[0]
    
    image.save(output_path)
    return output_path
```

#### Section 6 — Subprocess Script Generator
`generate_draw_script(subject, output_path) -> str`

Generates a complete Python script string (same pattern JARVIS already uses)
that can be launched via `subprocess.Popen([sys.executable, "-c", script])`:

```python
def generate_draw_script(subject: str, output_path: str, style: str, description: str) -> str:
    prompt, negative = _build_prompt(subject, description, style)
    return f"""
import torch
from diffusers import StableDiffusionPipeline
from PIL import ImageTk
import tkinter as tk

pipe = StableDiffusionPipeline.from_pretrained(
    "runwayml/stable-diffusion-v1-5",
    torch_dtype=torch.float16
).to("cuda")
pipe.enable_attention_slicing()

image = pipe(
    prompt={repr(prompt)},
    negative_prompt={repr(negative)},
    num_inference_steps=25,
    guidance_scale=7.5,
    width=512, height=512,
).images[0]

image.save({repr(output_path)})

root = tk.Tk()
root.title("JARVIS drew: {subject}")
root.geometry("560x580")
root.configure(bg="#1a1a2e")
photo = ImageTk.PhotoImage(image)
label = tk.Label(root, image=photo, bg="#1a1a2e")
label.pack(expand=True, fill="both", padx=10, pady=10)
root.protocol("WM_DELETE_WINDOW", lambda: (root.destroy(), __import__('sys').exit(0)))
root.mainloop()
"""
```

---

## Changes to `jarvis_ghost_chat_v9.py`

### Update `handle_draw()`

Replace the V8 recipe/PIL approach with V9 Stable Diffusion:

```python
def handle_draw(self, query: str) -> str:
    from modules.jarvis_drawing_v9 import generate_draw_script, _fetch_description, _detect_style  # V9 SD engine
    
    # 1. Extract subject (same logic as V8)
    subject = _extract_subject(query)
    
    # 2. Detect art style from query
    style = _detect_style(query)
    
    # 3. Speak while fetching description
    say(f"Searching online for what a {subject} looks like...")
    description = _fetch_description(subject)
    
    # 4. Generate the subprocess script
    drawings_dir = os.path.abspath("drawings")
    os.makedirs(drawings_dir, exist_ok=True)
    output_path = os.path.join(drawings_dir, f"{subject.replace(' ', '_')}.png")
    
    script = generate_draw_script(subject, output_path, style, description)
    
    # 5. Launch subprocess (same as V8)
    say(f"Drawing a {style} of a {subject}. This will take a few seconds...")
    try:
        self._drawing_proc = subprocess.Popen([sys.executable, "-c", script])
    except Exception as e:
        return f"I tried to draw a {subject} but something went wrong: {e}"
    
    set_mute()
    return f"Drawing a {subject} in {style} style. I'll go quiet while you look."
```

### Add V8 Fallback
If Stable Diffusion fails to load (e.g. not enough VRAM, model not downloaded yet),
automatically fall back to V8 PIL drawing with a warning log:
```python
except Exception as e:
    print(f"  [SD failed, falling back to V8 PIL: {e}]", flush=True)
    return self._handle_draw_v8(query)  # V8 PIL drawing kept as fallback inside jarvis_ghost_chat_v9.py
```

---

## Style Keywords JARVIS Understands

| User says | Style used |
|-----------|-----------|
| "draw me a realistic dog" | photorealistic |
| "sketch a cat" / "pencil drawing of" | pencil sketch |
| "watercolor painting of a sunset" | watercolor |
| "cartoon elephant" / "anime style" | cartoon |
| "oil painting of a castle" | oil painting |
| "draw me a dragon" (no style) | digital art (default) |

---

## Progressive Enhancement Path
Once V9 is working, these are easy upgrades:

| Upgrade | What it adds | Effort |
|---------|-------------|--------|
| Switch to SDXL-Turbo | Better quality, still fast | Change model ID |
| Add ControlNet | Draw JARVIS's V8 sketch as a pose guide for SD | Medium |
| Add img2img | User uploads a rough sketch, SD refines it | Small |
| Add LoRA support | Fine-tuned styles (anime, comic book, etc.) | Small |
| Save prompt history | JARVIS remembers what he drew | Small |

---

## Files to Create/Modify
| File | Action |
|------|--------|
| `modules/jarvis_drawing_v9.py` | **Create** — SD pipeline, prompt builder, script generator |
| `jarvis_ghost_chat_v9.py` | **Create** — `handle_draw()` uses V9 Stable Diffusion engine, V8 PIL kept as fallback |

## Files to Leave Unchanged
| File | Reason |
|------|--------|
| `jarvis_ghost_chat_v8.py` | Current version — untouched, V8 forks from this |
| `jarvis_ghost_chat_v1-v8.py` | All previous versions — untouched |
| `modules/jarvis_music_v8.py` | V8 music module — untouched |

---

## Risk Mitigation
- **Not enough VRAM**: `enable_attention_slicing()` reduces peak VRAM; if still OOM,
  switch to `torch_dtype=torch.float32` and `device="cpu"` (slower but works)
- **Model download fails**: Catch HuggingFace download error, fall back to V8 PIL
- **First draw is slow**: Model loads once, cached in `_pipe` singleton for all subsequent draws
- **Subprocess isolation**: SD runs in subprocess same as V8, so a crash doesn't kill JARVIS
- **cuDNN conflict**: SD uses the same PyTorch as the rest of the env — no new DLL issues
  since jarvis env's cuDNN is already fixed
