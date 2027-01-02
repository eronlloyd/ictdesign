# Designing an animation

A drawing shows how things are. An animation shows what happens: which cable goes in first, which way the light travels,
what changes when a link comes up. This guide takes one finished drawing to one finished animation, and gives the reason
for each decision on the way.

![Animated: an equipment room with two rows of cabinets. Everything dims but cabinets A2 and B2, a cable draws itself from one to the other through the tray, light runs along it and both link lights turn green, each step with its caption](images/finished.svg)

## Who it is for

Designers, trainers and engineers who have a drawing and somebody to explain it to. You don't need to have animated
anything before. The guide is about what to show, in what order and for how long. Two how-to guides have the tools
themselves: [animate a drawing](../../../howto/animate.md) lists every kind of step, and [explain a design step by
step](../../../howto/explain-in-steps.md) keeps the steps as data.

## The example

One new link joins two cabinets in an equipment room. It is a small job, and it has what most explanations need: a place,
two ends, something that is installed in an order, and a change that shows it works.

| Decision | In this animation | Settled in |
| --- | --- | --- |
| The question it answers | How does the new link get from A2 to B2, and how do we know it works? | [The story first](story.md) |
| What is on the drawing | The room, the cabinets, the tray, the cable, two lights | [The drawing it ends on](drawing.md) |
| What moves | The cable, then light in it. The room doesn't | [Choosing the motion](motions.md) |
| How long it takes | 22 seconds, in four steps and a hold | [Setting the pace](pace.md) |
| Where people look | At one thing at a time | [Leading the eye](attention.md) |

## Contents

**Part 1. Before anything moves**

- 1 · [What motion is for](fundamentals.md): when to animate, when not to, and the words for it.
- 2 · [The story first](story.md): one question, one reader and a script.
- 3 · [The drawing it ends on](drawing.md): less on it, and a name for every part.

**Part 2. Making it move**

- 4 · [Choosing the motion](motions.md): what each kind of motion says.
- 5 · [Setting the pace](pace.md): how long, how far apart, and how long to hold.
- 6 · [Leading the eye](attention.md): arrows, light and the camera, one at a time.

**Part 3. Making it last**

- 7 · [Keeping the steps as data](steps.md): captions, checks, and a design that changes.
- 8 · [Motion that everyone can follow](everyone.md): less motion, no flashes, and words.
- 9 · [Where it plays](outputs.md): a page, a chat, a talk and paper.

**Part 4. The finished animation**

- 10 · [Reviewing it](review.md): a storyboard, and a first draft put right.
- 11 · [The finished animation](finished.md): all of it, in one piece of code.

The [quick reference](quick-reference.md) has the steps, the timings and a checklist on one page.

## How to work through it

Take the pages in order, with Python open beside them:

1. [Install ictdesign](../../../intro/install.md) with the extra for images: `pip install "ictdesign[png]"`.
2. Make a folder, and put [`new-link.json`](../../../blog/files/new-link.json) in it. That is the drawing that the pages
   start from; [page 3](drawing.md) makes it step by step.
3. Run each page's code as you read. To see an animation as a file of your own, give its timeline a name and open the file
   in a browser: `story.save("story.svg")`.
4. Each page ends with something to try. Change one number, save again and look.

Short of time? Read pages 1, 4 and 6, and then the [quick reference](quick-reference.md).

---

© 2027 ictdesign.dev · CC BY 4.0
