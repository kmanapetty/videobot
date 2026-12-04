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
| Voice | Microsoft Edge voices (via the free `edge-tts` tool) | Free | No |
| Video making | Done on your own computer | Free | No |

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
