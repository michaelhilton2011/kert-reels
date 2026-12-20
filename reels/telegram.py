"""Cliente mínimo de la API de bots de Telegram."""
import json
from pathlib import Path

import requests


class Bot:
    def __init__(self, token: str):
        self.token = token
        self.base = f"https://api.telegram.org/bot{token}"
        self.offset = None

    def call(self, method: str, timeout: int = 60, files=None, **params):
        data = {k: (json.dumps(v) if isinstance(v, (dict, list)) else v) for k, v in params.items() if v is not None}
        r = requests.post(f"{self.base}/{method}", data=data, files=files, timeout=timeout)
        body = r.json()
        if not body.get("ok"):
            raise RuntimeError(f"Telegram {method} falló: {body.get('description')}")
        return body["result"]

    def send_text(self, chat_id, text, **kw):
        return self.call("sendMessage", chat_id=chat_id, text=text, **kw)

    def send_video(self, chat_id, path: Path, caption: str, buttons):
        with open(path, "rb") as f:
            return self.call(
                "sendVideo", timeout=300, files={"video": f}, chat_id=chat_id,
                caption=caption[:1024], supports_streaming="true",
                reply_markup={"inline_keyboard": buttons},
            )

    def updates(self, wait: int = 25):
        params = {"timeout": wait, "allowed_updates": json.dumps(["message", "callback_query"])}
        if self.offset is not None:
            params["offset"] = self.offset
        r = requests.post(f"{self.base}/getUpdates", data=params, timeout=wait + 15)
        body = r.json()
        if not body.get("ok"):
            raise RuntimeError(f"Telegram getUpdates falló: {body.get('description')}")
        res = body["result"]
        if res:
            self.offset = res[-1]["update_id"] + 1
        return res

    def answer(self, callback_id, text=""):
        try:
            self.call("answerCallbackQuery", callback_query_id=callback_id, text=text)
        except Exception:
            pass

    def clear_buttons(self, chat_id, message_id):
        try:
            self.call("editMessageReplyMarkup", chat_id=chat_id, message_id=message_id,
                      reply_markup={"inline_keyboard": []})
        except Exception:
            pass

    def download(self, file_id: str, out: Path):
        info = self.call("getFile", file_id=file_id)
        r = requests.get(f"https://api.telegram.org/file/bot{self.token}/{info['file_path']}", timeout=300)
        r.raise_for_status()
        out.write_bytes(r.content)
        return out


def review_buttons(brand_key: str):
    return [
        [{"text": "✅ Publicar", "callback_data": f"ok:{brand_key}"},
         {"text": "✏️ Pedir cambios", "callback_data": f"edit:{brand_key}"}],
        [{"text": "🔁 Otro tema", "callback_data": f"new:{brand_key}"},
         {"text": "⏭️ Saltar hoy", "callback_data": f"skip:{brand_key}"}],
    ]
