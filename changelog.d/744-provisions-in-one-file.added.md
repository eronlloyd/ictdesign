One provisions file can hold many standards, each a `[[document]]` with its `[[document.provision]]`
rows: `provisions.dumps_all` writes it, `loads_all` reads its text, and `load_all` reads a folder or
one file, whichever way its documents are split (#744).
