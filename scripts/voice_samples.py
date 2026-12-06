"""Make short storytelling samples in free female edge-tts voices (one mp3 each, plus all in one file)."""
import asyncio, subprocess, sys
from pathlib import Path
import edge_tts

OUT = Path(sys.argv[1] if len(sys.argv) > 1 else "voice-samples")
OUT.mkdir(parents=True, exist_ok=True)

EN = ("Long ago, a tiny brain woke up inside a sleepy little town. "
      "Every night, while everyone dreamed, it tidied up the day's memories, one by one. "
      "But one night, it found a memory it had never seen before...")
HI = ("बहुत समय पहले, एक छोटा सा दिमाग़ एक शांत से शहर में जागा। "
      "हर रात, जब सब सपने देखते, वह दिन की यादों को एक-एक करके सजाता। "
      "लेकिन एक रात, उसे एक ऐसी याद मिली जो उसने पहले कभी नहीं देखी थी...")

# (file name, voice id, spoken name, language, speed)
VOICES = [
    ("01-Ava-US-current", "en-US-AvaMultilingualNeural", "Ava", "en", "+0%"),
    ("02-Emma-US", "en-US-EmmaMultilingualNeural", "Emma", "en", "+0%"),
    ("03-Jenny-US", "en-US-JennyNeural", "Jenny", "en", "+0%"),
    ("04-Aria-US", "en-US-AriaNeural", "Aria", "en", "+0%"),
    ("05-Michelle-US", "en-US-MichelleNeural", "Michelle", "en", "+0%"),
    ("06-Sonia-UK", "en-GB-SoniaNeural", "Sonia", "en", "+0%"),
    ("07-Libby-UK", "en-GB-LibbyNeural", "Libby", "en", "+0%"),
    ("08-Natasha-Australia", "en-AU-NatashaNeural", "Natasha", "en", "+0%"),
    ("09-Emily-Ireland", "en-IE-EmilyNeural", "Emily", "en", "+0%"),
    ("10-Clara-Canada", "en-CA-ClaraNeural", "Clara", "en", "+0%"),
    ("11-Neerja-India", "en-IN-NeerjaNeural", "Neerja", "en", "+0%"),
    ("12-Neerja-India-expressive", "en-IN-NeerjaExpressiveNeural", "Neerja", "en", "+0%"),
    ("13-Aashi-India", "en-IN-AashiNeural", "Aashi", "en", "+0%"),
    ("14-Ananya-India", "en-IN-AnanyaNeural", "Ananya", "en", "+0%"),
    ("15-Kavya-India", "en-IN-KavyaNeural", "Kavya", "en", "+0%"),
    ("16-Cora-US", "en-US-CoraMultilingualNeural", "Cora", "en", "+0%"),
    ("17-Nancy-US", "en-US-NancyMultilingualNeural", "Nancy", "en", "+0%"),
    ("18-Serena-US", "en-US-SerenaMultilingualNeural", "Serena", "en", "+0%"),
]

async def one(name, vid, who, lang, rate):
    intro = f"Hi, I'm {who}. " if lang == "en" else f"नमस्ते, मैं {who} हूँ। "
    text = intro + (EN if lang == "en" else HI)
    path = OUT / f"{name}.mp3"
    for attempt in range(3):
        try:
            await edge_tts.Communicate(text, vid, rate=rate).save(str(path))
            print("ok", name); return path
        except Exception as e:
            print("retry", name, e); await asyncio.sleep(3)
    print("FAILED", name); return None

async def main():
    have = {v["ShortName"] for v in await edge_tts.list_voices()}
    made = []
    for n, vid, who, lang, rate in VOICES:
        if vid not in have:
            print("missing", vid); continue
        p = await one(n, vid, who, lang, rate)
        if p: made.append(p)
    # all samples in one file, a short pause between voices
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "anullsrc=r=24000:cl=mono", "-t", "1.2", "-q:a", "9", str(OUT / "_gap.mp3")], check=True)
    lst = OUT / "_list.txt"
    lst.write_text("".join(f"file '{p.name}'\nfile '_gap.mp3'\n" for p in made))
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(lst),
                    "-ar", "24000", "-ac", "1", "-b:a", "64k", str(OUT / "00-all-voices.mp3")], check=True)
    for f in ("_gap.mp3", "_list.txt"): (OUT / f).unlink()

asyncio.run(main())
