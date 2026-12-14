# Official logos and emblems

Logos and emblems are official artwork: the bot never draws or changes them (WOSM, for example, says its emblem
"should never be reproduced or adapted"). A video shows one only from a file here, unchanged, in a close-up.

To add one, put the official file (PNG with a transparent background is best) in this folder, and add an entry to
`index.json`:

```json
[
  {"name": "World Trefoil", "file": "world-trefoil.png", "keywords": ["trefoil", "wagggs"],
   "backdrop": [30, 110, 220], "source": "https://www.wagggs.org/..."}
]
```

`keywords` are words in a scene description that mean this mark; `backdrop` is the colour behind it.
Only add files the channel is allowed to use.

The two files here (Dec 14) were traced as vectors from K's screenshots of the logos on wagggs.org and scout.org,
without the wording. K: "when you create the image this should be the logo".
