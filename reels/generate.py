"""Genera un reel vertical estilo "historia":
guion por escenas con Gemini, voz con Edge TTS (tiempos por palabra para subtítulos),
fotos de stock de Pexels y animaciones HTML grabadas cuadro por cuadro con Chrome + FFmpeg."""
import asyncio
import base64
import json
import os
import re
import subprocess
import tempfile
import time
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent.parent
TEMPLATE = ROOT / "reels" / "render" / "template.html"
W, H, FPS = 1080, 1920, 30
GEMINI_MODELS = os.environ.get("GEMINI_MODEL", "gemini-3.5-flash-lite,gemini-3.5-flash,gemini-flash-latest").split(",")
SCENE_TYPES = {"photo", "chat", "stat", "services", "title", "profile", "website", "dashboard", "cta"}

PROMPT = """Eres director creativo de reels de Instagram para la marca {name} ({handle}).
Sobre la marca: {about}
Objetivo del contenido: {goal}

Crea UN reel "faceless" de 35 a 50 segundos contado como una mini historia, con voz en off y escenas animadas.
Estilo de referencia: abre con una escena concreta y cinematográfica (ej. "Son las 2:47 de la mañana... y alguien le acaba de escribir a tu negocio"),
muestra el problema con un caso real de un negocio pequeño (barbería, restaurante, clínica, tienda, taller...), luego la solución, ejemplos por industria y cierre.

Reglas del texto:
- Español neutro latinoamericano, trato de "tú". Nada de modismos de un país. Público: México, Centroamérica y Sudamérica; no menciones país, ciudad ni moneda.
- Tono cercano, con ritmo, frases cortas. Nada de emojis en la narración.
- En cada narración marca 1 o 2 palabras clave con *asteriscos* (se ven en rojo).
- Total de narración: entre 85 y 120 palabras.
- La última escena SIEMPRE invita a escribir por mensaje directo (DM). Nunca pidas comentar. Llamado: {cta}
- No inventes precios, cifras reales de clientes ni testimonios. Los negocios del ejemplo son ficticios.
- Tema distinto a estos temas recientes: {recent}
{feedback}
Tipos de escena disponibles (usa entre 7 y 10 escenas, variadas; la última debe ser "cta" y la penúltima "profile" o "title"):
- photo: foto cinematográfica de fondo. Campos: "query" (búsqueda en INGLÉS para foto de stock vertical, concreta y con ambiente, ej. "smartphone on nightstand at night dark"),
  opcionales: "clock" (hora grande, ej "2:47"), "title" (palabra entre corchetes, ej "Barberías"), "big" (palabra grande en itálica, ej "dormido") con "sub", "badge" (ej "barberianorte.com · agente IA activo").
- chat: conversación de WhatsApp. Campos: "contact" (nombre del negocio o cliente), "messages": [{{"from":"client"|"business","text":"..."}}] (2 a 3 mensajes cortos).
- stat: número grande con logo. Campos: "big" (ej "24h", "7 días", "0 llamadas perdidas"), "label" (frase corta, puede llevar *clave*).
- services: logo al centro con tarjetas de servicios. Campos: "heading" (2-3 palabras), "items": lista de 4 a 6 nombres cortos.
- title: titular grande sobre fondo claro. Campos: "text" (parte en negrita), "accent_text" (parte en itálica roja).
- website: navegador mostrando una web nueva. Campos: "url" (algo.itskert.com), "site_title", "button", "query" (foto en inglés para la portada).
- dashboard: panel de un sistema a la medida. Campos: "panel_title", "kpis": [["valor","etiqueta"],...3], "rows": [4 eventos automáticos cortos].
- profile: tarjeta del perfil de Instagram de la marca y alguien escribiéndole por DM. Campos: "bio" (corta), "dm_text" (lo que escribe el cliente), "dm" (respuesta automática corta).
- cta: logo, usuario y botón final. Campos: "button" (ej "Escríbenos por DM").
Cada escena lleva "narration" (lo que dice la voz durante esa escena, 4 a 22 palabras).

Devuelve SOLO JSON:
{{"topic": "tema corto", "scenes": [{{"type": "...", "narration": "...", ...}}], "caption": "texto del post (2-4 frases, 1-3 emojis, invita a escribir por DM)", "hashtags": ["#tag", ...]}}
Usa de 5 a 8 hashtags en español."""


def _gemini(prompt: str) -> str:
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
                return r.json()["candidates"][0]["content"]["parts"][0]["text"]
            except Exception as e:  # modelo saturado o retirado: probar el siguiente
                last = e
                print(f"Gemini {model} falló: {e}", flush=True)
        time.sleep(10 * (attempt + 1))
    raise RuntimeError(f"Gemini no respondió: {last}")


