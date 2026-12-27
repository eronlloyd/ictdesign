# Releases

What each release changed, for the library and the projects built on it. The
[roadmap](../roadmap.md) has what's planned.

## The ictdesign library

What changed in each version of `ictdesign`, newest first. Minor versions mark milestones, each
with a post on the [blog](../blog/index.md); patch versions carry the work in between. Before
1.0, any minor version may change the API.

<!-- releases: start (written by scripts/changelog.py) -->
- [0.6.2](0.6.2.md) (2027-01-01): Version 0.6.2 finishes what 0.6.1 started.
- [0.6.1](0.6.1.md) (2026-12-26): Version 0.6.1 runs on Python 3.12 and 3.13 as well as 3.14, so it
  installs beside NetBox and in current QGIS.
- [0.6.0](0.6.0.md) (2026-12-20): Version 0.6 takes the design into the building model.
- [0.5.3](0.5.3.md) (2026-12-16): Version 0.5.3 serves the library to AI agents over MCP
  (`ictdesign.api`, `ictdesign.mcp`), with one `Problem` shape for every check and one error base
  class for everything the library rejects.
- [0.5.2](0.5.2.md) (2026-12-13)
- [0.5.1](0.5.1.md) (2026-12-13): OTDR trace files, a `power` package, reference sheets, hybrid
  cables, and channels, racks, assemblies, cross-connects and splice plans as text, and links in
  drawings and PDF sets.
- [0.5.0](0.5.0.md) (2026-12-12): The library is renamed `ictdesign`.
- [0.4.1](0.4.1.md) (2026-12-12): The first API maintenance release after *Connections*, toward an
  API that agents can use as well as people (#289).
- [0.4.0](0.4.0.md) (2026-12-11): The *Connections* milestone: see the [release
  post](https://docs.ictdesign.tools/blog/2026/12/11/0-4-connections/).
- [0.3.2](0.3.2.md) (2026-12-06)
- [0.3.1](0.3.1.md) (2026-12-06)
- [0.3.0](0.3.0.md) (2026-12-05)
- [0.2.0](0.2.0.md) (2026-12-05)
- [0.1.0](0.1.0.md) (2026-12-05): The pathway modules are metric-native and take typed values only;
  URL formats and form handling moved to the website.
- [0.0.1](0.0.1.md) (2026-12-05): First release, mainly to reserve the name on PyPI.
<!-- releases: end -->

Changes waiting for the next version are files in
[`changelog.d/`](https://github.com/eronlloyd/ictdesign/tree/main/changelog.d), collected at
release. All versions together are in
[`CHANGELOG.md`](https://github.com/eronlloyd/ictdesign/blob/main/CHANGELOG.md), which follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and
[Semantic Versioning](https://semver.org/).

## Related projects

An early look at what is being built on the library. The plugins and the shared apps are works in
progress with no numbered release yet; when one has its first, it will be listed here.

| Project | What it is | Releases |
| --- | --- | --- |
| [ICT Design Tools](https://ictdesign.tools) | The website: the library's calculators and drawings in a browser | The site always runs its latest version |
| [NetBox ICT Design](https://github.com/eronlloyd/netbox-ictdesign) | A NetBox plugin for a data center's facilities and optical links | [On GitHub](https://github.com/eronlloyd/netbox-ictdesign/releases) |
| [ictdesign for QGIS](https://github.com/eronlloyd/plantbox-qgis) | A QGIS plugin for outside plant design | [On GitHub](https://github.com/eronlloyd/plantbox-qgis/releases) |
| [ictdesignappkit](https://github.com/eronlloyd/ictdesignappkit) | Shared Django apps for sites built on the library | [On GitHub](https://github.com/eronlloyd/ictdesignappkit/releases) |
