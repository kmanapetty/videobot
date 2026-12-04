"""Video Bot: type a topic, get a YouTube Shorts video.

Run it with:  python app.py   (then open the link it prints)
"""
from __future__ import annotations

import os

import gradio as gr

from videobot import config
from videobot.images import PROVIDERS, default_provider
from videobot.pipeline import make_pictures, make_video
from videobot.render import RESOLUTIONS
from videobot.script_writer import ScriptError, write_script
from videobot.styles import STYLE_NAMES
from videobot.voices import DEFAULT_VOICE, VOICE_NAMES, voice_language

SPEEDS = {"Normal": "+0%", "A bit faster": "+10%", "Fast": "+20%", "A bit slower": "-10%"}
HEADERS = ["What the voice says", "Picture to show (in English)"]


def key_status() -> str:
    lines = []
    lines.append("✅ Gemini key found (script writer)" if config.GEMINI_API_KEY
                 else "⚠️ No Gemini key: the script writer is off. You can still type scenes yourself.")
    lines.append("✅ Hugging Face token found (best pictures)" if config.HF_TOKEN
                 else "ℹ️ No Hugging Face token: pictures will use Pollinations (free, slower, small logo).")
    return "  \n".join(lines)


def on_write_script(topic, seconds, n_scenes, style, voice):
    try:
        script = write_script(topic, int(seconds), int(n_scenes), voice_language(voice), style)
    except ScriptError as e:
        raise gr.Error(str(e))
    rows = [[s.narration, s.visual] for s in script.scenes]
    return script.title, rows, f"**Hook:** {script.hook}"


def on_pictures(rows, style, provider, seed, progress=gr.Progress()):
    messages = []
    try:
        paths = make_pictures(rows, style, provider, int(seed), log=messages.append, progress=progress)
    except ValueError as e:
        raise gr.Error(str(e))
    note = "  \n".join(messages[-5:]) if messages else "Pictures ready. Change a picture description and click again to redo just that one."
    return [str(p) for p in paths], note


def on_video(rows, title, style, voice, provider, resolution, speed, seed, progress=gr.Progress()):
    messages = []
    try:
        out = make_video(rows, title, style, voice, provider, resolution, SPEEDS.get(speed, "+0%"),
                         int(seed), log=messages.append, progress=progress)
    except ValueError as e:
        raise gr.Error(str(e))
    except Exception as e:
        raise gr.Error(f"Something went wrong while making the video: {e}")
    warnings = [m for m in messages if "failed" in m]
    note = f"✅ Done! Saved to `{out}`"
    if warnings:
        note += "  \n" + "  \n".join(warnings[-3:])
    return str(out), str(out), note


with gr.Blocks(title="Video Bot") as demo:
    gr.Markdown("# 🎬 Video Bot\nType a topic, check the script, and get a vertical video ready for YouTube Shorts.")
    gr.Markdown(key_status())

    with gr.Row():
        with gr.Column(scale=3):
            topic = gr.Textbox(label="1. What is your video about?", lines=3,
                               placeholder="e.g. Why octopuses are the smartest animals in the ocean")
        with gr.Column(scale=2):
            voice = gr.Dropdown(VOICE_NAMES, value=DEFAULT_VOICE, label="Voice and language")
            style = gr.Radio(STYLE_NAMES, value="Cartoon", label="Style")
    with gr.Row():
        seconds = gr.Slider(30, 60, value=45, step=5, label="Length (seconds, roughly)")
        n_scenes = gr.Slider(5, 10, value=7, step=1, label="Number of scenes")
    write_btn = gr.Button("✍️ Write script", variant="primary")

    gr.Markdown("## 2. Check and edit the script\nClick any cell to change the words or the picture description. "
                "Add or remove rows if you like.")
    title = gr.Textbox(label="Video title (for YouTube)")
    hook = gr.Markdown()
    table = gr.Dataframe(headers=HEADERS, datatype=["str", "str"], type="array", interactive=True,
                         wrap=True, row_count=(1, "dynamic"), col_count=(2, "fixed"),
                         value=[["", ""]], label="Scenes")

    gr.Markdown("## 3. Pictures and video")
    with gr.Row():
        provider = gr.Dropdown(PROVIDERS, value=default_provider(), label="Picture source")
        resolution = gr.Radio(list(RESOLUTIONS), value="720p (faster)", label="Video quality")
        speed = gr.Dropdown(list(SPEEDS), value="Normal", label="Voice speed")
        seed = gr.Number(value=1, precision=0, label="Picture variation (change for new pictures)")
    with gr.Row():
        pics_btn = gr.Button("🖼️ Preview pictures (optional)")
        video_btn = gr.Button("🎬 Make video", variant="primary")
    status = gr.Markdown()
    gallery = gr.Gallery(label="Pictures", columns=5, height=360, object_fit="contain")
    with gr.Row():
        video = gr.Video(label="Your Short", height=640)
        download = gr.File(label="Download MP4")

    write_btn.click(on_write_script, [topic, seconds, n_scenes, style, voice], [title, table, hook])
    pics_btn.click(on_pictures, [table, style, provider, seed], [gallery, status])
    video_btn.click(on_video, [table, title, style, voice, provider, resolution, speed, seed],
                    [video, download, status])


if __name__ == "__main__":
    demo.queue(default_concurrency_limit=1).launch(
        allowed_paths=[str(config.OUTPUT_DIR)], inbrowser=not os.getenv("SPACE_ID"),
    )
