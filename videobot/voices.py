"""Voices offered in the app. All are free Microsoft Edge neural voices (via edge-tts)."""

# label -> (edge-tts voice id, language name used when writing the script)
VOICES = {
    "English (US) - Andrew, male": ("en-US-AndrewNeural", "English"),
    "English (US) - Emma, female": ("en-US-EmmaNeural", "English"),
    "English (US) - Guy, male": ("en-US-GuyNeural", "English"),
    "English (US) - Jenny, female": ("en-US-JennyNeural", "English"),
    "English (US) - Ava, female": ("en-US-AvaNeural", "English"),
    "English (US) - Aria, female": ("en-US-AriaNeural", "English"),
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
MOODS = {
    "warm": ("+0%", "+0Hz", "English (US) - Emma, female", "English (US) - Andrew, male"),
    "energetic": ("+8%", "+2Hz", "English (US) - Ava, female", "English (US) - Guy, male"),
    "playful": ("+5%", "+4Hz", "English (US) - Jenny, female", "English (US) - Guy, male"),
    "calm": ("-6%", "-1Hz", "English (US) - Emma, female", "English (US) - Andrew, male"),
    "mysterious": ("-8%", "-3Hz", "English (US) - Aria, female", "English (US) - Andrew, male"),
    "dramatic": ("-3%", "-2Hz", "English (US) - Aria, female", "English (US) - Guy, male"),
}


def delivery(mood: str, voice_label: str, keep_voice: bool) -> tuple[str, str, str]:
    """(voice, speed, pitch) for a script's mood. The voice only changes for English, when it wasn't chosen."""
    rate, pitch, female, male = MOODS.get((mood or "").lower(), MOODS["warm"])
    if not keep_voice and voice_language(voice_label) == "English":
        voice_label = female if voice_label.endswith("female") else male
    return voice_label, rate, pitch


def voice_id(label: str) -> str:
    return VOICES.get(label, VOICES[DEFAULT_VOICE])[0]


def voice_language(label: str) -> str:
    return VOICES.get(label, VOICES[DEFAULT_VOICE])[1]
