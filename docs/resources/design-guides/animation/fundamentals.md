# What motion is for

This page settles whether a drawing should move at all, and gives the words that the rest of the guide uses.

## The same link, twice

Here is the finished drawing. It shows where the new link runs, and a reader can study it for as long as they like:

```pycon
>>> from ictdesign.draw.store import load
>>> scene = load("new-link.json").drawing
```

<!-- output: scene as still.svg -->
![A plan of an equipment room: two rows of three cabinets, a tray over them, and a cable through the tray from cabinet A2 to cabinet B2](images/still.svg)

And here is how the link gets there. The drawing is the same, and now it has an order:

```pycon
>>> from ictdesign.draw.animate import Timeline
>>> # The cable is run, its length appears, light goes through, the lights turn green
>>> story = (
...     Timeline(scene)
...     .draw_in("cable", for_s=2.5)
...     .show(layer="cabling/labels")
...     .flow("cable", for_s=2, color="#ffd23f")
...     .set_state("light:*", state="up", label="Link up")
... )
>>> svg = story.svg()
```

<!-- output: svg as moving.svg -->
![Animated: in the same room, a cable draws itself from A2 through the tray to B2, its length appears, yellow light runs along it twice and the lights on both cabinets turn green](images/moving.svg)

The still answers **where**. The animation answers **in what order** and **what changes**. If your question is "where",
stop here and send the still.

## The one rule

Researchers who study animated graphics put it as two principles: the motion should **match** the thing it stands for, and
people should be able to **take it in**. So:

- **Motion has to mean something.** A cable draws itself along its route because that is how it is pulled. A cabinet
  that spins into place says nothing, and people will wonder what it meant.
- **Motion has to be slow and simple enough to follow.** A moving picture is gone before anybody can check it. Everything
  in Part 3 is about this.

The same research found that breaking a change into stages helps, and that too many stages make it worse. Four good steps
beat twelve small ones.

## When to animate

| The question | Animate? | Why |
| --- | --- | --- |
| In what order is it built or connected? | Yes | The order is the answer |
| Which way does light, power or air go? | Yes | Direction is hard to see in a line |
| What changes when it fails, or comes up? | Yes | Before and after in one place |
| Where is this detail in the whole? | Often | The camera goes from one to the other |
| Where does everything go? | No | A plan, and time to read it |
| How many, how long, how much? | No | A table or a chart |
| What do I build from? | Never | A sheet with a revision, on paper or as a PDF |

## Words to know

![A line of time from 0 to 11 seconds with a bar for each part: a tray that is there all the time, an arrow, a cable that is drawn in, lights that change state, and a caption. A dashed line marks one moment, and the last two seconds are the hold](images/anatomy.svg)

| Word | Meaning |
| --- | --- |
| **Part** | Something on the drawing that a step can name: a cabinet, a cable, a light |
| **Step** | What some parts do, when they start and how long they take |
| **Timeline** | All the steps, on one line of time |
| **Moment** | The drawing as it is at one time. Every moment is a drawing of its own |
| **Hold** | How long the finished drawing stays before the animation starts again |
| **Ease** | How a movement speeds up and slows down on its way |
| **Callout** | An arrow, a ring, a label or a caption. It comes, helps and goes |
| **Camera** | What part of the drawing is in view |
| **Still** | One moment kept as a picture, for paper and for people who want no motion |

In code, a [`Timeline`](../../../reference/draw/animate.md) holds the drawing and its steps, and each step starts when the one before
it ends:

```pycon
>>> # When the last step ends, and how long one run takes with its hold
>>> f"{story.end_s:.1f} s, {story.duration_s:.1f} s"
'4.9 s, 6.9 s'
```

## What goes wrong

**It moves because it can.** The logo slides in, the title fades, the cabinets bounce. By the time the cable comes,
people have stopped looking for meaning in what moves. For each thing that moves, ask what would be lost if it stood still. If the
answer is nothing, it stands still.

## Try it

- Play the animation above, look away, and say what happened. Then do the same with the still. What did each one tell you?
- Change `for_s=2.5` to `0.5` and then to `8`. Which one would you let a colleague see?

## Sources

The two principles are Tversky, Morrison and Betrancourt's *congruence* and *apprehension*, as Heer and Robertson set them out for
moving charts in [Animated Transitions in Statistical Data
Graphics](https://homes.cs.washington.edu/~jheer/files/2007-AnimatedTrans-InfoVis.pdf) (2007). The findings on stages are from their
experiments. They tested charts and not floor plans, so treat them as good advice here and not as proof.

---

© 2027 ictdesign.dev · CC BY 4.0
