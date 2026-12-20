"""Genera un reel vertical: guion con Gemini, voz con Edge TTS, video con FFmpeg."""
import asyncio
import json
import os
import random
import subprocess
import tempfile
import textwrap
import time
from pathlib import Path

import requests
from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parent.parent
W, H, FPS = 1080, 1920, 30
FONT_BOLD = os.environ.get("FONT_BOLD", str(ROOT / "assets" / "Montserrat-ExtraBold.ttf"))
FONT_REG = os.environ.get("FONT_REG", str(ROOT / "assets" / "Montserrat-SemiBold.ttf"))
GEMINI_MODELS = os.environ.get("GEMINI_MODEL", "gemini-3.5-flash-lite,gemini-3.5-flash,gemini-flash-latest").split(",")

PROMPT = """Eres guionista de reels de Instagram para la marca {name} ({handle}).
Sobre la marca: {about}
Objetivo del contenido: {goal}

Escribe el guion de UN reel "faceless" de 20 a 35 segundos, narrado por una voz en off.
Reglas:
- Español neutro latinoamericano. Nada de modismos regionales (ni salvadoreños, ni mexicanos, ni argentinos). Trato de "tú".
- Público: dueños de negocios de México, Centroamérica y Sudamérica. No menciones un país, ciudad ni moneda en particular; que sirva igual para todos.
- Tono moderadamente relajado, cercano y con energía, sin sonar vendedor agresivo. Sin emojis en la narración.
- Primera línea = gancho fuerte que detenga el scroll (pregunta o dato que duela).
- Entre 5 y 7 líneas en total. Cada línea entre 5 y 16 palabras, que se pueda leer en pantalla.
- Última línea = llamado a la acción: {cta}
- No inventes precios, cifras de clientes ni testimonios.
- Tema distinto a estos temas recientes: {recent}
{feedback}
Devuelve SOLO JSON con esta forma:
{{"topic": "tema corto", "lines": ["línea 1", "..."], "caption": "texto del post (2-4 frases, puede llevar 1-3 emojis)", "hashtags": ["#tag", "..."]}}
Usa de 5 a 8 hashtags relevantes en español."""


def write_script(brand: dict, recent_topics: list[str], feedback: str | None = None, previous: dict | None = None) -> dict:
    fb = ""
    if feedback and previous:
        fb = (
            "\nEl dueño revisó la versión anterior y pidió cambios. Versión anterior:\n"
            + json.dumps(previous, ensure_ascii=False)
            + f"\nCambios pedidos: {feedback}\nAplica los cambios manteniendo lo que no se criticó."
        )
    elif feedback:
        fb = f"\nIndicación del dueño: {feedback}"
    prompt = PROMPT.format(
        name=brand["name"], handle=brand["handle"], about=brand["about"], goal=brand["goal"],
        cta=brand["cta"], recent=", ".join(recent_topics[-20:]) or "ninguno", feedback=fb,
    )
    body = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"responseMimeType": "application/json", "temperature": 1.0},
    }
    last = None
    for attempt in range(3):
        for model in GEMINI_MODELS:
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{model.strip()}:generateContent"
            try:
                r = requests.post(url, json=body, headers={"x-goog-api-key": os.environ["GEMINI_API_KEY"].strip()}, timeout=90)
                if r.status_code >= 400:
                    raise RuntimeError(f"HTTP {r.status_code}: {r.text[:300]}")
                text = r.json()["candidates"][0]["content"]["parts"][0]["text"]
                break
            except Exception as e:  # modelo saturado o retirado: probar el siguiente
                last = e
                print(f"Gemini {model} falló: {e}", flush=True)
        else:
            time.sleep(10 * (attempt + 1))
            continue
        break
    else:
        raise RuntimeError(f"Gemini no respondió: {last}")
    data = json.loads(text)
    assert isinstance(data.get("lines"), list) and 3 <= len(data["lines"]) <= 9, data
    return data


async def _tts(text: str, voice: str, out: Path):
    import edge_tts

    await edge_tts.Communicate(text, voice, rate="+6%").save(str(out))


def tts(text: str, voice: str, out: Path):
    asyncio.run(_tts(text, voice, out))


def duration(path: Path) -> float:
    out = subprocess.check_output([
        "ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)
    ])
    return float(out.strip())


def hex_rgb(h: str):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def make_background(accent: str, out: Path, seed: int):
    """Fondo oscuro con manchas difusas del color de marca (más grande que el cuadro para moverlo)."""
    rnd = random.Random(seed)
    bw, bh = W + 240, H + 240
    img = Image.new("RGB", (bw, bh), (8, 8, 10))
    glow = Image.new("RGB", (bw, bh), (0, 0, 0))
    d = ImageDraw.Draw(glow)
    acc = hex_rgb(accent)
    for _ in range(3):
        r = rnd.randint(350, 650)
        x, y = rnd.randint(0, bw), rnd.randint(0, bh)
        d.ellipse([x - r, y - r, x + r, y + r], fill=tuple(int(c * 0.55) for c in acc))
    glow = glow.filter(ImageFilter.GaussianBlur(220))
    img = Image.blend(img, glow, 0.85)
    img.save(out)


