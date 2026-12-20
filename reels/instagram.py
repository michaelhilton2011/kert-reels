"""Publicación de reels con la API de Instagram con inicio de sesión con Instagram (graph.instagram.com)."""
import os
import time

import requests

API = f"https://graph.instagram.com/{os.environ.get('IG_API_VERSION', 'v27.0')}"


def _check(r):
    try:
        body = r.json()
    except Exception:
        r.raise_for_status()
        raise
    if r.status_code >= 400 or "error" in body:
        raise RuntimeError(f"Instagram: {body.get('error', body)}")
    return body


def whoami(token: str) -> dict:
    return _check(requests.get(f"{API}/me", params={"fields": "user_id,username", "access_token": token}, timeout=30))


def publish_reel(token: str, video_url: str, caption: str, log=print) -> str:
    me = whoami(token)
    ig_id = me["user_id"]
    log(f"Creando contenedor para @{me.get('username')}")
    c = _check(requests.post(f"{API}/{ig_id}/media", data={
        "media_type": "REELS", "video_url": video_url, "caption": caption,
        "share_to_feed": "true", "access_token": token,
    }, timeout=60))
    cid = c["id"]
    for _ in range(30):  # hasta ~10 min
        time.sleep(20)
        st = _check(requests.get(f"{API}/{cid}", params={"fields": "status_code,status", "access_token": token}, timeout=30))
        code = st.get("status_code")
        log(f"Estado del contenedor: {code}")
        if code == "FINISHED":
            break
        if code in ("ERROR", "EXPIRED"):
            raise RuntimeError(f"Instagram rechazó el video: {st}")
    else:
        raise RuntimeError("Instagram tardó demasiado procesando el video")
    p = _check(requests.post(f"{API}/{ig_id}/media_publish", data={"creation_id": cid, "access_token": token}, timeout=60))
    media = _check(requests.get(f"{API}/{p['id']}", params={"fields": "permalink", "access_token": token}, timeout=30))
    return media.get("permalink", p["id"])


def refresh_token(token: str) -> dict:
    return _check(requests.get(f"https://graph.instagram.com/refresh_access_token",
                               params={"grant_type": "ig_refresh_token", "access_token": token}, timeout=30))
