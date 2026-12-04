"""Voices offered in the app. All are free Microsoft Edge neural voices (via edge-tts)."""

# label -> (edge-tts voice id, language name used when writing the script)
VOICES = {
    "English (US) - Andrew, male": ("en-US-AndrewNeural", "English"),
    "English (US) - Emma, female": ("en-US-EmmaNeural", "English"),
    "English (US) - Guy, male": ("en-US-GuyNeural", "English"),
    "English (US) - Jenny, female": ("en-US-JennyNeural", "English"),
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
DEFAULT_VOICE = "English (US) - Andrew, male"


def voice_id(label: str) -> str:
    return VOICES.get(label, VOICES[DEFAULT_VOICE])[0]


def voice_language(label: str) -> str:
    return VOICES.get(label, VOICES[DEFAULT_VOICE])[1]
