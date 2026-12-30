---
date: 2026-12-17T09:00:00
authors:
  - eronlloyd
categories:
  - New features
slug: mcp-server
description: "ictdesign-mcp serves the library to AI agents over MCP: an agent proposes a design as text or a design document, and the library checks it and says what to change."
tags:
  - cabling
  - spaces
---

# New feature: design with an agent, checked by the library

An AI agent can write a cable schedule or a rack elevation in seconds. Whether it is right is
another matter: a duplex cord landed on one port, a rack type that doesn't exist, a device
sitting on top of another. With 0.5.3 the library serves its checks to agents over the
[Model Context Protocol](https://modelcontextprotocol.io). The agent proposes, the library
verifies against its data and the standards it cites, and every problem comes back with what
to change, so the agent can fix its own work before a person reviews it.

<!-- more -->

!!! note "About the examples"

    Every code block in this post runs as a test each time the documentation is built, so the
    output you see is what the library returns today. The server comes with 0.5.3:
    `pip install "ictdesign[mcp]"`.

## Who it's for

ICT designers who use an agent to draft cabling and rack layouts, and developers who build
design tools on top of an agent. The same functions serve a web API or a script, so a team
can put an agent, a form and a pipeline on one set of checks.

## Three layers

- [`ictdesign.api`](../../reference/api.md): the library as plain functions over JSON. Text
  and plain data go in; a dict with `ok` and `problems` comes out.
- [`ictdesign.design`](../../reference/design.md): a whole design (spaces, racks, devices
  and cables) as one versioned JSON document with a
  [JSON Schema](../../schemas/design-1.schema.json). Every edit gives a new revision.
- [`ictdesign.mcp`](../../reference/mcp.md): the `ictdesign-mcp` server, over stdio, with
  twelve read-only tools, the data tables, schemas and the identifier and polarity rules as
  resources, and two prompts.

## A problem an agent can act on

A line that does not read says where and how to fix it:

```pycon
>>> from ictdesign import api
>>> # What an agent sends: a cross-connect with a mistake
>>> r = api.cross_connect("""
... rack A, generic-4-post-42u
... U40 FP-A1, fiber-enclosure-1u
... U38 FP-A2, fiber-enclosure-1u
... FP-A1 1 to FP-A2 1, lc-lc-duplex-om4-2m
... """)
>>> # The first problem that comes back
>>> p = r["problems"][0]
>>> # The line it is on, and how to fix it
>>> r["ok"], p["line"], p["hint"]
(False, 4, 'Land it on 2 ports, as 1-2.')
```

## A design, step by step

The agent starts a design with `design_edit` and passes the design it gets back to its next
call. The server keeps nothing between calls, so every step can be replayed:

```pycon
>>> from ictdesign import api, design, serialize
>>> # Build a design in steps
>>> r = api.design_edit(
...     None,
...     [
...         {"op": "add-space", "name": "TR-1"},
...         {"op": "add-rack", "name": "A", "rack_type": "generic-4-post-42u", "space": "TR-1"},
...         {"op": "add-rack", "name": "B", "rack_type": "generic-4-post-42u", "space": "TR-1"},
...         {
...             "op": "place",
...             "rack": "A",
...             "device_type": "fiber-enclosure-1u",
...             "position": 40,
...             "name": "FP-A1",
...         },
...         {
...             "op": "place",
...             "rack": "B",
...             "device_type": "fiber-enclosure-1u",
...             "position": 40,
...             "name": "FP-B1",
...         },
...         {"op": "connect", "line": "FP-A1 1-2 to FP-B1 1-2, lc-lc-duplex-om4-2m"},
...     ],
... )
>>> # It worked, and this is revision 7
>>> r["ok"], r["design"]["revision"]
(True, 7)
>>> # Draw the design
>>> d = design.cross_connect(serialize.from_dict(r["design"])).drawing()
```

<!-- output: d as mcp-row.svg -->
![Racks A and B front elevations, each with a fiber enclosure at U40, and a duplex OM4 cord from ports 1 and 2 of FP-A1 to ports 1 and 2 of FP-B1](../images/mcp-row.svg)

If an edit can't apply, none of them do, and the problem names the edit. If the design has
a problem, it names the field by its path in the document, such as `racks[0].devices[2]` or
`cables[1]`.

## Safe by design

The server runs as a subprocess of the client over stdio and listens on no port. No tool
reads or writes a file, opens a connection or keeps state, inputs are capped, and nothing is
evaluated. A design that passes meets the rules the library encodes, with their sources; an
engineer still reviews it.

## Measured, not assumed

An evaluation set of design tasks comes with the server: a row of racks, a breakout trunk, a
fault to find, a link budget and an address plan. Each has a known-good solution and what the
result must show, and a script grades an agent's calls against the library's own checks.

## Learn more

- [Design with an agent through MCP](../../howto/mcp-server.md): connect a client, build a
  design, test the server and the security notes.
- [Write cabling and racks as text](../../howto/text.md): the text forms the tools read.
- Reference: [`ictdesign.api`](../../reference/api.md), [`ictdesign.design`](../../reference/design.md)
  and [`ictdesign.mcp`](../../reference/mcp.md).
