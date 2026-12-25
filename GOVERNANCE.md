# Governance

ictdesign is published as **ictdesign.dev**. This page says who does what and how decisions
are made. It will change when the project has more than one maintainer.

## Roles

- **Contributors** open issues, discussions and pull requests. Anyone can be one; the
  [contributing guide](docs/contributing.md) says how.
- **Triagers** label, assign and close issues and discussions, and approve CI runs for
  outside pull requests. They don't merge.
- **Maintainers** review and merge pull requests in the areas `.github/CODEOWNERS` gives them,
  and take part in releases. A maintainer is invited by the lead maintainer after a run of
  good contributions and reviews in an area.
- **The lead maintainer** (GitHub `@eronlloyd`) sets the roadmap, cuts releases, holds the
  publishing rights on PyPI and the ictdesign.dev domain, and makes the final call when a
  discussion doesn't settle a question.

Today the lead maintainer is the only maintainer, and much of the code is written by coding
agents that the lead maintainer directs and reviews. Their pull requests follow the same rules
and checks as anyone else's.

## Decisions

- Most decisions are made in the issue or pull request they concern: propose, discuss, and
  the reviewer or the lead maintainer decides.
- Larger ones (a new package, a public API change, a new runtime dependency, a change to the
  licenses or to this page) start as an issue labeled `enhancement` with the options written
  out, and are recorded in that issue when made.
- The plan is public: [milestones](https://github.com/eronlloyd/ictdesign/milestones) say
  what each version will ship, and the [roadmap](docs/roadmap.md) says where the project is
  going.

## Communication

- [Discussions](https://github.com/eronlloyd/ictdesign/discussions) in this repository:
  questions and ideas, for every ictdesign.dev project.
- [Issues](https://github.com/eronlloyd/ictdesign/issues): work to be done.
- Security problems: privately, as [SECURITY.md](SECURITY.md) explains.
- Code of Conduct reports: [info@ictdesign.dev](mailto:info@ictdesign.dev), as the
  [Code of Conduct](CODE_OF_CONDUCT.md) explains.

## Repositories

| Repository | Takes outside pull requests |
| --- | --- |
| [`ictdesign`](https://github.com/eronlloyd/ictdesign) (the library) | Yes |
| [`ictdesignappkit`](https://github.com/eronlloyd/ictdesignappkit) (web app kit) | Yes |
| `ictdesigntools` (the tools site) | Not yet: private until it is opened |
| `ictdesigntraining` (course content) | No: private |
| `netbox-optical`, `netbox-facilities`, `qgis-ictdesign`, `plantbox-gpkg` | Not for now |

## Licenses

Code is licensed under the [Apache License 2.0](LICENSE); documentation text and generated
reference sheets under CC BY 4.0 ([docs](LICENSE-docs.md), [sheets](LICENSE-sheets.md)).
Contributors keep the copyright in their work and license it on those terms by signing off
their commits under the Developer Certificate of Origin. Changing these terms is a decision
for the lead maintainer, made in a public issue first.
