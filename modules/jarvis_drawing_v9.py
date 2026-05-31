# modules/jarvis_drawing_v9.py
# JARVIS Drawing Engine V9 — Stable Diffusion Local Generation
# Replaces V8's PIL primitive shapes with photorealistic/artistic AI output.
# Runs in isolated subprocess to avoid any DLL conflicts.
# ═════════════════════════════════════════════════════════════════════════════
from __future__ import annotations

import re
import os
import sys
import requests
from pathlib import Path

# ── Lazy-loaded pipeline singleton ──
_pipe = None


def _load_pipeline():
    """Lazy-load the Stable Diffusion pipeline (singleton)."""
    global _pipe
    if _pipe is not None:
        return _pipe
    try:
        from diffusers import StableDiffusionPipeline
        import torch
        _pipe = StableDiffusionPipeline.from_pretrained(
            "runwayml/stable-diffusion-v1-5",
            torch_dtype=torch.float16,
        ).to("cuda")
        _pipe.enable_attention_slicing()
        return _pipe
    except Exception as e:
        raise RuntimeError(f"Failed to load Stable Diffusion pipeline: {e}")


# ── ═══════════════════════════════════════════════════════════════════════
#  STYLE DETECTION
# ── ═══════════════════════════════════════════════════════════════════════

def _detect_style(query: str) -> str:
    """Detect art style from natural language query."""
    q = query.lower()
    if any(w in q for w in ["realistic", "photo", "real", "photograph"]):
        return "realistic"
    if any(w in q for w in ["watercolor", "watercolour", "water color"]):
        return "watercolor"
    if any(w in q for w in ["sketch", "pencil", "line art", "line drawing"]):
        return "sketch"
    if any(w in q for w in ["cartoon", "animated", "anime", "cel shaded"]):
        return "cartoon"
    if any(w in q for w in ["oil", "oil painting", "classical", "renaissance"]):
        return "oil painting"
    if any(w in q for w in ["digital art", "concept art", "artstation"]):
        return "digital art"
    return "digital art"


# ── ═══════════════════════════════════════════════════════════════════════
#  WEB DESCRIPTION FETCHER
# ── ═══════════════════════════════════════════════════════════════════════

def _fetch_description(subject: str) -> str:
    """Fetch a description of the subject from DDG + Wikipedia fallback."""
    description = ""
    try:
        search_q = f"{subject} appearance description what it looks like features"
        url = f"https://html.duckduckgo.com/html/?q={search_q.replace(' ', '+')}"
        r = requests.get(url, headers={"User-Agent": "Mozilla/5.0"}, timeout=8)
        text = re.sub(r"<[^>]+>", " ", r.text)
        text = re.sub(r"\s+", " ", text).strip()
        sentences = [s.strip() for s in text.split(".") if len(s.strip()) > 25 and any(c.isalpha() for c in s)]
        if sentences:
            description = " ".join(sentences[:3])[:600]
    except Exception as e:
        print(f"  [Draw DDG error: {e}]", flush=True)

    if not description:
        try:
            wiki_url = f"https://en.wikipedia.org/api/rest_v1/page/summary/{subject.replace(' ', '_')}"
            r = requests.get(wiki_url, headers={"User-Agent": "Mozilla/5.0 JARVIS/1.0"}, timeout=8)
            if r.status_code == 200:
                description = r.json().get("extract", "")[:600]
        except Exception as e:
            print(f"  [Draw wiki error: {e}]", flush=True)

    return description


# ── ═══════════════════════════════════════════════════════════════════════
#  PROMPT BUILDER
# ── ═══════════════════════════════════════════════════════════════════════

def _build_prompt(subject: str, description: str, style: str = "digital art") -> tuple[str, str]:
    """Build Stable Diffusion prompt + negative prompt."""
    base = f"{subject}, {description[:200]}" if description else subject

    quality_tags = "highly detailed, sharp focus, professional, 4k"

    style_tags = {
        "realistic":    "photorealistic, hyperrealistic, dslr photo, studio lighting",
        "watercolor":   "watercolor painting, soft edges, artistic, flowing colors",
        "sketch":       "pencil sketch, hand drawn, black and white, crosshatching",
        "cartoon":      "cartoon style, vibrant colors, cel shaded, clean lines",
        "oil painting": "oil painting, classical art, museum quality, rich textures",
        "digital art":  "digital art, concept art, artstation, trending on artstation",
    }.get(style, "digital art, concept art, artstation")

    negative = (
        "blurry, bad anatomy, ugly, watermark, text, deformed, low quality, "
        "disfigured, poorly drawn face, mutation, mutated, extra limbs, "
        "extra fingers, malformed limbs, missing arms, missing legs, "
        "extra arms, extra legs, fused fingers, too many fingers, long neck, "
        "cross-eyed, mutated hands, polar lowres, bad face"
    )

    prompt = f"{base}, {style_tags}, {quality_tags}"
    return prompt, negative


