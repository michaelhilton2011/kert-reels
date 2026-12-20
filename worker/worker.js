// Worker de Cloudflare: recibe el webhook del bot de Telegram de Kert, responde al toque
// y dispara el repo de GitHub (repository_dispatch) para el trabajo pesado.
// Variables/secretos del Worker: TG_TOKEN, OWNER_CHAT_ID, WEBHOOK_SECRET, GH_PAT, GH_REPO (usuario/repo)

async function tg(env, method, params) {
  return fetch(`https://api.telegram.org/bot${env.TG_TOKEN}/${method}`, {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify(params),
  });
}

async function dispatch(env, update) {
  const r = await fetch(`https://api.github.com/repos/${env.GH_REPO}/dispatches`, {
    method: "POST",
    headers: {
      authorization: `Bearer ${env.GH_PAT}`,
      accept: "application/vnd.github+json",
      "user-agent": "kert-reels-worker",
    },
    body: JSON.stringify({ event_type: "tg", client_payload: { update } }),
  });
  return r.ok;
}

const HELP =
  "Cada mañana te mando un reel por cuenta (Team Kert, KertAgents, KertWebs, KertSystems) con botones para aprobar.\n" +
  "• Para pedir cambios toca ✏️ o responde (desliza) al video con lo que quieres.\n" +
  "• /nuevo <cuenta> [idea] crea otro borrador ahora. Cuentas: teamkert, kertagents, kertwebs, kertsystems.";

export default {
  async fetch(req, env) {
    const url = new URL(req.url);
    if (req.method !== "POST" || url.pathname !== "/tg") return new Response("ok");
    if (req.headers.get("x-telegram-bot-api-secret-token") !== env.WEBHOOK_SECRET)
      return new Response("forbidden", { status: 403 });
    const update = await req.json();
    const owner = String(env.OWNER_CHAT_ID || "");

    if (update.callback_query) {
      const cq = update.callback_query;
      if (String(cq.message?.chat?.id) !== owner) {
        await tg(env, "answerCallbackQuery", { callback_query_id: cq.id, text: "No autorizado" });
        return new Response("ok");
      }
      const ok = await dispatch(env, update);
      await tg(env, "answerCallbackQuery", {
        callback_query_id: cq.id,
        text: ok ? "Recibido ⏳" : "No pude avisar a GitHub, intenta de nuevo",
      });
      return new Response("ok");
    }

    const msg = update.message;
    if (!msg) return new Response("ok");
    const chat = String(msg.chat.id);
    const text = (msg.text || "").trim();
    if (chat !== owner) {
      if (text.startsWith("/start") || text.startsWith("/id"))
        await tg(env, "sendMessage", { chat_id: chat, text: `El id de este chat es ${chat}.` });
      return new Response("ok");
    }
    if (text.startsWith("/start") || text.startsWith("/ayuda")) {
      await tg(env, "sendMessage", { chat_id: chat, text: HELP });
      return new Response("ok");
    }
    if (!text) return new Response("ok");
    const ok = await dispatch(env, update);
    if (!ok) await tg(env, "sendMessage", { chat_id: chat, text: "No pude avisar a GitHub, intenta de nuevo." });
    return new Response("ok");
  },
};
