# Kert Reels

Un reel diario por cuenta (Team Kert, KertAgents, KertWebs, KertSystems). Gemini escribe el guion,
Edge TTS pone la voz (español neutro, es-MX) y FFmpeg arma el video. Un solo bot de Telegram manda
el borrador de cada cuenta con botones: ✅ Publicar, ✏️ Pedir cambios, 🔁 Otro tema, ⏭️ Saltar hoy.
**Nada se publica en Instagram sin tocar ✅.**

## Cómo corre (gratis)
- GitHub Actions (repo público): a las 7:00 AM (El Salvador) genera un borrador por cuenta.
- El bot apunta a un Worker de Cloudflare (`worker/`), que responde al instante y dispara GitHub
  (repository_dispatch) para rehacer o publicar.
- Al aprobar, el video se sube un momento a la rama `media` (GitHub Pages) para que Instagram lo
  descargue, se publica y se borra.
- `refresh-tokens.yml` renueva los tokens de Instagram los días 1 y 15.

## Secretos del repo
| Secreto | De dónde sale |
|---|---|
| `GEMINI_API_KEY` | aistudio.google.com/apikey |
| `OWNER_CHAT_ID` | El bot te lo dice al mandarle /start |
| `TG_TOKEN` | @BotFather → /newbot |
| `WEBHOOK_SECRET` | Texto aleatorio, el mismo en el Worker |
| `IG_TOKEN_*` (mismos sufijos) | App de Meta → API de Instagram con inicio de sesión con Instagram → Generar token |
| `GH_PAT` | Token fine-grained de GitHub con "Secrets: read and write" en este repo |

## Ajustes
- Marcas, voz, color y enfoque: `brands.json`.
- Diseño del video: `reels/generate.py`.
- Comandos del bot: `/nuevo <cuenta> [idea]`. Para cambios, responde al video o toca ✏️.
- `OWNER_CHAT_ID` puede ser tu chat privado o un grupo (el bot te dice el id con /id).
