// Instant replies for the Telegram bot.
// Telegram sends every message here straight away. This replies at once ("Got it!"),
// then asks GitHub to start the video maker for that message.
// Settings (set automatically by the "Set up instant replies" GitHub workflow):
//   TELEGRAM_BOT_TOKEN, WEBHOOK_SECRET, GITHUB_TOKEN, GITHUB_REPO, OWNER_IDS (comma-separated, optional)

const HELP = `🎬 Send me a topic and I'll make a YouTube Shorts video about it.

Example: Why octopuses are so smart

I pick the language, voice, style and length myself. Write the topic in Hindi (or say "in Tamil") for a video in that language.
Under every video:
📤 Publish to Scout / 📤 Publish to Brain (send /youtube once to connect each channel, or add #post)
📥 Download, to save the full-quality file
✏️ Make changes, then tell me what to change, like "make scene 3 funnier", "female voice" or "shorter". You can also just reply to a video.

🧩 Puzzle videos: ask for "a riddle", "a trick question" or "a memory test" (or just "a brain puzzle").

🗓 Daily videos: send a list of ideas and a time, like "daily at 6 pm: 1. Why cats purr 2. How volcanoes work". I make one each day, send it here first, and YouTube posts it at that time. /schedule shows the plan.

📈 Google Trends: /trends shows today's trending searches turned into Brain video ideas, with a button to make one. Daily Brain videos use a trending idea when one fits well, and Brain titles use the words people search for on YouTube.`;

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
  // GitHub sometimes answers 500/502/503 for a few seconds: try again before giving up.
  let r = null;
  for (const wait of [0, 2000, 5000, 10000]) {
    if (wait) await new Promise((ok) => setTimeout(ok, wait));
    try {
      r = await fetch(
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
    } catch (e) {
      r = null;
    }
    if (r && (r.ok || (r.status < 500 && r.status !== 429))) break;
  }
  if ((!r || !r.ok) && chatId) {
    await tg(env, "sendMessage", { chat_id: chatId, text: dispatchProblem(r ? r.status : 0) });
  }
}

function dispatchProblem(status) {
  if (status === 401 || status === 403) {
    return `⚠️ I couldn't start the video maker: GitHub refused the key (answer ${status}). The GitHub token may have expired.`;
  }
  return `⚠️ GitHub (where I make videos) is having a problem right now (answer ${status || "none"}), and it still failed after 4 tries. Nothing is wrong with your request: please send it again in a few minutes.`;
}

// Simple public pages, used as the "homepage" and "privacy policy" links that Google asks for.
const PAGE_STYLE = "font-family:system-ui,sans-serif;max-width:640px;margin:40px auto;padding:0 16px;line-height:1.6";
function page(path) {
  const body = path.startsWith("/privacy")
    ? `<h1>Privacy policy</h1>
<p>This is a private Telegram bot that makes short videos for its owner and, when the owner asks, posts them to the owner's own YouTube channel.</p>
<p><b>What it uses:</b> the messages the owner sends to the bot, and permission to upload videos to the owner's YouTube channel (YouTube Data API).</p>
<p><b>What it keeps:</b> the owner's YouTube sign-in, stored encrypted, and the scripts and pictures of recent videos so they can be changed later. Nothing is sold or shared with anyone else, and no other people's data is collected.</p>
<p><b>Removing access:</b> the owner can remove access at any time at <a href="https://myaccount.google.com/permissions">myaccount.google.com/permissions</a>.</p>
<p>This app's use of information received from Google APIs follows the <a href="https://developers.google.com/terms/api-services-user-data-policy">Google API Services User Data Policy</a>, including the Limited Use requirements.</p>`
    : `<h1>Video bot</h1>
<p>A private Telegram bot that turns a topic into a YouTube Shorts video, and can post it to its owner's YouTube channel.</p>
<p><a href="/privacy">Privacy policy</a></p>`;
  return new Response(`<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Video bot</title></head><body style="${PAGE_STYLE}">${body}</body></html>`,
    { headers: { "content-type": "text/html; charset=utf-8" } });
}

// ---- Free GitHub minutes (K, Dec 15: once a day, not hourly) ----
// While the repo is private, GitHub gives about 2,000 free Actions minutes a month. When they run out,
// GitHub refuses to start the bot ("spending limit"). Public repos run free. So, once a day (00:17 UTC):
//  - private and the bot's last run was refused for minutes -> make the repo public, re-run that request;
//  - public at 00:xx UTC on the 1st (the new month's minutes are back) -> make it private again.
// Needs a GitHub token that may change the repo's settings (ADMIN_GITHUB_TOKEN, else GITHUB_TOKEN).
const OUT_OF_MINUTES = /spending limit|payments have failed|billing/i;

async function gh(env, path, opts = {}) {
  const token = env.ADMIN_GITHUB_TOKEN || env.GITHUB_TOKEN;
  const r = await fetch(`https://api.github.com/repos/${env.GITHUB_REPO}${path}`, {
    ...opts,
    headers: {
      Authorization: `Bearer ${token}`,
      Accept: "application/vnd.github+json",
      "User-Agent": "videobot-instant-replies",
      "X-GitHub-Api-Version": "2022-11-28",
      ...(opts.body ? { "content-type": "application/json" } : {}),
    },
  });
  return r;
}

async function tellOwners(env, text) {
  for (const id of (env.OWNER_IDS || "").split(",").map((s) => s.trim()).filter(Boolean)) {
    await tg(env, "sendMessage", { chat_id: id, text });
  }
}