def write_script(brand: dict, recent_topics: list[str], feedback: str | None = None, previous: dict | None = None) -> dict:
    fb = ""
    if feedback and previous:
        prev = {k: previous.get(k) for k in ("topic", "scenes", "caption")}
        fb = ("\nEl dueño revisó la versión anterior y pidió cambios. Versión anterior:\n" + json.dumps(prev, ensure_ascii=False)
              + f"\nCambios pedidos: {feedback}\nAplica los cambios manteniendo lo que no se criticó.")
    elif feedback:
        fb = f"\nIndicación del dueño: {feedback}"
    prompt = PROMPT.format(name=brand["name"], handle=brand["handle"], about=brand["about"], goal=brand["goal"],
                           cta=brand["cta"], recent=", ".join(recent_topics[-20:]) or "ninguno", feedback=fb)
    for _ in range(3):
        data = json.loads(_gemini(prompt))
        scenes = [s for s in data.get("scenes", []) if isinstance(s, dict) and s.get("narration")]
        for s in scenes:
            if s.get("type") not in SCENE_TYPES:
                s["type"] = "photo"
            for k in ("narration", "query", "clock", "title", "big", "sub", "badge", "contact", "label", "heading", "text",
                      "accent_text", "url", "site_title", "button", "panel_title", "bio", "dm_text", "dm"):
                v = s.get(k)
                if isinstance(v, dict):
                    s[k] = " ".join(str(x) for x in v.values())
                elif isinstance(v, list):
                    s[k] = " ".join(str(x) for x in v)
                elif v is not None and not isinstance(v, str):
                    s[k] = str(v)
        if len(scenes) >= 4:
            if scenes[-1]["type"] != "cta":
                scenes.append({"type": "cta", "narration": brand["cta"]})
            data["scenes"] = scenes
            return data
    raise RuntimeError("Gemini no devolvió escenas válidas")


# ---------- voz ----------
async def _tts(text: str, voice: str, out: Path):
    import edge_tts

    words = []
    comm = edge_tts.Communicate(text, voice, rate="+4%", boundary="WordBoundary")
    with open(out, "wb") as f:
        async for chunk in comm.stream():
            if chunk["type"] == "audio":
                f.write(chunk["data"])
            elif chunk["type"] == "WordBoundary":
                words.append({"start": chunk["offset"] / 1e7, "end": (chunk["offset"] + chunk["duration"]) / 1e7, "text": chunk["text"]})
    return words


def tts(text: str, voice: str, out: Path):
    for i in range(3):
        try:
            return asyncio.run(_tts(text, voice, out))
        except Exception as e:
            print("Edge TTS falló, reintento:", e, flush=True)
            time.sleep(3 * (i + 1))
    raise RuntimeError("Edge TTS no respondió")


def duration(path: Path) -> float:
    return float(subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)]).strip())


def align_words(narration: str, boundaries: list[dict], total: float):
    """Une las palabras del guion (con *clave*) con los tiempos de Edge TTS."""
    tokens = narration.split()
    out = []
    hl_open = False
    for i, tok in enumerate(tokens):
        starts = tok.startswith("*")
        hl = hl_open or starts
        if starts:
            hl_open = True
        if tok.rstrip(".,;:!?…\"'»)").endswith("*"):
            hl_open = False
        clean = tok.replace("*", "")
        if boundaries:
            j = min(int(i * len(boundaries) / len(tokens)), len(boundaries) - 1)
            # buscar coincidencia exacta cerca
            norm = lambda s: re.sub(r"\W", "", s.lower())
            for k in range(max(0, j - 3), min(len(boundaries), j + 4)):
                if norm(boundaries[k]["text"]) and norm(boundaries[k]["text"]) == norm(clean):
                    j = k
                    break
            st = boundaries[j]["start"]
        else:
            st = total * i / max(1, len(tokens))
        out.append({"w": clean, "start": st, "hl": hl})
    for i, w in enumerate(out):
        w["end"] = out[i + 1]["start"] if i + 1 < len(out) else total
        if i and w["start"] < out[i - 1]["start"]:
            w["start"] = out[i - 1]["start"]
    return out


# ---------- fotos ----------
def pexels_photo(query: str, dest: Path, used: set) -> str | None:
    key = os.environ.get("PEXELS_API_KEY", "").strip()
    if not key or not query:
        return None
    try:
        r = requests.get("https://api.pexels.com/v1/search", headers={"Authorization": key}, timeout=30,
                         params={"query": query, "orientation": "portrait", "per_page": 15, "size": "large"})
        r.raise_for_status()
        photos = [p for p in r.json().get("photos", []) if p["id"] not in used]
        if not photos:
            return None
        p = photos[0]
        used.add(p["id"])
        img = requests.get(p["src"]["original"] + "?auto=compress&cs=tinysrgb&fit=crop&w=1200&h=2134", timeout=60)
        img.raise_for_status()
        dest.write_bytes(img.content)
        return dest.as_uri()
    except Exception as e:
        print("Pexels falló:", e, flush=True)
        return None


def file_uri(path: Path) -> str:
    return path.resolve().as_uri()


# ---------- render ----------
def chrome_path():
    for p in (os.environ.get("CHROME_PATH"), "/usr/bin/google-chrome", "/usr/bin/google-chrome-stable", "/usr/bin/chromium"):
        if p and Path(p).exists():
            return p
    return None


