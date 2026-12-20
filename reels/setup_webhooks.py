"""Apunta el bot de Telegram al Worker de Cloudflare. Correr una vez (workflow 'Configurar bot')."""
import json
import os

import requests

tok = os.environ["TG_TOKEN"].strip()
api = f"https://api.telegram.org/bot{tok}"
url = os.environ["WORKER_URL"].rstrip("/") + "/tg"
print(requests.post(f"{api}/setWebhook", timeout=30, data={
    "url": url, "secret_token": os.environ["WEBHOOK_SECRET"],
    "allowed_updates": json.dumps(["message", "callback_query"]), "drop_pending_updates": "true",
}).json())
print(requests.post(f"{api}/setMyCommands", timeout=30, data={"commands": json.dumps([
    {"command": "nuevo", "description": "Otro reel ahora: /nuevo <cuenta> [idea]"},
    {"command": "ayuda", "description": "Cómo funciono"},
])}).json())
print(requests.get(f"{api}/getWebhookInfo", timeout=30).json())