export async function lastRunOutOfMinutes(env) {
  const runs = await (await gh(env, "/actions/runs?per_page=5&status=completed")).json();
  const run = (runs.workflow_runs || [])[0];
  if (!run || run.conclusion !== "failure") return null;
  const jobs = await (await gh(env, `/actions/runs/${run.id}/jobs`)).json();
  for (const job of jobs.jobs || []) {
    if ((job.steps || []).length) continue; // it started, so it wasn't refused
    const notes = await (await gh(env, `/check-runs/${job.id}/annotations`)).json();
    if ((Array.isArray(notes) ? notes : []).some((n) => OUT_OF_MINUTES.test(n.message || ""))) return run;
  }
  return null;
}

export async function checkMinutes(env, now = new Date()) {
  const repo = await (await gh(env, "")).json();
  if (repo.private === undefined) return "unknown";
  if (repo.private) {
    const run = await lastRunOutOfMinutes(env);
    if (!run) return "private, fine";
    const r = await gh(env, "", { method: "PATCH", body: JSON.stringify({ private: false }) });
    if (!r.ok) {
      console.log(`Could not make the repo public: ${r.status} ${await r.text()}`);
      return "out of minutes, could not switch";
    }
    await gh(env, `/actions/runs/${run.id}/rerun`, { method: "POST" });
    await tellOwners(env, "⚠️ This month's free GitHub minutes ran out, so I made the videobot repo public " +
      "(public repos run free). I'm finishing your last request now. It goes private again on the 1st.");
    return "made public";
  }
  if (now.getUTCDate() === 1 && now.getUTCHours() === 0) {
    const r = await gh(env, "", { method: "PATCH", body: JSON.stringify({ private: true }) });
    if (!r.ok) {
      console.log(`Could not make the repo private: ${r.status} ${await r.text()}`);
      return "could not make private";
    }
    await tellOwners(env, "🔒 New month: the free GitHub minutes are back, so I made the videobot repo private again.");
    return "made private";
  }
  return "public";
}

// Same words the video maker treats as a trends request (TRENDS_RE in telegram_bot.py).
const TRENDS = new RegExp(
  "^\\s*/trends?\\b|\\btrending\\b.*\\b(videos?|topics?|ideas?|brain)\\b|" +
  "\\b(google )?trends?\\b.*\\b(ideas?|topics?|today)\\b|" +
  "^\\s*(show( me)?\\s+|check\\s+|any\\s+)?(google\\s+)?tre[nm]d\\w{0,2}" +
  "(\\s+(for\\s+)?(today|now|please|pls))?\\s*[.!?]*\\s*$", "i");

export default {
  async fetch(request, env, ctx) {
    if (request.method !== "POST") return page(new URL(request.url).pathname);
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
      if (data === "no") {
        await tg(env, "answerCallbackQuery", { callback_query_id: cb.id });
        await tg(env, "sendMessage", { chat_id: chatId, text: "OK! Send me a topic whenever you like." });
        return new Response("ok");
      }
      const ch = data.includes(":") ? data.split(":")[1] : "scout";
      const name = ch.charAt(0).toUpperCase() + ch.slice(1);
      const text = (data === "yt" || data.startsWith("yt:")) ? `📤 Posting to your ${name} channel… about a minute.`
        : data.startsWith("yc:") ? `🔑 Getting the sign-in code for your ${name} channel…`
        : data === "dl" ? "📥 Sending the file… about a minute."
        : data === "mk" ? "🎬 Making it now… about 5 minutes."
        : data === "q" ? "📅 Saving it for later…" : "OK";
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
    const stop = /^\s*(stop|stop it|cancel|cancel it|no|nope|wait|never ?mind|don'?t|abort|halt)\W*$/i;
    if (stop.test(text)) {
      reply = "🛑 Stopping…";
    } else if (videoIdOf(msg.reply_to_message) && !text.startsWith("/")) {
      reply = "✏️ Got it! Changing your video. It'll be here in about 3 to 5 minutes.";
    } else if (TRENDS.test(text)) {
      // Say what it's doing, not a plain "Got it" (K, Dec 20).
      reply = "📈 Checking today's Google trends for Brain video ideas… about 2 minutes.";
    } else if (text.startsWith("/youtube")) {
      reply = "🔑 One moment…";
    } else if (text.startsWith("/")) {
      reply = "👀 One moment…";
    } else {
      // "no", "stop", "wait" and "cancel" go to the video maker: they may stop a video that is being made.
      const small = /^(ok|okay|k|thanks|thank you|thx|hi|hello|hey|tapped|taped|done|yes|cool|nice|great|good|hmm+|lol|test)[\s!.?]*$/i;
      if (small.test(text)) {
        // Small talk, not a video topic: answer here, don't start the video maker.
        await tg(env, "sendMessage", {
          chat_id: chatId,
          text: "👋 I'm here! Send me a topic (a few words, like \"why octopuses are smart\") and I'll make a video. " +
            "Send /videos to see your recent ones, or use the buttons under a video.",
        });
        return new Response("ok");
      }
      reply = "👍 Got it! One moment…";
    }
    await tg(env, "sendMessage", { chat_id: chatId, text: reply });
    ctx.waitUntil(startVideoMaker(env, update, chatId));
    return new Response("ok");
  },
  async scheduled(event, env, ctx) {
    ctx.waitUntil(checkMinutes(env).then((what) => console.log(`Minutes check: ${what}`)));
  },
};
