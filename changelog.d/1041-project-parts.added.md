A project can keep its own copy of the catalog parts it was designed with:
[`spaces.project_parts`](https://www.ictdesign.dev/reference/spaces/project_parts/). It may change a
value in its copy when it gives a source, `check` says what the catalog has changed since, and
`update` takes that in without losing the project's own values. The parts save as the record
`project-parts` (#1041)
