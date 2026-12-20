# Kert Reels

Un reel diario por cuenta (Team Kert, KertAgents, KertWebs, KertSystems). Gemini escribe un guion por escenas,
Edge TTS pone la voz (español neutro, es-MX), Pexels da las fotos y las escenas (chats, web, panel, perfil) se animan
en HTML (`reels/render/template.html`) y se graban cuadro por cuadro con Chrome + FFmpeg.
Logo: pon `assets/logo.png` (o `assets/logo-<cuenta>.png`). Un solo bot de Telegram manda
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
| `PEXELS_API_KEY` | pexels.com/api (gratis), fotos de stock para las escenas |
| `TG_TOKEN` | @BotFather → /newbot |
| `CLOUDFLARE_API_TOKEN` | Cloudflare → API Tokens → plantilla "Edit Cloudflare Workers" |
| `IG_TOKEN_*` (mismos sufijos) | App de Meta → API de Instagram con inicio de sesión con Instagram → Generar token |
| `GH_PAT` | Token fine-grained de GitHub solo para este repo: Contents y Secrets en "Read and write" |

## Activar
En `config.json` cambia `"active": false` a `true`. Mientras esté en `false` no sale el reel diario automático,
pero el bot sí responde (puedes probar con `/nuevo <cuenta>`).

## Ajustes
- Marcas, voz, color y enfoque: `brands.json`.
- Diseño del video: `reels/generate.py`.
- Comandos del bot: `/nuevo <cuenta> [idea]`. Para cambios, responde al video o toca ✏️.
- `config.json`: `owner_chat_id` (tu chat o un grupo; el bot te dice el id con /start o /id), URL del Worker y cuenta de Cloudflare.
- El workflow "Configurar Worker y bot" despliega `worker/` y conecta el bot; corre solo al cambiar esos archivos.
