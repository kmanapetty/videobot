"""Picks the language, voice, style and length for a topic, so the user doesn't have to."""
from __future__ import annotations

import json
import re
from typing import Literal

from pydantic import BaseModel, Field

from . import config

Language = Literal["English", "Hindi", "Malayalam", "Tamil", "Telugu"]
Style = Literal["Cartoon", "Anime-like", "Minimal", "Whiteboard", "3D", "Realistic", "Storybook"]

SCRIPT_LANGS = [
    (r"[ऀ-ॿ]", "Hindi"), (r"[ഀ-ൿ]", "Malayalam"),
    (r"[஀-௿]", "Tamil"), (r"[ఀ-౿]", "Telugu"),
]


class Plan(BaseModel):
    intent: Literal["video", "change_current", "stop", "change_last", "retry", "schedule", "chat", "unclear"] = Field(default="video", description="video: a new video. change_current: a change to the video still being made. stop: stop the video still being made. change_last: a change to their most recent finished video. retry: do their last request again. schedule: daily videos made and posted automatically. chat: anything else. unclear: not sure.")
    reply: str = Field(default="", description="For chat or unclear: a short, friendly reply to send them. Empty for video.")
    topic: str = Field(description="Just the subject of the video as a short title (under 8 words), with the person's instructions and typos removed.")
    instructions: str = Field(default="", description="Any other wishes about the content, in English (for example: only true facts; ask viewers to like and comment). Empty if none.")
    language: Language = Field(description="Language of the video.")
    gender: Literal["male", "female"] = Field(description="Narrator voice: female unless they asked for a male voice.")
    voice_asked: bool = Field(default=False, description="True only if they asked for a particular voice (male, female, a named voice).")
    voice_name: str = Field(default="", description="The narrator's name if they named one (for example Ava, Emma, Andrew), else empty.")
    puzzle: Literal["", "riddle", "trick", "memory", "any"] = Field(default="", description="For a video: the puzzle kind if they asked for a puzzle video (riddle, trick question, memory test; any = a puzzle without saying which kind). Empty for a normal story or fact video.")
    style: Style = Field(default="Minimal", description="Picture style: Minimal unless they named another style.")
    style_asked: bool = Field(default=False, description="True only if they named a picture style.")
    seconds: int = Field(description="Length in seconds, 30 to 60.")
    schedule_action: Literal["add", "replace", "times", "show", "pause", "resume", "clear"] = Field(
        default="add", description="For schedule only: what to do with the daily videos plan.")
    ideas: list[str] = Field(default_factory=list, description="For schedule only: the video ideas they listed, one per item, in their words (with any per-idea wishes kept).")
    times: list[str] = Field(default_factory=list, description="For schedule only: posting times they asked for, as 24-hour India times like \"18:00\". Empty if they didn't say.")


def _guess_language(text: str) -> str:
    return next((lang for pattern, lang in SCRIPT_LANGS if re.search(pattern, text)), "English")


RETRY = re.compile(r"^\s*(please\s+)?(try( it)? again|retry|again|do it again|one more time|redo)\b", re.I)


def fallback_plan(topic: str) -> Plan:
    if RETRY.match(topic):
        return Plan(intent="retry", topic=topic, language=_guess_language(topic), gender="male",
                    style="Minimal", seconds=45)
    if len(topic.split()) <= 2:
        return Plan(intent="unclear", topic=topic, language=_guess_language(topic), gender="male",
                    style="Minimal", seconds=45)
    return Plan(topic=topic, language=_guess_language(topic), gender="male", style="Minimal", seconds=45)