# ── ═══════════════════════════════════════════════════════════════════════
#  MAIN DRAW FUNCTION (in-process)
# ── ═══════════════════════════════════════════════════════════════════════

def draw_v9(subject: str, description: str, style: str, output_path: str) -> str:
    """
    Generate an image using Stable Diffusion.
    Returns the output path on success.
    """
    pipe = _load_pipeline()
    prompt, negative_prompt = _build_prompt(subject, description, style)

    image = pipe(
        prompt=prompt,
        negative_prompt=negative_prompt,
        num_inference_steps=25,
        guidance_scale=7.5,
        width=512,
        height=512,
    ).images[0]

    Path(output_path).parent.mkdir(parents=True, exist_ok=True)
    image.save(output_path)
    return output_path


# ── ═══════════════════════════════════════════════════════════════════════
#  SUBPROCESS SCRIPT GENERATOR
# ── ═══════════════════════════════════════════════════════════════════════

def generate_draw_script(subject: str, output_path: str, style: str, description: str, kill_file: str = "") -> str:
    """
    Generate a complete self-contained Python script string that:
      1. Loads Stable Diffusion
      2. Generates the image
      3. Saves it
      4. Opens a tkinter window to display it
      5. Polls kill_file every 200ms — closes gracefully when parent signals
    This script is meant to be launched via subprocess.Popen([sys.executable, "-c", script]).
    """
    prompt, negative = _build_prompt(subject, description, style)

    kill_check = f'''
    # Graceful close via kill-file polling
    kill_path = r"{kill_file}"
    def _check_kill():
        if os.path.exists(kill_path):
            try:
                os.remove(kill_path)
            except Exception:
                pass
            root.destroy()
            return
        root.after(200, _check_kill)
    root.after(200, _check_kill)
''' if kill_file else ""

    script = f'''
import os, sys, warnings
warnings.filterwarnings("ignore")

output_path = r"{output_path}"
os.makedirs(os.path.dirname(output_path), exist_ok=True)

try:
    import torch
    from diffusers import StableDiffusionPipeline
    from PIL import ImageTk, Image
    import tkinter as tk

    print("  [SD] Loading Stable Diffusion v1.5...", flush=True)
    pipe = StableDiffusionPipeline.from_pretrained(
        "runwayml/stable-diffusion-v1-5",
        torch_dtype=torch.float16,
    ).to("cuda")
    pipe.enable_attention_slicing()

    print("  [SD] Generating image...", flush=True)
    image = pipe(
        prompt={repr(prompt)},
        negative_prompt={repr(negative)},
        num_inference_steps=25,
        guidance_scale=7.5,
        width=512,
        height=512,
    ).images[0]

    image.save(output_path)
    print(f"  [SD] Image saved to {{output_path}}", flush=True)

    # Resize to fit window (account for title bar, borders, padding)
    MAX_W, MAX_H = 500, 500
    if image.width > MAX_W or image.height > MAX_H:
        image = image.copy()
        image.thumbnail((MAX_W, MAX_H), Image.LANCZOS)

    # Show in tkinter
    root = tk.Tk()
    root.title("JARVIS drew: {subject.replace(chr(39), chr(92)+chr(39))}")
    root.geometry("560x580")
    root.configure(bg="#1a1a2e")
    photo = ImageTk.PhotoImage(image)
    label = tk.Label(root, image=photo, bg="#1a1a2e")
    label.pack(expand=True, fill="both", padx=10, pady=10)
    root.protocol("WM_DELETE_WINDOW", lambda: (root.destroy(), sys.exit(0)))
{kill_check}
    root.mainloop()

except Exception as e:
    print(f"  [SD subprocess ERROR] {{e}}", flush=True)
    import traceback
    traceback.print_exc()
    sys.exit(1)
'''
    return script


# ── ═══════════════════════════════════════════════════════════════════════
#  TEST
# ── ═══════════════════════════════════════════════════════════════════════

if __name__ == "__main__":
    print("JARVIS Drawing V9 -- self-test")
    print("=" * 50)

    # Test style detection
    tests = [
        "draw me a realistic dog",
        "sketch a cat",
        "watercolor painting of a sunset",
        "cartoon elephant",
        "oil painting of a castle",
        "draw me a dragon",
    ]
    for t in tests:
        print(f"  '{t}' -> style='{_detect_style(t)}'")

    # Test prompt building
    prompt, neg = _build_prompt("dragon", "large winged reptile with scales", "digital art")
    print(f"\nPrompt: {prompt[:100]}...")
    print(f"Negative: {neg[:80]}...")
