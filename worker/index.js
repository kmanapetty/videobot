// Instant replies for the Telegram bot.
// Telegram sends every message here straight away. This replies at once ("Got it!"),
// then asks GitHub to start the video maker for that message.
// Settings (set automatically by the "Set up instant replies" GitHub workflow):
//   TELEGRAM_BOT_TOKEN, WEBHOOK_SECRET, GITHUB_TOKEN, GITHUB_REPO, OWNER_IDS (comma-separated, optional)

const HELP = `🎬 Send me a topic and I'll make a YouTube Shorts video about it.

Example: Why octopuses are so smart

I pick the language, voice, style and length myself. Write the topic in Hindi (or say "in Tamil") for a video in that language.
Under every video:
📤 Post to YouTube (send /youtube once to connect your channel, or add #post)
📥 Download, to save the full-quality file
✏️ Make changes, then tell me what to change, like "make scene 3 funnier", "female voice" or "shorter". You can also just reply to a video.`;

const CHANGE_QUESTION = (vid) =>
  "✏️ What should I change? Reply to this message, for example:\n" +
  "• make scene 3 funnier\n• use a female voice\n• make it shorter\n• change the ending\n" +
  `(video ${vid})`;

// Which saved video a message belongs to: from its buttons, or from the "What should I change?" question.
function videoIdOf(message) {
  if (!message) return null;
  const m = JSON.stringify(message.reply_markup || {}).match(/"edit:([0-9a-z]+)"/) ||
    (message.text || "").match(/\(video ([0-9a-z]+)\)/);
  return m ? m[1] : null;
}

async function tg(env, method, body) {
  return fetch(`https://api.telegram.org/bot${env.TELEGRAM_BOT_TOKEN}/${method}`, {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify(body),
  });
}

async function startVideoMaker(env, update, chatId) {
  const r = await fetch(
    `https://api.github.com/repos/${env.GITHUB_REPO}/actions/workflows/telegram-bot.yml/dispatches`,
    {
      method: "POST",
      headers: {
        Authorization: `Bearer ${env.GITHUB_TOKEN}`,
        Accept: "application/vnd.github+json",
        "User-Agent": "videobot-instant-replies",
        "X-GitHub-Api-Version": "2022-11-28",
      },
      body: JSON.stringify({ ref: "main", inputs: { update: JSON.stringify(update) } }),
    },
  );
  if (!r.ok && chatId) {
    await tg(env, "sendMessage", {
      chat_id: chatId,
      text: `⚠️ I couldn't start the video maker (GitHub answered ${r.status}). The GitHub token may have expired.`,
    });
  }
}

export default {
  async fetch(request, env, ctx) {
    if (request.method !== "POST") return new Response("Video bot helper is running.");
    if (request.headers.get("X-Telegram-Bot-Api-Secret-Token") !== env.WEBHOOK_SECRET) {
      return new Response("forbidden", { status: 403 });
    }
    const update = await request.json();
    const cb = update.callback_query;
    const msg = update.message || (cb && cb.message);
    const from = (cb || update.message || {}).from || {};
    const chatId = msg && msg.chat && msg.chat.id;
    if (!chatId || !from.id) return new Response("ok");

    const owners = (env.OWNER_IDS || "").split(",").map((s) => s.trim()).filter(Boolean);
    if (owners.length && !owners.includes(String(from.id))) {
      if (cb) await tg(env, "answerCallbackQuery", { callback_query_id: cb.id, text: "This is a private bot." });
      else await tg(env, "sendMessage", { chat_id: chatId, text: "Sorry, this is a private bot." });
      return new Response("ok");
    }

    if (cb) {
      const data = cb.data || "";
      if (data.startsWith("edit:")) {
        // Ask what to change straight away. The video maker starts when they reply.
        await tg(env, "answerCallbackQuery", { callback_query_id: cb.id });
        await tg(env, "sendMessage", {
          chat_id: chatId,
          text: CHANGE_QUESTION(data.slice(5)),
          reply_markup: { force_reply: true, input_field_placeholder: "What should I change?" },
        });
        return new Response("ok");
      }
      const text = data === "yt" ? "📤 Posting to YouTube… about a minute."
        : data === "dl" ? "📥 Sending the file… about a minute." : "OK";
      await tg(env, "answerCallbackQuery", { callback_query_id: cb.id, text });
      ctx.waitUntil(startVideoMaker(env, update, chatId));
      return new Response("ok");
    }

    const text = (msg.text || msg.caption || "").trim();
    if (!text || text.startsWith("/start") || text.startsWith("/help")) {
      await tg(env, "sendMessage", { chat_id: chatId, text: HELP });
      // Let the video maker see the first message too, so the bot learns who its owner is.
      if (!owners.length) ctx.waitUntil(startVideoMaker(env, update, chatId));
      return new Response("ok");
    }
    let reply;
    if (videoIdOf(msg.reply_to_message) && !text.startsWith("/")) {
      reply = "✏️ Got it! Changing your video. It'll be here in about 3 to 5 minutes.";
    } else if (text.startsWith("/youtube")) {
      reply = "🔑 One moment, I'm getting your YouTube sign-in code…";
    } else {
      const topic = text.replace(/#\w+/g, "").replace(/\s+/g, " ").trim();
      reply = `👍 Got it! Making your video about "${topic.slice(0, 120)}". It'll be here in about 5 minutes.`;
    }
    await tg(env, "sendMessage", { chat_id: chatId, text: reply });
    ctx.waitUntil(startVideoMaker(env, update, chatId));
    return new Response("ok");
  },
};
