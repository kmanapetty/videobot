"""What wins views and subscribers on the Brain channel ("Brain Bites"), used as the default for its videos.

Taken from the channel's own numbers on 15 Dec 2026 (scripts/channel_stats.py, .github/workflows/channel-stats.yml):
- The top five (about 900 to 1,200 views each) were "What really causes brain freeze", "The 10% brain myth",
  "Your brain is a tiny energy thief", "Your brain is deleting this video" and "Why hunger turns you into a
  grump". All are an everyday feeling or a famous myth, spoken to "you", and 34 to 39 seconds long.
- Videos over 50 seconds stayed around 100 to 400 views. Off-topic ideas (a meteor shower, saving money) got
  2 to 14 views. A mascot with a name ("Tabby explains") got 126.
- About 1 new subscriber per 700 views and almost no comments, so every video now ends by asking viewers one
  quick question and promising more of the same.
- K asked (15 Dec 2026) for a cartoon brain in every Brain video, next to the story's other objects. The
  early top videos had one.
Change these rules when newer numbers say otherwise (run the "Channel stats" workflow).
"""

BRAIN_SECONDS = 38  # the winners were 34 to 39 seconds; Shorts that are watched to the end get shown more

PLAYBOOK = """
BRAIN CHANNEL PLAYBOOK (what gets this channel its views and subscribers; follow it closely):
- Angle: turn the topic into an everyday thing the viewer has felt themselves (brain freeze, being hangry,
  forgetting why you walked into a room, words stuck on the tip of your tongue) or a famous myth to bust
  (the "10% of your brain" myth). Talk straight to the viewer: "you" and "your brain".
- Hook: the first sentence names that feeling or myth and promises a surprising answer, in under 10 words
  (for example "Brain freeze isn't happening in your brain!"). No slow set-up, no greeting.
- Keep it tight: about {seconds} seconds. Give the real answer by the middle, then one extra surprising
  detail, then the payoff. Cut anything that doesn't move the story.
- No named mascot and no "X explains" framing: the character is just the thing in the story.
- A brain in every video (K's choice, 15 Dec 2026): besides the main character (a game controller, a coin,
  a sleepy cat...), a cute cartoon brain in its natural pinkish-grey colour takes part in the story, like the
  video-game video where the controller and the brain shared the scenes. Show it in the hook scene and in
  at least half of the other visuals, reacting or doing something (watching, cheering, sweating, lighting
  up), always with the same short look. If the main character already IS the brain, that's fine too.
- Ending (this replaces the "only one call to action" rule above): the last scene asks the viewer ONE quick,
  easy question about their own life that fits the topic ("When did this last happen to you?"), then the
  friendly subscribe line promising more of the same ("Subscribe for a new brain fact like this every day!"
  or similar, worded freshly). Keep both short.
- The description ends with that same question, so viewers answer it in the comments.
"""


def prompt_note(seconds: int = BRAIN_SECONDS) -> str:
    return PLAYBOOK.replace("{seconds}", str(seconds))
