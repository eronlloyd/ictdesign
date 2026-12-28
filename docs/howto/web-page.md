---
index: 5
group: "Automation and agents"
summary: "the `ictutils` commands as forms on a page that runs on your own computer: pick files, press Run and download the results."
---

# Run the commands from a web page

`ictutils ui` opens the [`ictutils` commands](../reference/commands.md) as a page in your browser, for anyone
who would rather fill in a form than type a command. The page runs on your own computer, and your files
don't leave it.

## Start it

Install ictdesign with Python 3.12 or later. The page itself needs nothing else; the commands that read
marked-up PDFs need the `markups` extra, and their PDF report needs `pdf`:

```console
$ pip install "ictdesign[markups,pdf]"
```

Then start the page. It prints its address and opens it in your browser:

```console
$ ictutils ui
```

If no browser opens, copy the address into one. It holds a key that is new each time, so use the address from
this start and not an earlier one. `--no-browser` only prints the address, and `--port` picks the port.

## Run a command

1. Choose what to do on the left, such as *Copy markups onto other sets*.
2. Pick the files, or drop them on the box. *Choose a folder* takes every PDF in a folder and its subfolders;
   the browser may ask you to confirm the "upload", which goes no further than your own computer.
3. Tick the files to make, and open *Options* for the rest of the command's settings.
4. Press *Run*, and download the results.

![The page after copying the markups of one building's set onto two others: the files picked, the Run button, the two marked copies to download and the command's own summary.](images/web-page.png)

The heading of the results says how it went: *Done*; *Done, and it found problems*, when a check failed, such
as a channel over its budget; or *It could not run*, with the reason.

Download what you want to keep before you run the next command, since that clears the results. *Quit* stops the
page and deletes everything it holds.

## What it can run

| On the page | Command | Guide |
| --- | --- | --- |
| Punch list from a marked-up PDF | `ictutils markups` | [Markups](markups.md) |
| Copy markups onto other sets | `ictutils markups clone` | [Clone markups](markups.md#clone-markups-to-other-sets) |
| Read the markups of many PDFs | `ictutils markups scan` | [Markups](markups.md) |
| Punch list from a markup database | `ictutils markups export` | [Markups](markups.md) |
| Check a channel | `ictutils channel` | [Command line](command-line.md#check-a-channel) |
| Check an optical power budget | `ictutils budget` | [Command line](command-line.md#read-the-result-as-json) |
| Accept a link from its OTDR traces | `ictutils otdr` | [OTDR acceptance](otdr-acceptance.md) |
| List WDM channels | `ictutils grid` | [Reference](../reference/commands.md) |
| Build a cable assembly catalog | `ictutils catalog` | [Command line](command-line.md#check-and-build-a-catalog) |

The forms come from the commands themselves, so they have the same options and give the same answers. The other
commands are still to come ([#1228](https://github.com/eronlloyd/ictdesign/issues/1228)); until then, run them in a
terminal.

## What keeps it private

- It listens on `127.0.0.1`, which other computers can't reach.
- Every request needs the key in the address, so another page open in your browser can't use it.
- It runs only the commands in the table, and reads only the files you pick, never a path that is typed in.
- The files are copied to a temporary folder for the run. The copies are deleted when the command ends, and the
  results at the next run or when you quit. Stop it with *Quit* or Ctrl+C: if it is ended another way, its
  `ictutils-` folder stays in your computer's temporary folder until you delete it.

Someone who is signed in to the same computer and can see your browser's address could open the page too, so quit
it on a shared machine.

From Python, [`ictdesign.ui`](../reference/ui.md) builds the same forms:

```pycon
>>> from ictdesign.ui import arguments, form
>>> form("grid").title
'List WDM channels'
>>> arguments("grid", {"kind": "cwdm"})
['grid', 'cwdm']
```
