# Setting the pace

This page settles the numbers: how long each step takes, how far apart parts start, and how long the end stays. Most first
drafts are too fast, because the person who made them knows what is coming.

## Time to read

Captions set the pace more than motion does. Subtitles on television are a good measure, because people read them while
they look at something else. The BBC's guidelines ask for 160 to 180 words a minute, which is at least a third of a second
for each word. People also have to find the caption and look back at the drawing, so this guide adds a second:

```pycon
>>> captions = (
...     "Two rows of cabinets, and one tray between them.",
...     "The new link joins A2 and B2.",
...     "Its cable follows the tray, 9.8 m from end to end.",
...     "Light gets through, and both lights turn green.",
... )
>>> def reading_s(text):
...     """How long a caption has to stay: a third of a second a word, and one to find it."""
...     return 1 + len(text.split()) / 3
>>> [round(reading_s(c), 1) for c in captions]
[4.0, 3.3, 4.7, 3.7]
>>> # The whole animation can't be shorter than this
>>> round(sum(reading_s(c) for c in captions), 1)
15.7
```

That is the **shortest** a step can be. Where the motion takes longer, the step is longer.

## Time to move

These are the guide's own starting points. Change them when you have watched your own animation with somebody who hasn't seen
it:

| What happens | Seconds | Because |
| --- | --- | --- |
| A part or a label fades in | 0.3 to 0.5 | It is a small thing, and nobody has to follow it |
| A part slides into place | 0.6 to 1 | The eye has to follow it |
| A line is drawn across the whole drawing | 2 to 3 | People trace the route with it |
| The camera moves | 1 to 2 | Faster, and they lose where they are |
| Light runs along a line, each time | 1 to 1.5 | At least twice, because the first is a surprise |
| A callout stays | 1.5 and its reading time | It has to be seen first, then read |
| The end stays before it starts again | 2 to 4 | It is the picture to remember |

The whole animation: 10 to 30 seconds on a page. A longer story needs a person who talks over it, or a player that stops
after each step.

## Speeding up and slowing down

Things in the world don't start at full speed. `ease` says how a step gets going and comes to rest:

```pycon
>>> from ictdesign.draw import Circle, Drawing, Line, Meta, Rect, Text
>>> from ictdesign.draw.animate import EASES, Timeline
>>> # One dot for each ease, all with the same way to go in the same time
>>> race = Drawing(view=(0, 0, 200, 72), title="Four eases")
>>> _ = race.add(Rect(*race.view, fill="#ffffff"))
>>> for n, name in enumerate(EASES):
...     y = 10 + 15 * n
...     _ = race.add(
...         Text(4, y, name, 4.2, color="#0e2a47", anchor="start"),
...         Line(50, y, 190, y, stroke="#c9d3de", width=0.6),
...         Circle(190, y, 4, fill="#1b64be", meta=Meta(name)),
...     )
>>> _ = race.add(Text(198, 70, "© 2027 ictdesign.dev · CC BY 4.0", 2.6, color="#52514e", anchor="end"))
>>> # They start together: at_s=0.5 for each
>>> run = Timeline(race)
>>> for name in EASES:
...     _ = run.slide_in(name, dx=-140, at_s=0.5, for_s=2.5, ease=name)
>>> svg = run.svg()
```

<!-- output: svg as eases.svg -->
![Animated: four dots run along four lines and arrive together. The linear one keeps its speed, ease-in starts slowly, ease-out ends slowly and ease-in-out does both](images/eases.svg)

- **`ease-in-out`** is the usual one, and right for nearly everything that starts and stops.
- **`linear`** is for things that don't stop: light in a fiber, air in a duct. `flow` always uses it.
- **`ease-out`** is for what comes into view at speed, and **`ease-in`** for what leaves.

## One after another

`each_s` starts the parts of one step one by one. It says that they belong together, and it shows how many there are:

```pycon
>>> # Three rows of ten cabinets, and how far apart each row's cabinets start
>>> gaps = {
...     "all": (0.0, "0 s: together"),
...     "ripple": (0.1, "0.1 s: a row"),
...     "count": (0.6, "0.6 s: ten"),
... }
>>> ten = Drawing(view=(0, 0, 200, 84), title="One after another")
>>> _ = ten.add(Rect(*ten.view, fill="#ffffff"))
>>> for n, (name, (_, words)) in enumerate(gaps.items()):
...     y = 6 + 25 * n
...     _ = ten.add(
...         Text(4, y + 8, words, 4.2, color="#0e2a47", anchor="start"),
...         *(Rect(60 + 13 * i, y, 11, 16, fill="#6b7785", meta=Meta("", name)) for i in range(10)),
...     )
>>> _ = ten.add(Text(198, 82, "© 2027 ictdesign.dev · CC BY 4.0", 2.6, color="#52514e", anchor="end"))
>>> steps = Timeline(ten)
>>> for name, (each_s, _) in gaps.items():
...     _ = steps.show(kind=name, each_s=each_s).wait(1)
>>> svg = steps.svg()
```

<!-- output: svg as one-by-one.svg -->
![Animated: ten cabinets appear in three rows. In the first all come together, in the second they come as a quick ripple, and in the third one at a time, slowly enough to count](images/one-by-one.svg)

- **0 s**: one thing that has ten parts.
- **About 0.1 s**: a row, built from one end. This is the one to use most.
- **0.5 s and more**: ten things. People start to count, so let it matter how many there are.

With forty cabinets, even 0.1 s takes four seconds. Divide the time you have by the number of parts.

## What goes wrong

**Nothing ever rests.** The next step starts while people are still reading the last one. Put a pause after each step. It looks
long to you and right to everybody else.

**Too slow all over.** After a first draft that was too fast comes one where every fade takes two seconds. Small things
stay quick. Give the time to the one step that matters most, here the cable.

## Try it

- Set the cable's step on [page 1](fundamentals.md) to `ease="linear"`. Does it look pulled, or printed?
- Read your own captions aloud with a stopwatch. Is `reading_s` about right for you? Then it is too fast for somebody
  who reads in their second language.

## Sources

The reading speed is the BBC's recommendation for subtitles, 160 to 180 words a minute, as given in this [copy of its
subtitling guidelines](https://clevercast.com/bbc-subtitling-guidelines). The extra second and the table of times are the
guide's own.

---

© 2027 ictdesign.dev · CC BY 4.0
