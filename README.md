---
title: Video Bot
emoji: 🎬
colorFrom: yellow
colorTo: red
sdk: gradio
sdk_version: 6.33.0
python_version: "3.11"
app_file: app.py
pinned: false
---

# 🎬 Video Bot

Type a topic and get a vertical (9:16) video ready for YouTube Shorts: a script with a strong hook, AI pictures with gentle camera motion, an AI voiceover (English, Hindi, Malayalam, Tamil or Telugu) and word-by-word captions.

*(The block of settings at the very top of this file is for Hugging Face Spaces. Leave it there.)*

## Easiest way: the Telegram bot 📱

Message a topic to your own Telegram bot and it sends the finished video back. Nothing to install, and it's free: GitHub runs it for you.

**Set it up once**
1. In Telegram, open **@BotFather**, send `/newbot`, pick any name and a username ending in `bot`. Copy the token it gives you.
2. On GitHub, open this repo's **Settings → Secrets and variables → Actions** and add these with **New repository secret**:
   - `TELEGRAM_BOT_TOKEN`: the token from BotFather
   - `CLAUDE_CODE_OAUTH_TOKEN`: lets Claude write the scripts with your Claude subscription (see below)
   - `GEMINI_API_KEY`: your free Gemini key, used as a backup (see Step 1 below)
   - `HF_TOKEN`: optional, for better pictures
3. Message your bot straight away. The first person to message it becomes its owner, and it ignores everyone else.

**Using it**
- Send a topic, for example `Why octopuses are so smart`. The bot picks the language, voice, picture style and length itself.
- Write the topic in Hindi, Tamil, Telugu or Malayalam (or say "in Hindi") and the video will be in that language.
- Each video comes with a YouTube title, description and hashtags, and buttons to publish it to YouTube.
- Under each video there are buttons: **📤 Publish to Scout** and **📤 Publish to Brain** (your two YouTube channels), **📥 Download** (sends the full-quality file) and **✏️ Make changes**. Tap Make changes (or just reply to the video) and say what to change, like "make scene 3 funnier", "use a female voice" or "make it shorter". The bot changes only that and keeps the other pictures, so you get the new version in a few minutes. It keeps the last 40 videos for changes, in a release called "video-projects" in this repository (you can ignore it).
- Want to choose yourself? Tags still work: `#hindi #malayalam #tamil #telugu #english`, `#female #male`, `#cartoon #anime #minimal #whiteboard #3d`, a length from `#30s` to `#60s`, and `#post` to post to YouTube straight away (Scout and Guide topics go to the Scout channel, everything else to Brain).

**Claude writes the scripts (uses your Claude Pro or Max subscription, no extra cost)**
1. On your computer, install Claude Code once: <https://code.claude.com/docs/en/setup> (or skip if you have it).
2. Open a terminal and run `claude setup-token`. Approve in the browser that opens.
3. Copy the long token it prints (it lasts one year).
4. Add it as the GitHub secret `CLAUDE_CODE_OAUTH_TOKEN`.

Each video uses a little of your subscription's usage limit, the same as chatting with Claude. If Claude isn't set up, is busy, or you've hit your limit, the free Gemini writer is used instead.

**Sharper pictures (free, recommended, 3 minutes)**
Without this, pictures come from a free backup service and look blurry.
1. Make a free account at <https://dash.cloudflare.com/sign-up>.
2. Open <https://dash.cloudflare.com/?to=/:account/ai/workers-ai>, click **Use REST API**, then **Create a Workers AI API Token**. Copy the token and the **Account ID** shown on that page.
3. Add two GitHub secrets: `CLOUDFLARE_API_TOKEN` and `CLOUDFLARE_ACCOUNT_ID`.

The free allowance is about 150 pictures a day (roughly 8 videos). It comes back about a day after it runs out; videos you ask for in the meantime can be saved and made automatically as soon as it's back.

**Instant replies (free, recommended, about 5 minutes)**
Without this, the bot only checks for messages every 30 minutes. With it, it answers straight away and the video follows in about 5 minutes.
1. Cloudflare token: open <https://dash.cloudflare.com/profile/api-tokens>, click **Create Token**, pick the **Edit Cloudflare Workers** template, then **Continue to summary** and **Create Token**. Add it as the GitHub secret `CLOUDFLARE_WORKERS_TOKEN`.
2. GitHub token: open <https://github.com/settings/personal-access-tokens/new>. Name it `videobot`, set **Expiration** to 1 year, choose **Only select repositories** → `videobot`, and under **Repository permissions** set **Actions** to **Read and write**. Click **Generate token**, and add it as the GitHub secret `BOT_GITHUB_TOKEN`.
3. Open the **Actions** tab, choose **Set up instant replies**, and click **Run workflow**. The bot messages you when it's done.

