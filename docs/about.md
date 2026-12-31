# About

`ictdesign` is an open source Python library for designing information and communications
technology (ICT) infrastructure as code: the pathways, cabling, optical links, racks, rooms,
power and networks of a building or a data center, and the physical security and A/V systems
that share it.

I'm [Eron Lloyd](https://github.com/eronlloyd), a data scientist that designs ICT infrastructure
for data centers. I started the project and I maintain it. This page is why, and what I hope it
becomes.

<div class="profile" markdown>
![Eron Lloyd, smiling, in glasses and a dark blue polo shirt](images/about/eron-lloyd.webp)
<div markdown>
**[Eron Lloyd](https://github.com/eronlloyd)**

M.S. Data Sci, OSP, DCDC, RCDD, CONA, CONE, CFCE

Creator and maintainer of ictdesign
</div>
</div>

## How it started

When I worked in telecom utility operations, I did ICT engineering with open source tools: Python,
pandas, Jupyter, QGIS, PostGIS, NetBox, LibreOffice, OpenStreetMap, GeoPackage and nmap. My team
and I often outperformed the larger organizations we dealt with, most of which managed all their
infrastructure in spreadsheets, Visio and Google Earth.

Then I moved into consulting in the architecture, engineering and construction (AEC) industry, and
to tools like Autodesk Revit, Navisworks and Bluebeam Revu. I spent all my time on hyperscale data
centers, and none of those tools took ICT design past static geometry on drawings. Revit was the
most frustrating. It didn't treat telecom infrastructure as true systems, the way it does
mechanical, electrical and plumbing, so I couldn't track pathways, cabling and IT equipment the way
an electrical designer tracks equipment and circuits. I built some early tools with pyRevit, but
they were only workarounds, and I soon tired of them.

I knew ICT deserved better. I had plenty of ideas from a decade of experience, but they hadn't
come together until now.

What drives `ictdesign` is both halves of that: how much I enjoyed building my own tools as a field
engineer, and how frustrated I was by the rigid limits of the tools and processes of design
engineering. I wanted to build not just a new tool, but an entire framework for building any tool
you can imagine to improve ICT design.

## What it changes

Most ICT design is still drawings and spreadsheets that people keep in step by hand, with every
document holding its own copy of the same facts. When the design changes, someone has to find every
copy, and the ones they miss are how a cable schedule ends up disagreeing with the elevation it was
drawn from.

`ictdesign` makes the design a model instead, and every drawing, schedule, calculation and
export a function of that model. The full argument is in
[ICT design as code](blog/posts/2026-12-13-infrastructure-as-code.md).

## Who it is for

- **Designers and engineers** who want the calculation, the check and the drawing to come from
  one description. Start with the [overview](intro/overview.md) and the
  [tutorial](intro/tutorial01.md).
- **Developers** building calculators, NetBox plugins, pipelines or training on a tested library
  and [open formats](standards/index.md), in place of their own copy of the rules. The
  [ICT Design Tools](https://ictdesign.tools) website is built this way.
- **Agents**, and the people who direct them, through the [MCP server](howto/mcp-server.md).

## Principles

- **Design as deterministic code.** The same version and the same input give the same drawing,
  byte for byte, so a revision can be tested and reviewed as a diff.
- **One model, many views.** Plans, elevations, schedules, loss budgets and NetBox objects all
  come from the same description, so they can't disagree.
- **Deliver data, and make the documents from it.** A project should hand over a design that can be
  checked, from its requirements to the proof that they were met. That is the library's
  [general objective](roadmap.md#objective-designs-delivered-as-data).
- **Every value has a source.** Each row of [reference data](topics/data.md) names its standard
  or data sheet, and the ones still being checked against it are marked provisional.
- **AI proposes, the library decides.** An agent can write a design; tested code calculates,
  checks and draws it.
- **Open formats.** Designs are saved as versioned [records](standards/records.md) with published
  schemas, so other tools can read them.
- **The engineer is still responsible.** The library checks a design against what it knows. It
  doesn't replace the judgment of the person who signs the drawings.

## My vision

I believe design engineering is facing the same disruption that software engineering has been
through, and that our work will soon begin to shift quickly. Coding by hand in an IDE is giving way
to AI-assisted development. In the same way, AEC work will move on from manual input in spreadsheets
and legacy CAD and BIM applications, and design engineering will become agentic first, directed by
human judgment.

In a nutshell, modeling, clash coordination and sheet markup collapse into one constant stream of
incremental interactions, informed more and more by data from reality capture.

ICT design has many layers that are absent from traditional AEC design, or invisible in it. My hope
is that these advances bring our role to the surface, as the nervous system of every project.

## Where it is going

The first pieces are in place: agents can [design with the library](howto/mcp-server.md), and a
marked-up PDF can be read back as a [punch list](howto/markups.md). Each milestone from here has a
theme. The [roadmap](roadmap.md) has the details and is open for discussion.

| Version | Theme |
| --- | --- |
| 0.7 | A routing engine, outside plant, and security and A/V in the 2D and 3D models |
| 0.8 | Focus, flow and fun: design that stays deterministic in complex models, and agents that coordinate it across disciplines |
| 1.0 | A stable API, and data validated against the standards it cites |

## Take part

I made this an open source project very consciously, to give back to the community and to encourage
you to get involved, even if only to tell me what tools you need.

I'm especially looking for people who value better tools, open source and open data formats,
computational and agentic design, and infrastructure as code. We're going through the same
transformation as software development, so we need people who have learned from that shift and can
help lead our industry through it.

- Say what tools you need, ask a question or share an idea in
  [Discussions](https://github.com/eronlloyd/ictdesign/discussions).
- Report something wrong or missing in an
  [issue](https://github.com/eronlloyd/ictdesign/issues).
- Send a change: the [contributing guide](contributing.md) covers the terms, setup and tests.

Who does what, and how decisions are made, is in
[governance](https://github.com/eronlloyd/ictdesign/blob/main/GOVERNANCE.md). Much of the code is
written by coding agents that I direct and review.

## Credits and license

The project is published as *ictdesign.dev*, by its contributors; the Git history records who
wrote what. The work of others that it draws on, such as its drawing font and hatch patterns, is
credited in the [NOTICE](https://github.com/eronlloyd/ictdesign/blob/main/NOTICE).

The code is under the Apache License 2.0, and the documentation and reference sheets are under
CC BY 4.0. [License](index.md#license) says which covers what. Drawings you make from your own
designs are yours.
