# Troubleshooting

Find the message you got in the first column. If it isn't here, search the
[issues](https://github.com/ChickenWorks/exploderino/issues) or open a new one.

| Message | Cause and fix |
|---|---|
| `… already exists (use --force to overwrite)` | Implode's default output is usually the original. Pass `-o new.pptx`, or `--force`. |
| `directory is not empty (use --force to replace it)` | Already exploded. `--force` starts again (discarding edits), or use `-o`. |
| `refusing to replace a directory that was not created by exploderino` / `directory was not created by exploderino` | The path is an unrelated directory. Choose another. |
| `no .exploderino.json found` / `damaged manifest` | Not the top-level exploded directory, or its manifest was edited or merged badly. Restore it from version control, or explode again. |
| `-o/--output only works with a single input` | Several inputs were given with `-o`. Run one command per input, or leave out `-o`. |
| `exists and is not a directory` | The explode output path is a file. Choose another with `-o`. |
| `only ZIP-based documents can be round-tripped` | `verify` doesn't support legacy OLE files, which can't be imploded. |
| `entry is encrypted` | The ZIP archive itself is password-protected, which documents don't use. Extract it with a ZIP tool first. |
| `is a directory; choose an output file with -o` | The default output path is taken by a directory. Pass `-o`. |
| `XML is no longer well-formed` / `new part is not well-formed XML` | An edit broke the XML. `xmllint --noout <file>` finds the line. |
| `content cannot be represented in the part's encoding` | An edit added characters the part's original encoding can't hold in a name, comment or processing instruction. |
| `refusing to pack a symbolic link` | Replace the link with a real file, or remove it. |
| `not a ZIP-based or OLE document` / `corrupt ZIP container` / `cannot read '…'` | Not a supported document, or damaged. |
| `unsupported compression method …` | The archive uses compression that documents don't (such as bzip2 or LZMA). Re-save it in the application. |
| `damaged OLE file: …` | A legacy file is damaged or isn't really an OLE file. |
| `not a regular file` | The exploded directory contains a named pipe or other special file. Remove it. |
| `the manifest's source name … isn't a plain document name` | The manifest names a path or dotfile as the original document. Choose the output with `-o`. |
| `is a symbolic link; choose another output directory` | Explode won't write through a symbolic link. Use the real path. |
| `the replaced directory could not be deleted completely` | A warning: the new directory is in place, but part of the old one (for example a read-only subdirectory) was left at the path shown. Delete it yourself. |
| `duplicate entry in archive (names collide on disk)` / `collides with another entry on disk` / `unsafe entry name` | Names that would overwrite each other or escape the directory. Can't be exploded safely. |
| `document inflates beyond the … byte limit (--max-size)` | Very large, or many large embedded documents. Raise `--max-size` if you trust the file. |
| `legacy OLE files need the optional 'olefile' package` | Install with the `[ole]` extra. |
| `OLE containers are exploded read-only` | Convert legacy files to the modern format first. |
| `password-protected document: …` / `password-protected Office file: …` | Remove the password in LibreOffice or Office first. |
| `DRM-protected EPUB: …` / `possibly DRM-protected: …` | The book's content is, or may be, encrypted and unreadable. |
| `could not read META-INF/…, so encrypted parts cannot be detected` | The document's own manifest is damaged. Treat the content with care. |
| `digitally signed: …` | Informational: unedited round trips keep the signature; edits invalidate it. |
| `… embedded documents were kept as files because …` / `embedded document could not be exploded …` | Informational: signed, too deeply nested, or damaged; everything else was exploded. |
| `…: not a file` when using Docker or `make` | The file doesn't exist, or isn't inside the mounted directory. Use a path relative to the mounted directory (with `make`, `MOUNT`; default: the current directory), or use `RUNNER=local`. |
| `MOUNT directory '…' does not exist` | `make` was given a `MOUNT` directory that doesn't exist. Check the path. |
| `FILE is required` (or `DIR`, `PATHS`, `ARGS`) | The `make` target needs that variable, for example `make explode FILE=deck.pptx`. |
| `No matching distribution found for exploderino` | Your Python is older than 3.9. Check `python3 --version`. |
| `Permission denied (publickey)` when installing from GitHub | The `git+ssh://` URL needs an SSH key registered with GitHub. Use the `git+https://` URL instead. |
| The application says the rebuilt file "needs repair" | Usually an added or removed part missing from the format's index (`[Content_Types].xml` and `.rels`, `META-INF/manifest.xml`, or the `.opf`). Run `exploderino verify` on the original to confirm the tool round-trips it cleanly, then review your edits. |
