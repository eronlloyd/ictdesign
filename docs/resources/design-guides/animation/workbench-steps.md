# Steps and time in the workbench

Marks say what happens. The list beside the drawing says in what order, for how long and with which words. This page sets those, and checks
the result against [the pace](pace.md) that this guide asks for.

![One step in the list: Play from here and Delete, then its two arrows, each with a box for seconds, Set and Remove. Under it the step is being edited: its name, its caption and the pause after it](images/wb-step.png)

## The step's own controls

| Control | What it does |
| --- | --- |
| **Play from here** | Plays from the start of this step |
| **Up**, **Down** | Moves the whole step, with its caption and its marks |
| **Delete** | Takes the step out. Undo brings it back |
| **Seconds**, **Set** | How long one action takes. *usual* is the library's own time for it |
| **Remove** | Takes one action out |
| **Edit the step** | Its name, its caption and the pause after its last action |
| **Add a step** | A new step at the end, with a name and a caption |

The colored bar marks the step that the slider is in. That is also the step a new mark goes to.

## Where a mark lands

A mark goes in at the moment the slider shows, after the actions that have begun by then. That gives two habits:

- **To add at the end of a step**, drag the slider to the end of that step first.
- **To put something between two actions**, play, stop between them, and draw.

To start a new step, add it in the list, move the slider into it, and then draw. A step with a caption and no marks is fine: it is time
to read and look.

## Order of work

1. Add the steps with their captions, from [your script](story.md#write-it-as-sentences). Nothing moves yet, and you can already play it and
   read along.
2. Go to each step and add its marks.
3. Play it all. Change the seconds of what feels slow or rushed.
4. Set the pauses last, when the captions are final.

## Does every caption get its time?

This guide gives a caption one second, and a third of a second for each word. The workbench doesn't check that for you. Here is the finished
file of these pages, [`link-racks-animated.ict`](../../../blog/files/link-racks-animated.ict), as it came out of the workbench with every pause
left as it was:

```pycon
>>> from ictdesign import package
>>> from ictdesign.design import cross_connect
>>> from ictdesign.draw.sequence import moments
>>> made = package.load("link-racks-animated.ict")
>>> racks, story = cross_connect(made.only("design")).drawing(), made.only("sequence")
>>> # How long each step lasts, beside what its caption needs
>>> def reading(story):
...     for step, m in zip(story.steps, moments(story, racks)):
...         needs = 1 + len(step.caption.split()) / 3
...         print(f"{step.name}: {m.end_s - m.start_s:.1f} s, needs {needs:.1f} s")
>>> reading(story)
Ends: 2.7 s, needs 3.3 s
Cable: 7.0 s, needs 4.0 s
Switch: 3.3 s, needs 4.0 s
Whole: 2.7 s, needs 3.7 s
```

<!-- output: none (these are its times; page 9 plays it) -->

Three of the four are too short. A new step pauses 1.5 s after its last action, which is enough for a few words and no more. Open **Edit the step**
and give Ends and Switch a pause of 2.2 s, and Whole one of 2.5 s. The same change as data:

```pycon
>>> from ictdesign.draw.directing import edit
>>> # Longer pauses, in seconds, for the three that are short
>>> pauses = {"Ends": 2.2, "Switch": 2.2, "Whole": 2.5}
>>> better = edit(story, [{"op": "change-step", "name": n, "pause_s": s} for n, s in pauses.items()])
>>> reading(better)
Ends: 3.4 s, needs 3.3 s
Cable: 7.0 s, needs 4.0 s
Switch: 4.0 s, needs 4.0 s
Whole: 3.7 s, needs 3.7 s
```

## Undo

**Undo** and **Redo** over the list take back changes to the animation, yours and your agent's alike, up to a hundred of them. The design has an
undo of its own on its own page, so taking back a step never moves a rack.

## When the design changes

Steps name their parts. Move a switch and its arrow goes with it. Take the switch out, and the page says which step has lost its part and
leaves that action out until you change the step. The rest still plays.

The captions are your words, and nothing checks those. After every change of the design, read them once.

## Less motion

If your system asks for less motion, the page doesn't play. The slider shows each moment as a still, and every tool works as before. It is also a good
way to check that [each moment makes sense standing still](everyone.md).

## Limits

An animation can have 100 steps, 500 actions and 10 minutes. This guide's own advice is [10 to 30 seconds](pace.md).

## Try it

- Write the four captions of your own story as four steps, with no marks. Play it. Does it hold together?
- Set **Seconds** of an arrow to 3. Is it clearer, or only slower?

---

© 2027 ictdesign.dev · CC BY 4.0