This puts a tiny free helper on your Cloudflare account. It answers you instantly and starts the video maker on GitHub. To go back to checking every 30 minutes, run the same workflow with **off**.

**Post to YouTube (one time, about 10 minutes)**
1. Open <https://console.cloud.google.com/projectcreate>, name the project `videobot` and click **Create**.
2. Open <https://console.cloud.google.com/apis/library/youtube.googleapis.com> and click **Enable**.
3. Open <https://console.cloud.google.com/auth/overview> and click **Get started**. Enter an app name (`videobot`) and your email, choose **External**, and finish.
4. Click **Branding**. For **Application home page**, enter your instant-replies helper address (it looks like `https://videobot-telegram.<something>.workers.dev`, and it's shown in the "Set up instant replies" run). For **Privacy policy link**, enter the same address with `/privacy` at the end. Save. Then click **Audience**, then **Publish app**, and confirm. (This keeps you signed in. Otherwise Google signs you out every 7 days, and the bot will ask you to sign in again when you next post.)
5. Click **Clients**, then **Create client**. Choose **TVs and Limited Input devices**, click **Create**, and copy the **Client ID** and **Client secret**.
6. Add two GitHub secrets: `YOUTUBE_CLIENT_ID` and `YOUTUBE_CLIENT_SECRET`.
7. In Telegram, send `/youtube` to your bot, tap **Scout channel** or **Brain channel**, and follow its steps. When Google asks you to choose an account, pick that channel (both channels can be on the same email). When Google says the app isn't verified, click **Advanced**, then **Go to videobot**. That's expected, because it's your own app. Do this once for each channel; the bot tells you which YouTube channel it connected.

Videos are posted as public Shorts and marked as AI-made. YouTube allows about 100 uploads a day this way.
To post them as unlisted or private, add a secret `YOUTUBE_PRIVACY` set to `unlisted` or `private`.

**One Scout Short a day (29 December to 11 January)**

For these two weeks the Scout channel gets one Short a day instead of two, to see if that brings the views back: Morse code on Wednesdays and Saturdays, Scout & Guide history on the other days. From 12 January both are daily again by themselves. The dates are at `TRIAL` in `videobot/schedule.py`.

**Daily videos from an idea list**
Send the bot a list of ideas and a time, for example:

    Daily videos at 6 pm:
    1. Why cats purr
    2. How volcanoes work
    3. The story of chess

Every day, about 2 hours before that time, the bot makes the next idea, sends it to you so you can watch it, and uploads it to YouTube set to go live at your time (India time). Scout and Guide ideas go to the Scout channel, the rest to the Brain channel. You can ask for up to 3 a day ("at 9 am and 6 pm"). Send more ideas anytime and they're added to the list. You can also say "change the time to 8 pm", "pause daily videos", "start daily videos again" or "delete the idea list". `/schedule` shows what's coming. Instant videos keep working as usual alongside.

**Morse code Shorts (Scout channel)**

Brain videos you publish go live at 7:30 PM India time, whenever you tap "Publish to Brain". Only one goes live a day: if that day already has one, it moves to the next free day (the same for Morse code Shorts at 7 PM).

The bot posts one Morse code Short every day at 7 PM India time (also when you tap "Publish to Scout" early) into the "Learn Morse Code" playlist, in the order of the list in `videobot/knowledge/morse_series.txt` (add lines at the end for more). Each one is made the evening before and sent to you on Telegram by 8 PM. To change it, tap "Make changes": the changed video is the one that goes live. The dots and dashes on screen and the beeps are made by the bot's own code from the official Morse table, so they are always right. `/morse` shows what's coming; "pause Morse" and "resume Morse" stop and restart the Shorts; `/morse now` makes the next one straight away.

**Scout & Guide history Shorts (Scout channel)**

The bot posts one Scout & Guide history Short every day at 12 PM India time (also when you tap "Publish to Scout" early) into the "Scout & Guide History" playlist, in the order of `videobot/knowledge/scout_series.txt`. Each line starts with its Part number, and a Part that's already on YouTube is skipped. Each one is made the evening before and sent to you on Telegram by 8 PM; tap "Make changes" to change it, and the changed video is the one that goes live. Only one goes live a day: another Scout history video moves to the next free day. `/scout` shows what's coming; "pause Scout" and "resume Scout" stop and restart them; `/scout now` makes the next one straight away.

If Google signs you out (every 7 days unless you did **Publish app** above), the bot still sends you the video and asks you to send `/youtube`; then tap the **Publish** button under it.

**Good to know**
- Pictures move with gentle camera pans and zooms, and scenes fade into each other. To also cut out the main subject and move it in front of the background, add a secret `VIDEOBOT_LAYERS` set to `1` (this can lose arms or legs on some pictures). For a bouncier style (characters bounce and hop, shaky camera, whip and flash cuts), add a secret `VIDEOBOT_MOTION` set to `lively`.
- After a video, the bot keeps listening for 5 minutes, so tapping a **Publish** button right away is handled straight away.
- Without instant replies, it's not instant: GitHub checks for new messages on a schedule (every 30 minutes, sometimes a bit later), then the video takes a few minutes. To check right away, open the **Actions** tab, choose **Telegram bot**, and click **Run workflow**.
- The schedule lives in `.github/workflows/telegram-bot.yml`.
- To change the owner, add a secret `TELEGRAM_ALLOWED_USERS` with the Telegram user IDs that may use the bot, separated by commas.

## How it works

1. **Write script.** You type a topic. Google Gemini writes a 30 to 60 second script, split into 5 to 10 scenes, starting with a hook.
2. **Check and edit.** The script appears in a table. Change any words or picture descriptions, add or remove scenes.
3. **Preview pictures** (optional). See the pictures before making the video. Change a description and click again to redo just that picture.
4. **Make video.** The app adds the voice, moves the camera slowly over each picture (zoom and pan), adds captions that highlight each word as it is spoken, and saves an MP4.

Finished videos are saved in the `output` folder and can be downloaded from the page.

## What it costs: nothing to start

| Job | Service | Cost | Key needed? |
|---|---|---|---|
| Writing the script | Google Gemini | Free tier (daily limit, plenty for personal use) | Yes, free |
| Pictures (best) | Hugging Face (FLUX model) | Free monthly credit, small | Yes, free |
| Pictures (backup) | Pollinations | Free, but one picture every ~45 seconds and a small logo in the corner | No |
| Moving opening scene | Wan 2.2 on a public Hugging Face app (free daily GPU time, a few videos a day) | Free | No (a free Hugging Face token as the `HF_TOKEN` secret gives more daily time) |
| Voice | Microsoft Edge voices (via the free `edge-tts` tool) | Free | No |
| Video making | Done on your own computer | Free | No |

The opening scene of each video is brought to life by AI (real movement, not just a camera move). When the free Hugging Face time for the day is used up, or the app is busy, that scene simply uses the usual animation, so the video is still made. To turn this off, add the secret `VIDEOBOT_AI_MOTION` with the value `0`. To see a sample, run the **AI motion check** workflow in the Actions tab.

If you run out of free Hugging Face credit, switch "Picture source" to Pollinations. There is also "Placeholder (fast test)", which uses plain coloured backgrounds so you can test everything else quickly.

Good to know: Gemini's free tier may use what you send to improve Google's products, so don't put private information in your topics. The Edge voice service is free but unofficial, so it could change in the future.

## Step 1: Get your free keys (about 5 minutes)

**Gemini key (needed for the script writer)**
1. Go to <https://aistudio.google.com/apikey> and sign in with a Google account.
2. Click **Create API key**, then copy the key.

**Hugging Face token (recommended, for better pictures)**
1. Make a free account at <https://huggingface.co/join>.
2. Go to <https://huggingface.co/settings/tokens> and click **Create new token**.
3. Choose **Fine-grained**, give it a name like `video-bot`, and tick **Make calls to Inference Providers**.
4. Click **Create token** and copy it (it starts with `hf_`).

Treat these keys like passwords. Never post them online or put them in GitHub.

## Step 2: Install (one time)

**1. Install Python.** Get Python 3.11 or newer from <https://www.python.org/downloads/>.
On Windows, tick **"Add python.exe to PATH"** on the first screen of the installer.

**2. Download this app.** On the GitHub page of this repository, click the green **Code** button, then **Download ZIP**. Unzip it somewhere easy, such as your Documents folder.

**3. Open a terminal in that folder.**
- Windows: open the unzipped folder, click the address bar at the top, type `cmd` and press Enter.
- Mac: open the **Terminal** app, type `cd ` (with a space), drag the unzipped folder into the window, and press Enter.

**4. Install the app's parts.** Copy and paste these lines one at a time and press Enter after each.

Windows:
```
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
```

Mac:
```
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

This downloads a few hundred MB and takes a few minutes.

**5. Add your keys.** In the app folder, make a copy of the file `.env.example` and name the copy `.env` (just a dot and "env"). Open `.env` in Notepad (Windows) or TextEdit (Mac) and paste your keys after the `=` signs, like this:

```
GEMINI_API_KEY=AIza...your key...
HF_TOKEN=hf_...your token...
```

Save the file. (On a Mac, files starting with a dot are hidden: press Cmd + Shift + . in Finder to see them.)

## Step 3: Run it

Open a terminal in the app folder (as in step 2.3) and run:

Windows:
```
.venv\Scripts\activate
python app.py
```

Mac:
```
source .venv/bin/activate
python3 app.py
```

Your web browser opens the app. If it doesn't, open <http://127.0.0.1:7860>. To stop the app, go back to the terminal and press Ctrl + C.

## Tips for good Shorts

- Be specific in the topic: "3 surprising facts about honey bees for kids" works better than "bees".
- For Hindi or another Indian language, pick a voice in that language **before** clicking "Write script". The script is then written in that language. Picture descriptions always stay in English, because the picture AI understands English best.
- If a picture is wrong, edit its description in the table and click "Preview pictures" again. Only the changed pictures are redone.
- Change "Picture variation" to get a fresh set of pictures for the same descriptions.
- 720p is faster to make; 1080p looks sharper. YouTube accepts both.

## Troubleshooting

- **"No Gemini key found"**: check that the file is named exactly `.env` (not `.env.txt`) and is in the same folder as `app.py`, then restart the app.
- **Pictures are plain colours**: the picture service failed. The message under the buttons says why. Hugging Face credit may have run out: switch to Pollinations.
- **"The free voice service could not be reached"**: check your internet connection and try again in a minute.
- **`python` is not recognised (Windows)**: reinstall Python and tick "Add python.exe to PATH".

## Putting it online (Hugging Face Spaces)

GitHub keeps the master copy of the app and lets you approve every change. Hugging Face Spaces runs it as a website. Each time you merge a change on GitHub, a robot (a GitHub Action) copies the new version to your Space automatically, so you never upload files by hand.

**Cost:** Hugging Face now needs a **PRO account ($9 a month)** to create a Space that runs an app like this one. PRO also gives $2 of picture credit each month. Hosting is otherwise free (2 CPUs, 16 GB memory).

**Limits to know about:**
- Your Space is **private**: only you can open it, when you are signed in to Hugging Face. This also stops strangers from using up your keys.
- After 2 days without visits it goes to sleep. The next visit wakes it up, which takes a minute or two.
- Videos take a few minutes to make, because the Space has no graphics card. One video is made at a time.
- Videos are not kept on the Space for long: download each one when it's done.

**One-time setup (about 10 minutes):**

1. **Upgrade Hugging Face to PRO** at <https://huggingface.co/subscribe/pro>.
2. **Make a Hugging Face token that can write.** Go to <https://huggingface.co/settings/tokens>, click **Create new token**, choose **Write**, name it `github-deploy`, create it and copy it (it starts with `hf_`).
3. **Give GitHub your two keys.** In your GitHub repository, open **Settings**, then **Secrets and variables > Actions**, then click **New repository secret**. Add two secrets:
   - Name `HF_TOKEN`, value: the token from step 2.
   - Name `GEMINI_API_KEY`, value: your Google Gemini key.
4. **Start the first deploy.** In your GitHub repository, open the **Actions** tab, click **Deploy to Hugging Face Space** on the left, then **Run workflow**. When it shows a green tick (about a minute), your Space is at `https://huggingface.co/spaces/YOUR-HF-USERNAME/videobot`. The first start takes a few more minutes while it installs.

That's it. From now on, every merge on GitHub updates the Space by itself. The robot also copies your keys into the Space as hidden "secrets", so you never type them on Hugging Face. To change a key later, change it in GitHub and run the workflow again.

*Optional:* to use a different Space name, add a repository **variable** (same page, **Variables** tab) named `HF_SPACE` with a value like `your-username/my-shorts-app`.

## For developers

- `app.py`: the web page (Gradio).
- `videobot/script_writer.py`: Gemini script and scene writer (structured JSON output).
- `videobot/images.py`: picture sources (Hugging Face, Pollinations, placeholder), cached in `output/work/images`.
- `videobot/voice.py`: edge-tts voiceover with word timings.
- `videobot/captions.py`: caption grouping and drawing (Noto fonts in `fonts/`, SIL Open Font License).
- `videobot/render.py`: Ken Burns motion, cross-fades, captions and audio into an H.264/AAC MP4.
- `.github/workflows/deploy-to-space.yml` + `scripts/deploy_to_space.py`: copies `main` to the Hugging Face Space and syncs its secrets.
