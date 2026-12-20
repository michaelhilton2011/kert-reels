"""Orquestador de reels.

  python -m reels.run daily --brand kertagents      # genera el borrador del día y lo manda al bot
  python -m reels.run event --brand kertagents      # procesa un evento de Telegram (JSON en $TG_UPDATE)

Los botones de Telegram llegan a un Worker de Cloudflare, que dispara este repo con
repository_dispatch. Nada se publica en Instagram sin que el dueño toque ✅ Publicar.
"""
import argparse
import json
import os
import secrets
import subprocess
import tempfile
import time
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import requests

from . import generate as gen
from . import instagram as ig
from .telegram import Bot, review_buttons

ROOT = Path(__file__).resolve().parent.parent
STATE_DIR = ROOT / "state"
OUT = ROOT / "out"
TZ = ZoneInfo(os.environ.get("TZ_NAME", "America/El_Salvador"))
CONFIG = json.loads((ROOT / "config.json").read_text())
OWNER = (os.environ.get("OWNER_CHAT_ID") or CONFIG.get("owner_chat_id") or "").strip()
MEDIA_REPO = os.environ.get("MEDIA_REPO", "").strip()  # repo público con GitHub Pages (usuario/repo)
MEDIA_BRANCH = os.environ.get("MEDIA_BRANCH", "media")
GH_PAT = os.environ.get("GH_PAT", "").strip()
IN_CI = os.environ.get("GITHUB_ACTIONS") == "true"
BOT = Bot(os.environ.get("TG_TOKEN", "").strip())  # un solo bot para las 4 cuentas


def log(*a):
    print(datetime.now(TZ).strftime("%H:%M:%S"), *a, flush=True)


def today():
    return datetime.now(TZ).strftime("%Y-%m-%d")


def git(*args, cwd=ROOT, check=True):
    r = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True)
    if check and r.returncode:
        raise RuntimeError(f"git {args[0]} falló: {r.stderr.strip()[-500:]}")
    return r


def caption_preview(b, script):
    return f"🎬 {b['name']} · {script.get('topic', '')}\n\n{gen.caption_text(script)}"


