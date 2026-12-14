"""Visual style presets. Each one adds words to every picture prompt."""

STYLES = {
    "Cartoon": {
        "prompt": "colorful 2D cartoon illustration, bold clean outlines, flat vibrant colors, friendly characters, kids animation style",
        "colors": ((255, 183, 77), (229, 57, 53)),
    },
    "Anime-like": {
        # No "never Japanese" here: picture AIs ignore "never", so naming it pulled faces the wrong way (Part 9).
        "prompt": ("anime-inspired illustration with semi-realistic faces, realistic eye size, true facial bone "
                   "structure and skin tone of the people described, clean line art, soft cel shading, detailed "
                   "painted period background, modest period-accurate clothing, complete hands and arms. People, "
                   "country, landmarks and buildings exactly as described"),
        "colors": ((94, 53, 177), (236, 64, 122)),
    },
    "Storybook": {
        # K chose this for Scout and Guide videos (Dec 13): it keeps people's ethnicity and age right far better
        # than anime, which gives everyone the same default anime face.
        "prompt": ("classic illustrated children's storybook painting, ink lines with watercolour and gouache, warm "
                   "rich colours, characterful true-to-life faces and proportions, detailed period setting, exactly "
                   "the people described and no extra people"),
        "colors": ((191, 144, 0), (121, 85, 72)),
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

NEGATIVE = ("text, letters, words, watermark, signature, caption, blurry, deformed, extra fingers, missing arms, "
            "missing legs, cut-off limbs, cropped body, extra limbs")


def build_prompt(visual: str, style: str) -> str:
    preset = STYLES.get(style, STYLES["Cartoon"])["prompt"]
    return (f"{visual.strip()}. {preset}. vertical portrait composition, one clear main subject "
            f"in the centre, whole body visible with all arms and legs, nothing cut off at the edges, "
            f"uncluttered background, no text")
