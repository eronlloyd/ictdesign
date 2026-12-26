# About

`ictdesign` is an open source Python library for designing information and communications
technology (ICT) infrastructure as code: the pathways, cabling, optical links, racks, rooms,
power and networks of a building or a data center, and the physical security and A/V systems
that share it. This page is about the project itself: why it exists, what it holds to and where
it is going.

## Why it exists

Servers and networks have been described as code for more than a decade. The physical layer under
them is still mostly designed as drawings and spreadsheets that people keep in step by hand, with
every document holding its own copy of the same facts. When the design changes, someone has to
find every copy, and the ones they miss are how a cable schedule ends up disagreeing with the
elevation it was drawn from.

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
- **Every value has a source.** Each row of [reference data](topics/data.md) names its standard
  or data sheet, and the ones still being checked against it are marked provisional.
- **AI proposes, the library decides.** An agent can write a design; tested code calculates,
  checks and draws it.
- **Open formats.** Designs are saved as versioned [records](standards/records.md) with published
  schemas, so other tools can read them.
- **The engineer is still responsible.** The library checks a design against what it knows. It
  doesn't replace the judgment of the person who signs the drawings.

## Where it is going

Each milestone has a theme. The [roadmap](roadmap.md) has the details and is open for discussion.

| Version | Theme |
| --- | --- |
| 0.7 | A routing engine, outside plant, and security and A/V in the 2D and 3D models |
| 0.8 | Focus, flow and fun: design that stays deterministic in complex models, and agents that coordinate it across disciplines |
| 1.0 | A stable API, and data validated against the standards it cites |

## Take part

- Ask a question or share an idea in
  [Discussions](https://github.com/eronlloyd/ictdesign/discussions).
- Report something wrong or missing in an
  [issue](https://github.com/eronlloyd/ictdesign/issues).
- Send a change: the [contributing guide](contributing.md) covers the terms, setup and tests.

Who does what, and how decisions are made, is in
[governance](https://github.com/eronlloyd/ictdesign/blob/main/GOVERNANCE.md). Much of the code is
written by coding agents that the lead maintainer directs and reviews.

## Credits and license

The project is published as *ictdesign.dev*, by its contributors; the Git history records who
wrote what. The work of others that it draws on, such as its drawing font and hatch patterns, is
credited in the [NOTICE](https://github.com/eronlloyd/ictdesign/blob/main/NOTICE).

The code is under the Apache License 2.0, and the documentation and reference sheets are under
CC BY 4.0. [License](index.md#license) says which covers what. Drawings you make from your own
designs are yours.