class Brand:
    def __init__(self, key: str, cfg: dict):
        self.key, self.b = key, cfg
        self.path = STATE_DIR / f"{key}.json"
        self.st = json.loads(self.path.read_text()) if self.path.exists() else {}
        self.bot = BOT

    def save(self, msg):
        STATE_DIR.mkdir(exist_ok=True)
        self.path.write_text(json.dumps(self.st, ensure_ascii=False, indent=2))
        if not IN_CI:
            return
        git("add", str(self.path))
        if git("diff", "--cached", "--quiet", check=False).returncode == 0:
            return
        git("commit", "-m", f"{self.key}: {msg}")
        for _ in range(5):
            if git("push", check=False).returncode == 0:
                return
            git("pull", "--rebase", check=False)
        log("⚠️ no se pudo guardar el estado en git")

    def say(self, text, **kw):
        return self.bot.send_text(OWNER, f"[{self.b['name']}] {text}", **kw)

    # ---------- generación ----------
    def produce(self, feedback=None, fresh=False):
        st = self.st
        previous = None if fresh else st.get("script")
        self.say("⏳ Preparando el reel…" if not feedback or fresh else f"⏳ Rehaciendo con tus cambios: “{feedback}”")
        script = gen.write_script(self.b, st.get("topics", []), feedback=feedback, previous=previous if feedback else None)
        OUT.mkdir(exist_ok=True)
        path = OUT / f"{self.key}-{today()}.mp4"
        gen.build_video(self.b, script, path, seed=secrets.randbelow(10_000))
        if st.get("message_id") and st.get("status") in ("pending", "awaiting_feedback"):
            self.bot.clear_buttons(OWNER, st["message_id"])
        msg = self.bot.send_video(OWNER, path, caption_preview(self.b, script), review_buttons(self.key))
        st.update({
            "date": today(), "status": "pending", "script": script,
            "file_id": msg["video"]["file_id"], "message_id": msg["message_id"],
        })
        self.save("nuevo borrador")
        log(f"[{self.key}] borrador enviado: {script.get('topic')}")

    # ---------- publicación ----------
    def host_video(self) -> tuple[str, Path]:
        """Sube el video a la rama de medios (GitHub Pages) para que Instagram lo descargue.
        Se empuja con GH_PAT (no con GITHUB_TOKEN) para que GitHub Pages sí se reconstruya."""
        if not (MEDIA_REPO and GH_PAT):
            raise RuntimeError("Faltan MEDIA_REPO o GH_PAT para alojar el video")
        work = Path(tempfile.mkdtemp())
        remote = f"https://x-access-token:{GH_PAT}@github.com/{MEDIA_REPO}.git"
        git("clone", "--depth", "1", "--branch", MEDIA_BRANCH, remote, str(work), cwd=ROOT)
        for k in ("user.name", "user.email"):
            git("config", k, "kert-reels-bot" if k == "user.name" else "kert-reels-bot@users.noreply.github.com", cwd=work)
        name = f"{self.key}-{secrets.token_urlsafe(12)}.mp4"
        self.bot.download(self.st["file_id"], work / name)
        git("add", name, cwd=work)
        git("commit", "-m", f"subir {name}", cwd=work)
        git("push", cwd=work)
        owner, repo = MEDIA_REPO.split("/")
        url = f"https://{owner.lower()}.github.io/{repo}/{name}"
        log(f"[{self.key}] esperando a que GitHub Pages sirva el video")
        for _ in range(40):
            time.sleep(15)
            try:
                if requests.head(url, timeout=20, allow_redirects=True).status_code == 200:
                    return url, work / name
            except requests.RequestException:
                pass
        raise RuntimeError("GitHub Pages no sirvió el video a tiempo")

    def unhost(self, path: Path):
        work = path.parent
        try:
            git("pull", "--rebase", cwd=work, check=False)
            git("rm", "-q", path.name, cwd=work)
            git("commit", "-m", f"borrar {path.name}", cwd=work)
            git("push", cwd=work)
        except Exception as e:
            log("no se pudo borrar el video temporal:", e)

    def publish(self):
        st = self.st
        token = os.environ.get(self.b["ig_token_env"], "").strip()
        if not token:
            self.say(f"⚠️ Falta el token de Instagram ({self.b['ig_token_env']}). El borrador sigue abierto.")
            return
        self.bot.clear_buttons(OWNER, st["message_id"])
        st["status"] = "publishing"
        self.save("publicando")
        self.say("🚀 Publicando en Instagram… (tarda unos minutos)")
        try:
            url, path = self.host_video()
            try:
                link = ig.publish_reel(token, url, gen.caption_text(st["script"]), log=log)
            finally:
                self.unhost(path)
        except Exception:
            st["status"] = "pending"
            self.save("falló publicación")
            self.bot.call("editMessageReplyMarkup", chat_id=OWNER, message_id=st["message_id"],
                          reply_markup={"inline_keyboard": review_buttons(self.key)})
            raise
        st["status"] = "published"
        st["permalink"] = link
        st["topics"] = (st.get("topics", []) + [st["script"].get("topic", "")])[-40:]
        self.save("publicado")
        self.say(f"✅ Publicado: {link}")
        log(f"[{self.key}] publicado {link}")

    # ---------- eventos de Telegram ----------
    def handle(self, upd: dict):
        st = self.st
        if "callback_query" in upd:
            cq = upd["callback_query"]
            if str(cq["message"]["chat"]["id"]) != OWNER:
                return
            action, _, bkey = cq.get("data", "").partition(":")
            if bkey != self.key or cq["message"]["message_id"] != st.get("message_id"):
                return self.say("Ese botón es de un borrador viejo. Usa el último video.")
            if st.get("status") not in ("pending", "awaiting_feedback"):
                return self.say("Ese borrador ya se cerró.")
            if action == "ok":
                return self.publish()
            if action == "edit":
                st["status"] = "awaiting_feedback"
                m = self.say("✏️ ¿Qué quieres cambiar? Respóndeme a este mensaje (tema, tono, frases, lo que sea).",
                             reply_markup={"force_reply": True, "selective": True})
                st["prompt_ids"] = (st.get("prompt_ids", []) + [m["message_id"]])[-5:]
                return self.save("id del mensaje de cambios")
            if action == "new":
                return self.produce(fresh=True, feedback="Haz un reel sobre un tema totalmente diferente al anterior.")
            if action == "skip":
                self.bot.clear_buttons(OWNER, st["message_id"])
                st["status"] = "skipped"
                self.save("saltado")
                return self.say("⏭️ Listo, hoy no se publica nada en esta cuenta.")
            return
        msg = upd.get("message") or {}
        if str(msg.get("chat", {}).get("id", "")) != OWNER:
            return
        text = (msg.get("text") or "").strip()
        if text.startswith("/nuevo"):
            parts = text.split(None, 2)
            return self.produce(fresh=True, feedback=parts[2] if len(parts) > 2 else None)
        if text and not text.startswith("/") and st.get("status") in ("pending", "awaiting_feedback"):
            return self.produce(feedback=text)
        if text and not text.startswith("/"):
            self.say("Este borrador ya se cerró. Usa /nuevo <cuenta> [idea] para crear otro.")


