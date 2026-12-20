"""Renueva los tokens largos de Instagram (duran 60 días) y los guarda de nuevo como secretos de GitHub.
Necesita el secreto GH_PAT: token fine-grained con permiso 'Secrets: read and write' sobre este repo."""
import base64
import json
import os
from pathlib import Path

import requests
from nacl import encoding, public

from . import instagram as ig

ROOT = Path(__file__).resolve().parent.parent
REPO = os.environ["GITHUB_REPOSITORY"]
GH = {"Authorization": f"Bearer {os.environ['GH_PAT']}", "Accept": "application/vnd.github+json"}


def set_secret(name, value):
    key = requests.get(f"https://api.github.com/repos/{REPO}/actions/secrets/public-key", headers=GH, timeout=30).json()
    box = public.SealedBox(public.PublicKey(key["key"].encode(), encoding.Base64Encoder()))
    enc = base64.b64encode(box.encrypt(value.encode())).decode()
    r = requests.put(f"https://api.github.com/repos/{REPO}/actions/secrets/{name}", headers=GH, timeout=30,
                     json={"encrypted_value": enc, "key_id": key["key_id"]})
    r.raise_for_status()


def main():
    brands = json.loads((ROOT / "brands.json").read_text())
    failed = []
    for key, b in brands.items():
        tok = os.environ.get(b["ig_token_env"], "").strip()
        if not tok:
            continue
        try:
            res = ig.refresh_token(tok)
            set_secret(b["ig_token_env"], res["access_token"])
            print(f"{key}: renovado, vence en {int(res.get('expires_in', 0)) // 86400} días")
        except Exception as e:
            print(f"{key}: ERROR {e}")
            failed.append(key)
    if failed:
        raise SystemExit(f"Fallaron: {failed}")


if __name__ == "__main__":
    main()
