`markups.scan` and `ictutils markups scan` read the markups of every PDF under folders and
globs into one SQLite `Store`, several files at a time (`--jobs`), with a time and size limit
per file; a rerun reads only new or changed files, and files that can't be read are recorded
with the reason. `ictutils markups export` and `Store.to_csv`/`to_jsonl` give the punch list
across every file.