def load_brands():
    return json.loads((ROOT / "brands.json").read_text())


def resolve_brand(upd: dict, brands: dict) -> str | None:
    """Con un solo bot hay que saber de qué cuenta habla cada evento."""
    if "callback_query" in upd:
        return upd["callback_query"].get("data", "").partition(":")[2] or None
    msg = upd.get("message") or {}
    text = (msg.get("text") or "").strip()
    if text.startswith("/nuevo"):
        parts = text.split()
        return parts[1].lower() if len(parts) > 1 and parts[1].lower() in brands else None
    states = {k: (json.loads((STATE_DIR / f"{k}.json").read_text()) if (STATE_DIR / f"{k}.json").exists() else {})
              for k in brands}
    reply = (msg.get("reply_to_message") or {}).get("message_id")
    if reply:
        for k, st in states.items():
            if st.get("message_id") == reply or reply in st.get("prompt_ids", []):
                return k
    waiting = [k for k, st in states.items() if st.get("status") == "awaiting_feedback"]
    if len(waiting) == 1:
        return waiting[0]
    pending = [k for k, st in states.items() if st.get("status") in ("pending", "awaiting_feedback")]
    if len(pending) == 1:
        return pending[0]
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=["daily", "event"])
    ap.add_argument("--brand", default="")
    args = ap.parse_args()
    if not OWNER or not BOT.token:
        raise SystemExit("Faltan los secretos OWNER_CHAT_ID o TG_TOKEN")
    brands = load_brands()
    if args.mode == "daily":
        if os.environ.get("GITHUB_EVENT_NAME") == "schedule" and not CONFIG.get("active"):
            log("Reels diarios en pausa (config.json: active=false)")
            return
        br = Brand(args.brand, brands[args.brand])
        if br.st.get("date") == today() and br.st.get("status") != "skipped":
            log("Ya hay reel de hoy para esta marca")
            return
        try:
            br.produce(fresh=True)
        except Exception as e:
            br.say(f"❌ No pude generar el reel de hoy: {e}"[:3500])
            raise
        return
    upd = json.loads(os.environ["TG_UPDATE"])
    key = resolve_brand(upd, brands)
    if not key:
        names = ", ".join(brands)
        BOT.send_text(OWNER, "¿Para qué cuenta es? Responde (deslizando) al video de esa cuenta, "
                             f"o usa /nuevo <cuenta> [idea]. Cuentas: {names}")
        return
    br = Brand(key, brands[key])
    try:
        br.handle(upd)
    except Exception as e:
        br.say(f"❌ Algo falló: {e}"[:3500])
        raise


if __name__ == "__main__":
    main()
