"""Voices offered in the app. All are free Microsoft Edge neural voices (via edge-tts)."""

# label -> (edge-tts voice id, language name used when writing the script)
VOICES = {
    "English (US) - Andrew, male": ("en-US-AndrewNeural", "English"),
    "English (US) - Emma, female": ("en-US-EmmaNeural", "English"),
    "English (US) - Guy, male": ("en-US-GuyNeural", "English"),
    "English (US) - Jenny, female": ("en-US-JennyNeural", "English"),
    "English (US) - Ava, female": ("en-US-AvaNeural", "English"),
    "English (US) - Aria, female": ("en-US-AriaNeural", "English"),
    "English (US) - Ava (lively), female": ("en-US-AvaMultilingualNeural", "English"),
    "English (US) - Emma (lively), female": ("en-US-EmmaMultilingualNeural", "English"),
    "English (US) - Andrew (lively), male": ("en-US-AndrewMultilingualNeural", "English"),
    "English (US) - Brian (lively), male": ("en-US-BrianMultilingualNeural", "English"),
    "English (UK) - Ryan, male": ("en-GB-RyanNeural", "English"),
    "English (UK) - Sonia, female": ("en-GB-SoniaNeural", "English"),
    "English (India) - Prabhat, male": ("en-IN-PrabhatNeural", "English"),
    "English (India) - Neerja, female": ("en-IN-NeerjaNeural", "English"),
    "Hindi - Madhur, male": ("hi-IN-MadhurNeural", "Hindi"),
    "Hindi - Swara, female": ("hi-IN-SwaraNeural", "Hindi"),
    "Malayalam - Midhun, male": ("ml-IN-MidhunNeural", "Malayalam"),
    "Malayalam - Sobhana, female": ("ml-IN-SobhanaNeural", "Malayalam"),
    "Tamil - Valluvar, male": ("ta-IN-ValluvarNeural", "Tamil"),
    "Tamil - Pallavi, female": ("ta-IN-PallaviNeural", "Tamil"),
    "Telugu - Mohan, male": ("te-IN-MohanNeural", "Telugu"),
    "Telugu - Shruti, female": ("te-IN-ShrutiNeural", "Telugu"),
}

VOICE_NAMES = list(VOICES)
DEFAULT_VOICE = "English (US) - Emma, female"

# How the narrator sounds, picked for each script: mood -> (speed, pitch, English female voice, English male voice).
# Shorts narrators talk fast and bright, so every mood is a little quicker than normal speech. The
# "(lively)" voices are Microsoft's newer, more expressive ones.
MOODS = {
    "energetic": ("+15%", "+4Hz", "English (US) - Ava (lively), female", "English (US) - Brian (lively), male"),
    "warm": ("+10%", "+2Hz", "English (US) - Ava (lively), female", "English (US) - Andrew (lively), male"),
    "playful": ("+12%", "+5Hz", "English (US) - Jenny, female", "English (US) - Brian (lively), male"),
    "calm": ("+2%", "+0Hz", "English (US) - Emma (lively), female", "English (US) - Andrew (lively), male"),
    "mysterious": ("+0%", "-2Hz", "English (US) - Aria, female", "English (US) - Andrew (lively), male"),
    "dramatic": ("+5%", "-1Hz", "English (US) - Aria, female", "English (US) - Brian (lively), male"),
}

# The first scene (the hook) is said with extra punch: this much faster and higher.
HOOK_SPEED = 6
HOOK_PITCH = 3


# The same narrators in Microsoft's newer, more expressive version.
LIVELY = {
    "English (US) - Emma, female": "English (US) - Emma (lively), female",
    "English (US) - Ava, female": "English (US) - Ava (lively), female",
    "English (US) - Andrew, male": "English (US) - Andrew (lively), male",
}


def delivery(mood: str, voice_label: str, keep_voice: bool) -> tuple[str, str, str]:
    """(voice, speed, pitch) for a script's mood. The voice only changes for English, when it wasn't chosen.

    A chosen voice is kept, but in its livelier version when there is one (same person, more expression)."""
    rate, pitch, female, male = MOODS.get((mood or "").lower(), MOODS["energetic"])
    if not keep_voice and voice_language(voice_label) == "English":
        voice_label = female if voice_label.endswith("female") else male
    return LIVELY.get(voice_label, voice_label), rate, pitch


def voice_id(label: str) -> str:
    return VOICES.get(label, VOICES[DEFAULT_VOICE])[0]


def voice_language(label: str) -> str:
    return VOICES.get(label, VOICES[DEFAULT_VOICE])[1]


def louder(rate: str, pitch: str) -> tuple[str, str]:
    """The hook's speed and pitch: a bit faster and brighter than the rest."""
    def num(v: str, unit: str) -> int:
        try:
            return int(v.strip().removesuffix(unit))
        except ValueError:
            return 0
    r = num(rate, "%") + HOOK_SPEED
    p = num(pitch, "Hz") + HOOK_PITCH
    return f"{r:+d}%", f"{p:+d}Hz"
