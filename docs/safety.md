# Safety

exploderino treats every document it explodes, and every directory it implodes, as untrusted
input. This page lists the protections it provides. To report a way around one of them, see
the [security policy](../SECURITY.md).

- **Path traversal ("zip-slip"):** entries with absolute paths, backslashes, `..`, `.` or
  empty segments, a `:` in any segment (a drive letter or alternate data stream on Windows) or
  control characters are rejected before anything is written. Every write is also checked to
  stay inside the output directory.
- **Decompression bombs:** documents that would inflate beyond `--max-size` (2 GiB by default),
  embedded documents included, are rejected before extraction. Parts are read in chunks and
  never inflate beyond their declared size, only the stored and deflate compression methods
  are accepted, and indentation added by pretty-printing counts towards the limit. Legacy OLE
  files are held to the same limit, even when their streams share storage. Embedding is
  followed at most 8 levels deep, by both explode and implode.
- **Name collisions:** names that would be the same file on a case-insensitive file system
  (including different Unicode normalizations and case foldings, as macOS compares them) are
  rejected, as is a part named `.exploderino.json`. Files are created exclusively, so a
  collision the check misses is an error, never an overwrite.
- **Damaged archives** (bad checksums, broken or unsupported compression) give a clean error
  naming the part; in a batch, the remaining inputs are still processed.
- **XML attacks:** entity expansion and network access are off, blocking XXE and "billion
  laughs". External DTDs (as in EPUB 2 chapters) are never fetched.
- **Encryption:** ZIP-level encryption and duplicate entries are rejected; parts encrypted by
  the document format are never parsed.
- **Untrusted exploded directories:** implode refuses symbolic links, so a planted link can't
  smuggle a local file into a document, and refuses named pipes and other special files. It
  validates every manifest value before using it, and refuses duplicate parts. A manifest can't
  choose where the document is written: the default output name must be a plain file name,
  not a path or a dotfile.
- **Your files:** explode never deletes a directory without a valid exploderino manifest,
  implode never overwrites a file without `--force`, and output is written atomically. With
  `--force`, the old contents are moved aside and deleted only after the new ones are in place;
  the directory itself, and its permissions, stay.
- **Old libxml2:** with libxml2 older than 2.11 (as in some Linux distributions' lxml), the
  parser keeps its default limits, so very large or deeply nested XML parts are kept as stored.
- **Macros** are never executed or interpreted; `vbaProject.bin` is copied as opaque bytes.

See also the [limitations](how-it-works.md#limitations), including memory use and hard links.