def _prompt(text: str, history: str = "", last: str = "", answer: str = "") -> str:
    return f"""Someone sent this message to their own Telegram bot that makes YouTube Shorts videos:

\"\"\"{text}\"\"\"

Their recent videos (newest first):
{history or "(none yet)"}

Their last request to the bot: {last or "(none)"}
{f"The bot's last answer to them (a few minutes ago): {answer}" + chr(10) if answer else ""}
First decide "intent":
- video: they ask for a video, or the message is a topic for one (for example "why octopuses are smart",
  "make a video on the moon landing").
- retry: they ask to try again, retry or redo without saying anything new ("try again", "retry", "again
  please"). This redoes their last request (above), which may be a video that was never made. Use this
  instead of change_last for these messages.
- If their last request (above) says "STILL BEING MADE", a short message that changes or rejects it is about
  THAT video, not a new one:
  - stop: they say no, stop, cancel, wait, don't, or "wrong" without saying what to change.
  - change_current: they ask for a change to it ("ava voice", "make it anime", "shorter", "in Hindi",
    "add the 1908 date"). Put the change in "instructions" (and the voice, style or length in their fields).
- If the message follows up the bot's last answer (above) rather than a video, it is chat, never
  change_last.
- change_last: they want their most recent video redone or changed, without naming a new topic, and the
  message is clearly about that video (a voice, length, style, scene, ending or fact in it). For example
  "create in hindi", "make it shorter", "use a female voice", "redo it with more facts", "funnier ending".
- schedule: they want videos made and posted automatically on future days. For example a list of ideas
  "for the coming days" or "one per day", "post every day at 6 pm", "change the posting time to 9 am",
  "show my schedule", "stop the daily videos", "start them again", "delete the idea list".
  Fill "schedule_action": add (add ideas to the list; also when they give ideas and a time together),
  replace (replace the whole list with new ideas), times (only change the posting times), show, pause,
  resume, clear (delete the ideas not made yet). Fill "ideas" with each idea as its own item, keeping any
  wishes for that idea (like a language) with it. Fill "times" with 24-hour India times ("6 pm" -> "18:00",
  "9 and 6" -> "09:00", "18:00"), or leave it empty if they didn't say. A single topic with no mention of
  later days or a schedule is a "video", not a schedule.
- chat: anything else, such as hello, thanks, "ok", "tapped", a question about the bot, or a question about
  their earlier videos. Write "reply": a short, friendly, helpful answer in their language (2 or 3 sentences).
  Use the list of recent videos to answer questions about them. If useful, remind them that under each video
  there are buttons to Post to YouTube, Download and Make changes, and that replying to a video changes it.
- unclear: it might be a topic but you're not sure. Write "reply": a short question asking if they want a
  video about it.
For chat and unclear, still fill the other fields with simple defaults.

If it is a video, decide the settings:
- language: the language the person asked for. If they didn't ask, use the language the message is
  written in (Hinglish or romanised Hindi counts as Hindi). Only English, Hindi, Malayalam, Tamil, Telugu.
- gender: female, unless they asked for a male voice. Set "voice_asked" to true only if they asked for a
  particular voice, and put the narrator's name in "voice_name" if they named one (like "Ava").
- style: Minimal, unless they named another style (Cartoon, Anime-like, Storybook, Whiteboard, 3D or Realistic). Set "style_asked"
  to true only if they named one. (The bot picks the creator's preferred style for some topics itself.)
- puzzle: only when they ask for a puzzle video. "riddle" for a riddle with a countdown, "trick" for a trick
  question (the gut answer is wrong), "memory" for a memory test (remember objects, spot the missing one),
  "any" for "a puzzle" or "brain teaser" without the kind. Leave it empty for every other video. For a
  puzzle, "topic" is the theme they gave (for example "animals" or "a riddle about time"), or "brain puzzle".
- seconds: 30 to 60. Puzzles 35 to 45. Simple facts 30 to 40, explainers and stories 45 to 60. Use what they asked for if they said.
- topic: the subject of the video only, as a short title (under 8 words), spelling fixed, without any
  instructions. For example "create a video on the fisrt moon landing only facts" -> "The first moon landing".
- instructions: everything else they asked for about the content, tone or calls to action, in English
  (for example "Use only true facts. Add hooks asking viewers to like and comment."). Leave empty if none.
"""


def _clean(plan: Plan, text: str) -> Plan:
    plan.seconds = min(55, max(30, int(plan.seconds)))
    plan.topic = plan.topic.strip() or text
    return plan


def _backup_fix(plan: Plan, text: str) -> Plan:
    """The free backup model sometimes calls a plain topic "chat" and just asks whether to make it.
    Then show the "Yes, make it" button instead, so one tap starts the video."""
    if plan.intent == "chat" and "video" in plan.reply.lower() and len(text.split()) >= 3:
        plan.intent = "unclear"
    return plan


def plan_video(text: str, history: str = "", last: str = "", answer: str = "") -> Plan:
    """Uses Claude or Gemini to choose good settings. Falls back to simple rules."""
    from .claude_cli import ask, available

    if RETRY.match(text) and len(text.split()) <= 4:  # "try again": no need to ask a model
        return fallback_plan(text)

    if available():
        try:
            return _clean(ask(_prompt(text, history, last, answer), Plan, timeout=180, light=True), text)
        except Exception as e:
            print(f"Planner with Claude failed: {e}")
    from .script_writer import backup_ask, has_backup
    if has_backup():
        try:
            return _backup_fix(_clean(backup_ask(_prompt(text, history, last, answer), Plan, temperature=0.2), text), text)
        except Exception as e:
            print(f"Planner backup failed: {e}")
    return fallback_plan(text)