def render_html(story: dict, html_dir: Path, frames_out: Path, audio: Path, out: Path):
    from playwright.sync_api import sync_playwright

    page_path = html_dir / "index.html"
    page_path.write_text(TEMPLATE.read_text().replace("../../assets/", (ROOT / "assets").resolve().as_uri() + "/")
                         .replace("<script>\nconst S", "<script>\nwindow.STORY = " + json.dumps(story, ensure_ascii=False) + ";\nconst S", 1))
    total = story["duration"]
    n = int(total * FPS)
    ff = subprocess.Popen([
        "ffmpeg", "-y", "-v", "error", "-f", "image2pipe", "-framerate", str(FPS), "-c:v", "mjpeg", "-i", "-",
        "-i", str(audio), "-map", "0:v", "-map", "1:a", "-af", "apad", "-t", f"{total:.3f}", "-c:v", "libx264", "-preset", "medium", "-crf", "20",
        "-pix_fmt", "yuv420p", "-profile:v", "high", "-r", str(FPS), "-c:a", "aac", "-b:a", "160k",
        "-movflags", "+faststart", str(out),
    ], stdin=subprocess.PIPE)
    with sync_playwright() as p:
        kw = {"args": ["--allow-file-access-from-files", "--disable-web-security", "--font-render-hinting=none"]}
        cp = chrome_path()
        if cp:
            kw["executable_path"] = cp
        browser = p.chromium.launch(**kw)
        page = browser.new_page(viewport={"width": W, "height": H}, device_scale_factor=1)
        page.goto(page_path.as_uri())
        page.wait_for_function("window.READY === true")
        page.evaluate("document.fonts.ready")
        page.evaluate("Promise.all([...document.images].map(i => i.decode().catch(() => {})))")
        page.evaluate("""() => Promise.all([...document.querySelectorAll('[style*="background-image"]')].map(e => {
            const m = getComputedStyle(e).backgroundImage.match(/url\\("?(.*?)"?\\)/); if (!m) return;
            const im = new Image(); im.src = m[1]; return im.decode().catch(() => {}); }))""")
        for i in range(n):
            page.evaluate(f"window.seek({i / FPS})")
            ff.stdin.write(page.screenshot(type="jpeg", quality=92))
        browser.close()
    ff.stdin.close()
    if ff.wait() != 0:
        raise RuntimeError("FFmpeg falló al armar el video")


def build_video(brand: dict, script: dict, out: Path, seed: int = 0, tts_fn=tts):
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        html_dir = ROOT / "reels" / "render" / "_work"
        html_dir.mkdir(exist_ok=True)
        scenes, t, used = [], 0.0, set()
        audio_parts = []
        for i, sc in enumerate(script["scenes"]):
            sc = dict(sc)
            narration = sc["narration"].strip()
            spoken = narration.replace("*", "")
            a = td / f"a{i}.mp3"
            bounds = tts_fn(spoken, brand["voice"], a) or []
            d = duration(a)
            pad = 0.35 if i < len(script["scenes"]) - 1 else 1.4
            if sc["type"] == "chat":
                pad = max(pad, 0.6 * len(sc.get("messages", [])) - 0.4)
            sc_dur = d + pad
            words = align_words(narration, bounds, d)
            for w in words:
                w["start"] += t
                w["end"] += t
            if sc.get("query") and sc["type"] in ("photo", "website"):
                sc["image"] = pexels_photo(sc["query"], td / f"p{i}.jpg", used) or ""
                if sc["image"]:
                    keep = html_dir / f"p{i}.jpg"
                    keep.write_bytes((td / f"p{i}.jpg").read_bytes())
                    sc["image"] = keep.name
            sc.update({"start": t, "end": t + sc_dur, "words": words})
            scenes.append(sc)
            # audio de la escena + silencio del relleno
            seg = td / f"s{i}.wav"
            subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(a), "-af", f"apad=pad_dur={pad}", "-ar", "48000", "-ac", "2", str(seg)], check=True)
            audio_parts.append(seg)
            t += sc_dur
        lst = td / "audio.txt"
        lst.write_text("".join(f"file '{p}'\n" for p in audio_parts))
        voice = td / "voice.wav"
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy", str(voice)], check=True)
        logo = ROOT / "assets" / f"logo-{brand.get('key', '')}.png"
        if not logo.exists():
            logo = ROOT / "assets" / "logo.png"
        story = {
            "duration": t, "brand": brand["name"], "handle": brand["handle"], "tagline": brand.get("tagline", ""),
            "accent": brand.get("accent", "#E8113C"), "initial": brand["name"][0],
            "logo": file_uri(logo) if logo.exists() else "", "scenes": scenes,
        }
        try:
            render_html(story, html_dir, td, voice, out)
        finally:
            for f in html_dir.glob("*"):
                f.unlink()
    return out


def caption_text(script: dict) -> str:
    return script["caption"].strip() + "\n\n" + " ".join(script.get("hashtags", []))
