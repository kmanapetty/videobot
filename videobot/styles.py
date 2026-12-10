"""Visual style presets. Each one adds words to every picture prompt."""

STYLES = {
    "Cartoon": {
        "prompt": "colorful 2D cartoon illustration, bold clean outlines, flat vibrant colors, friendly characters, kids animation style",
        "colors": ((255, 183, 77), (229, 57, 53)),
    },
    "Anime-like": {
        "prompt": ("high quality anime key visual, like a frame from a modern anime film, clean line art, cel "
                   "shading, expressive natural faces, correct anatomy with complete hands and arms, soft "
                   "dramatic lighting, detailed painted background, modest period-accurate clothing. Anime is only the "
                   "drawing technique: people's ethnicity, age and the country, landmarks and buildings must be "
                   "exactly as described, never Japanese unless the description says Japan"),
        "colors": ((94, 53, 177), (236, 64, 122)),
    },
    "Minimal": {
        "prompt": ("bold modern flat vector illustration, simple clean shapes, bright saturated colours with strong contrast, "
                   "friendly expressive characters with complete arms, hands and faces, clean uncluttered design"),
        "colors": ((224, 242, 241), (128, 203, 196)),
    },
    "Whiteboard": {
        "prompt": "hand-drawn whiteboard sketch, black marker line art on a clean white background, simple doodle explainer style, a few accent colors",
        "colors": ((250, 250, 250), (189, 189, 189)),
    },
    "Realistic": {
        "prompt": "detailed realistic illustration, true human proportions, natural lighting, painterly textures, accurate period details",
        "colors": ((121, 85, 72), (62, 39, 35)),
    },
    "3D": {
        "prompt": "3D render, cute stylized characters, soft studio lighting, smooth plastic materials, Pixar-like look, depth of field",
        "colors": ((41, 182, 246), (2, 119, 189)),
    },
}

STYLE_NAMES = list(STYLES)

NEGATIVE = ("text, letters, words, watermark, caption, blurry, deformed, extra fingers, missing arms, "
            "missing legs, cut-off limbs, cropped body, extra limbs")


def build_prompt(visual: str, style: str) -> str:
    preset = STYLES.get(style, STYLES["Cartoon"])["prompt"]
    return (f"{visual.strip()}. {preset}. vertical portrait composition, one clear main subject "
            f"in the centre, whole body visible with all arms and legs, nothing cut off at the edges, "
            f"uncluttered background, no text")