def wrap(text: str, font: ImageFont.FreeTypeFont, max_w: int) -> list[str]:
    for width in range(22, 6, -1):
        lines = textwrap.wrap(text, width=width)
        if all(font.getlength(l) <= max_w for l in lines):
            return lines
    return textwrap.wrap(text, width=8)


def make_text_layer(text: str, brand: dict, out: Path, is_hook: bool, idx: int, total: int):
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    size = 96 if is_hook else 82
    font = ImageFont.truetype(FONT_BOLD, size)
    while True:
        lines = wrap(text.upper() if is_hook else text, font, W - 160)
        if len(lines) <= 6 or size <= 56:
            break
        size -= 6
        font = ImageFont.truetype(FONT_BOLD, size)
    line_h = int(size * 1.22)
    block_h = line_h * len(lines)
    y = (H - block_h) // 2 - 60
    acc = hex_rgb(brand["accent"])
    if is_hook:
        pad = 40
        maxw = max(font.getlength(l) for l in lines)
        d.rounded_rectangle([(W - maxw) / 2 - pad, y - pad, (W + maxw) / 2 + pad, y + block_h + pad - 10],
                            radius=36, fill=acc + (235,))
    for l in lines:
        lw = font.getlength(l)
        x = (W - lw) / 2
        d.text((x + 4, y + 5), l, font=font, fill=(0, 0, 0, 160))
        d.text((x, y), l, font=font, fill=(255, 255, 255, 255))
        y += line_h
    # acento bajo el bloque
    if not is_hook:
        d.rounded_rectangle([W / 2 - 70, y + 30, W / 2 + 70, y + 42], radius=6, fill=acc + (255,))
    # marca abajo
    small = ImageFont.truetype(FONT_REG, 44)
    hl = brand["handle"]
    d.text(((W - small.getlength(hl)) / 2, H - 260), hl, font=small, fill=(255, 255, 255, 200))
    # puntos de progreso
    dot, gap = 14, 18
    tw = total * dot + (total - 1) * gap
    x0 = (W - tw) / 2
    for i in range(total):
        fill = acc + (255,) if i <= idx else (255, 255, 255, 70)
        d.ellipse([x0 + i * (dot + gap), 170, x0 + i * (dot + gap) + dot, 170 + dot], fill=fill)
    img.save(out)


def render_segment(bg: Path, layer: Path, audio: Path, out: Path, seg_index: int):
    dur = duration(audio) + 0.35
    dx = 60 if seg_index % 2 == 0 else -60
    vf = (
        f"[0:v]crop={W}:{H}:x='120+{dx}*sin(t/{dur:.2f}*1.57)':y='120+40*t/{dur:.2f}',setsar=1[bg];"
        f"[1:v]format=rgba,fade=in:st=0:d=0.22:alpha=1[tx];"
        f"[bg][tx]overlay=x=0:y='max(0,(0.22-t)*300)':format=auto,format=yuv420p[v];"
        f"[2:a]apad=pad_dur=0.35[a]"
    )
    subprocess.run([
        "ffmpeg", "-y", "-v", "error",
        "-loop", "1", "-framerate", str(FPS), "-i", str(bg),
        "-loop", "1", "-framerate", str(FPS), "-i", str(layer),
        "-i", str(audio),
        "-filter_complex", vf, "-map", "[v]", "-map", "[a]",
        "-t", f"{dur:.3f}", "-r", str(FPS),
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
        "-c:a", "aac", "-b:a", "160k", "-ar", "48000", "-ac", "2",
        str(out),
    ], check=True)


def build_video(brand: dict, script: dict, out: Path, seed: int = 0, tts_fn=tts):
    lines = script["lines"]
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        bg = td / "bg.png"
        make_background(brand["accent"], bg, seed)
        segs = []
        for i, line in enumerate(lines):
            audio = td / f"a{i}.mp3"
            tts_fn(line, brand["voice"], audio)
            layer = td / f"t{i}.png"
            make_text_layer(line, brand, layer, is_hook=(i == 0), idx=i, total=len(lines))
            seg = td / f"s{i}.mp4"
            render_segment(bg, layer, audio, seg, i)
            segs.append(seg)
        lst = td / "list.txt"
        lst.write_text("".join(f"file '{s}'\n" for s in segs))
        subprocess.run([
            "ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(lst),
            "-c:v", "libx264", "-preset", "medium", "-crf", "21", "-pix_fmt", "yuv420p",
            "-profile:v", "high", "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", str(out),
        ], check=True)
    return out


def caption_text(script: dict) -> str:
    return script["caption"].strip() + "\n\n" + " ".join(script.get("hashtags", []))
