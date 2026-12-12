# Security policy

## Supported versions

ictdesign is before 1.0, and only the latest release on
[PyPI](https://pypi.org/project/ictdesign/) gets security fixes. A fix ships as a new patch
version; see the [changelog](CHANGELOG.md).

## Reporting a vulnerability

Please don't open a public issue, discussion or pull request for a security problem.

Report it privately through GitHub:
[Report a vulnerability](https://github.com/eronlloyd/ictdesign/security/advisories/new)
(the *Security* tab, then *Report a vulnerability*). Only the maintainer sees the report.

If you can't use GitHub, email [info@ictdesign.dev](mailto:info@ictdesign.dev) instead.

Include what you can of:

- the version of ictdesign and of Python, and the optional extras installed;
- the function, file format or command (`ictutils`) involved;
- a small input that shows the problem, such as a file the `.sor` or TOML readers accept;
- what an attacker could do with it.

## What happens next

ictdesign has one maintainer, so responses are best effort. You'll get an acknowledgment, then
the maintainer confirms the problem, prepares a fix in a private fork and publishes a release
with a GitHub security advisory that credits you, unless you ask not to be named. Please keep the
report private until the advisory is published.

## Scope

In scope: the `ictdesign` package and the `ictutils` command, including the readers for
untrusted input (OTDR `.sor` files, JSON and TOML records) and the SVG, PDF, DXF and PNG
writers.

Out of scope: wrong numbers in reference data or calculations that aren't a security problem.
Report those as an ordinary [issue](https://github.com/eronlloyd/ictdesign/issues), with the
source that disagrees. Problems in a dependency (reportlab, ezdxf, Pillow, matplotlib) go to
that project, though a note here is welcome when ictdesign uses it in an unsafe way.
