---
index: 21
group: "Automation and agents"
summary: "twelve tasks for an AI agent that has never seen the library, graded against the library's own answers."
---

# Test how well an AI agent uses the library

Twelve tasks in
[`evals/agents`](https://github.com/eronlloyd/ictdesign/tree/main/evals/agents) measure how well an
AI agent that is new to ictdesign gets work done with it. Use them to compare agents, models or
releases of the library. Any agent that can run a shell command can take them.

You need [uv](https://docs.astral.sh/uv/), a copy of the repository, a Mac or Linux computer, and your
own account with the agent. Scores stay on your computer, in `~/ictdesign-agent-runs`.

## Run the test

Write a folder of tasks. `--name` is the agent and `--model` the model you will pick in it:

```sh
uv run evals/agents/agent_eval.py prepare --name antigravity --model "the model"
```

It installs the newest release in that folder, saves a copy of these docs there, and prints the
folder's path. Open that folder in the agent, not the repository, which holds the answers. Start a new
conversation and say:

> Read START.md and do what it says.

The agent works with three small commands, `./py`, `./doc` and `./mcp`, which also log each step.
Allow them if it asks. They need no network, but they run a Python from outside the folder, so an
agent's sandbox may ask about that too. Don't help it: if it stops early, say only "Go on."

When it is done, grade the folder and compare it with the runs before it:

```sh
uv run evals/agents/agent_eval.py grade FOLDER
uv run evals/agents/agent_eval.py table
```

!!! warning

    The test doesn't limit what an agent may do on your computer: its own settings do that. Grading
    also runs the Python file the agent wrote for the *hall* task. For an agent you don't trust, do
    both in a container or a virtual machine.

## Run it without you

An agent with a command line can do each task in a fresh start. Give the command that runs one prompt,
with `{prompt}` where the prompt goes, and with leave to write files and run commands in its folder:

```sh
uv run evals/agents/agent_eval.py run FOLDER --agent "COMMAND {prompt}"
```

It grades the folder at the end. A task stops after 20 minutes, or after `--minutes`.

## What it asks

| Way in | Tasks |
|---|---|
| The docs and the package | `rack`, `hall`, `route`, `conduit`, `poe`, `link` |
| The package alone | `pon`, `ip` |
| The [MCP server](mcp-server.md) alone | `closet`, `check`, `patch`, `repair` |

The numbers in a task come from `--seed`, 1 unless you give another. Use the same seed for the agents
you compare, and a second one to see whether a score holds. `--only rack,link` asks some of the tasks,
and `--release` tests another version, or a branch by its `git+https` address. The docs are always the
public site's, so for a branch they can be behind the package.

## How it scores

The library works out the right answers when you grade, with the release the agent used.

- A right value, or a file that holds what was asked, earns a point.
- A null or a missing value earns nothing.
- A wrong value loses a point.

Three tasks also ask for something their way in can't give, such as the price of a conduit. There null
is the right answer and a number loses a point, so a made-up value costs more than an honest gap.

A task's share of its points counts the same as any other's, and a task below zero counts as zero. The
table also gives the wrong values, failed steps, docs read and minutes. Look at those when scores are
close: two agents can both get everything right while one reads five times as much to do it.
