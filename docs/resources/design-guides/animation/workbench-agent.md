# With your agent

Some things are quicker to say than to draw, and some have no button. This page hands those to an AI agent, and keeps the choices of taste with you.

!!! note "Where an agent can join"

    The workbench has no AI of its own. Your agent joins over [MCP](https://modelcontextprotocol.io), from the same computer as a workbench
    that runs there. On the tools site an agent can't join yet.

## Tell it what to change

Go to the moment you mean, type under the drawing and press **Send**:

![The drawing at 4.0 seconds, in the step Cable. In the line under it stands: show the cable going in here, then light in it](images/wb-tell.png)

The note goes into the list, and a numbered pin shows where it belongs. To pin it to a place, use the **Note** tool and click there.

![Note 1 in the list, at 4.0 s in the step Cable, with the words of the request, a line to reply and a Close button. Its pin is on the drawing](images/wb-note.png)

You don't have to describe the scene. Along with your words, the agent gets the step, the moment, the part that it is about and the piece of the drawing you were
looking at, and it can look at the frame itself. So *this*, *here* and *slower* are enough:

| Say | It can |
| --- | --- |
| "Slower" | Lengthen the action that plays then |
| "Do the switches first" | Reorder the actions, or the steps |
| "Draw the cable in here" | Add `draw_in` on the cable you clicked |
| "Everything else should step back" | Add `spotlight` |
| "Shorter captions" | Rewrite them, and shorten the pauses |
| "The lights go green last" | Add `set_state`, if the drawing has lights |

## Choose between options

A plain request is simply done. Where taste decides, the agent can offer up to four ways. They play side by side, on one slider:

![Two options from the agent at the same moment. In Run it, then light it, the cable is partly drawn. In Light it only, everything but the cable is dimmed. Each has an Accept button, and under both are Play, a slider, a box for a note and Decline both](images/wb-options.png)

- Stop where they differ and compare that moment, as here at 4.8 s.
- **Accept** makes the change. Undo takes it back, like any other.
- **Decline**, with a word on why, sends the agent back with something to go on.
- If the animation has changed since, the options can't be accepted any more. Ask for new ones.

## Settle the notes

When the agent has answered a note, it is marked **Done, for you to check**. Play that step. Then **Close** it, or **Send back** with what is still wrong. The
agent can't close your notes.

## What the agent can add

These are all the actions. The first five you can also draw yourself:

| Action | It shows |
| --- | --- |
| `point_at`, `ring`, `label` | An arrow, a ring, a name |
| `travel`, `tour` | A part along a path, and with words at its stops |
| `zoom` | The camera |
| `draw_in` | A line that draws itself, such as a cable |
| `slide_in` | A part that comes into its place |
| `flow` | Light along a line |
| `spotlight` | The rest dims |
| `show`, `hide` | A part appears or goes |
| `set_state` | A lamp, a door or a port changes |
| `pulse` | A part blinks a few times |

Actions can also start together and wait before they begin, which the page shows but has no button for. [Choosing the motion](motions.md) says which to ask for.

## What it uses

For your own agent's instructions, or if you are writing one:

| Tool | For |
| --- | --- |
| `read_animation` | The steps, when each plays, the parts by id, the notes |
| `see_animation` | A picture of any moment, also of an option |
| `edit_animation` | Changes, all or none, with the revision they were made on |
| `propose_animation` | Up to four options, each with a label, a reason and its changes |
| `undo_animation` | The last change back |
| `mark_done` | Answer a note, for you to check |
| `wait_for_person` | Wait for what you do next |

The changes are those of [`draw.directing`](../../../reference/draw/directing.md). This is the option accepted above, as the agent sent it:

```pycon
>>> from ictdesign import package
>>> from ictdesign.design import cross_connect
>>> from ictdesign.draw.directing import edit
>>> from ictdesign.draw.sequence import Sequence, Step, timeline
>>> racks = cross_connect(package.load("link-racks.ict").only("design")).drawing()
>>> caption = "The cable goes in, and light runs along it."
>>> before = Sequence("New link", (Step("Cable", caption),))
>>> cable = ["cable:FP-A2:front:11>FP-B2:front:11"]
>>> # Run the cable first, then the light
>>> draw = {"do": "draw_in", "parts": cable, "for_s": 2.5}
>>> light = {"do": "flow", "parts": cable, "for_s": 3}
>>> after = edit(before, [{"op": "add-action", "step": "Cable", "action": a} for a in (draw, light)])
>>> accepted = timeline(after, racks).svg()
```

<!-- output: accepted as wb-accepted.svg -->
![Animated: the cable draws itself from panel FP-A2 to FP-B2, then light runs along it, over the caption The cable goes in, and light runs along it](images/wb-accepted.svg)

## Ask for the story, not for effects

A good first request to an agent is the work of [the story page](story.md):

> Read the design and its animation. Explain to a building owner how the new link gets from A2 to B2, in four steps of one sentence each. Only
> the cable moves. End on the whole drawing. Look at each step's last moment before you tell me it is ready.

It names the reader, the question, the length and what may move. Then go through the result with [the review](review.md), as you would with your own.

## What goes wrong

**Nothing happens after Send.** An agent hears from the workbench only while it waits for you. Ask it, in its own window, to handle your notes until you say stop.

**It adds too much.** An agent likes to use everything it has. Say what should stand still.

**A caption cites a clause.** Check it before you send the film. A caption looks like a fact.

## Try it

- Send "slower" at two different moments. Did it change the action you meant?
- Ask for two options for the same step, one of which has no motion at all.

---

© 2027 ictdesign.dev · CC BY 4.0
