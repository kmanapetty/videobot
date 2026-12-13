"""Draws the same Scout/Guide scenes in several picture styles (free Cloudflare pictures) and puts them
side by side, so K can pick the style that keeps people's looks right. Used by style-samples.yml."""
from PIL import Image, ImageDraw, ImageFont

from videobot import images
from videobot.styles import NEGATIVE

SCENES = [
    "Low-angle shot of a 1908 Edwardian London street with horse carriages and brick buildings, where three "
    "White British boy Scouts aged about 12, with fair skin and light brown hair, in wide-brimmed khaki hats, "
    "khaki shirts, neckerchiefs, khaki shorts and long socks march with wooden staffs, cheering",
    "Medium shot of a 1920s village in British India beside a big banyan tree, where two Indian boy Scouts "
    "aged about 12, with brown skin and black hair, in khaki shirts, khaki shorts and neckerchiefs, tie a "
    "rope knot together, smiling",
    "Medium shot of a 1910 English meadow, where a White British Girl Guide aged about 13, with fair skin and "
    "a brown plait, in a modest long dark-blue skirt, dark-blue blouse, neckerchief and wide-brimmed hat, "
    "holds a walking stick and a haversack, smiling warmly",
]

STYLES = {
    "1 Anime now": (
        "high quality anime key visual, like a frame from a modern anime film, clean line art, cel shading, "
        "expressive natural faces, correct anatomy with complete hands and arms, soft dramatic lighting, detailed "
        "painted background, modest period-accurate clothing. Anime is only the drawing technique: people's "
        "ethnicity, age and the country, landmarks and buildings must be exactly as described, never Japanese "
        "unless the description says Japan"),
    "2 Anime fixed": (
        "anime-inspired illustration with semi-realistic faces, realistic eye size, true facial bone structure "
        "and skin tone of the people described, clean line art, soft cel shading, detailed painted period "
        "background, modest period-accurate clothing, complete hands and arms"),
    "3 Storybook": (
        "classic illustrated children's storybook painting, ink lines with watercolour and gouache, warm rich "
        "colours, characterful true-to-life faces and proportions, detailed period setting"),
    "4 Graphic novel": (
        "European clear-line comic book illustration, even clean ink outlines, flat bright colours, "
        "semi-realistic proportions and faces, richly detailed period backgrounds"),
    "5 3D film": (
        "3D animated feature film still, stylized but believable characters with natural faces true to the "
        "people described, soft cinematic lighting, detailed period setting, rich colours"),
}


def main():
    font = ImageFont.load_default(size=30)
    cw, ch = 288, 512
    sheet = Image.new("RGB", (cw * len(STYLES), (ch + 44) * len(SCENES)), "white")
    for c, (name, style) in enumerate(STYLES.items()):
        for r, scene in enumerate(SCENES):
            prompt = (f"{scene}. {style}. vertical portrait composition, whole bodies visible, no text"
                      f". Avoid: {NEGATIVE}")
            try:
                img = images._cloudflare(prompt, 7)
            except Exception as e:  # keep going so the sheet still shows the rest
                print(name, r, "failed:", e)
                img = Image.new("RGB", (cw, ch), "grey")
            img.save(f"style-{c}-{r}.png")
            y = r * (ch + 44)
            sheet.paste(img.resize((cw, ch)), (c * cw, y + 44))
            ImageDraw.Draw(sheet).text((c * cw + 8, y + 6), name, fill="black", font=font)
            print("drew", name, r)
    sheet.save("style-samples.jpg", quality=88)


if __name__ == "__main__":
    main()
