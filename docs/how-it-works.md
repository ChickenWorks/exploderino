# How it works

- [Round trips](#round-trips)
- [The manifest](#the-manifest)
- [Limitations](#limitations)

## Round trips

**The guarantee:** explode then implode, with no edits, gives back every part with the same
content. Binary parts are identical byte for byte. XML parts keep every element, attribute,
text and whitespace character, and in signed documents every byte. The archive layout (part
order, each part's compression method and timestamp, the archive comment) comes from the
manifest, which matters for OpenDocument and EPUB, where `mimetype` must be first and
uncompressed.

**Indentation goes only where it's formatting:** between elements that contain nothing but
other elements. It stops growing 64 levels deep, so deeply nested parts stay a sensible size.
Never inside text, in mixed text-and-element content, under `xml:space="preserve"`, or inside
elements whose whitespace is content:

- OpenDocument paragraphs and headings (`text:p`, `text:h`, LibreOffice's `loext:p` and
  `loext:h`) and scripts,
- the XHTML `<body>` of EPUB chapters, and MathML formulas,
- Visio elements with mixed content (`Text`, `Cell`, `Trigger`, `ForeignData`) and legacy VML
  text boxes,
- XML signatures (`ds:Signature`).

Only XML whitespace (space, tab, line breaks) counts as formatting; a no-break space or an
entity reference like `&nbsp;` is content. So `<text:p><text:span>a</text:span>
<text:span>b</text:span></text:p>` keeps the space between "a" and "b", in the exploded file
and after implode.

**Every part is checked first.** Explode compacts the indented version again and pretty-prints
the part only if that gives back identical XML content: the same canonical form (C14N, which
includes every whitespace character) and the same DOCTYPE. In signed documents the bytes must
be identical too. Otherwise the part is kept exactly as stored, which mostly happens to XML
that is already indented and readable. Parts in UTF-16 or UTF-32 are always kept as stored,
and XML that isn't well-formed (sometimes legacy `.vml`) is kept with a warning.

**Serialization:** the original `<?xml …?>` declaration is restored exactly (including quote
style and Office's `\r\n`), as are the encoding, any byte-order mark and trailing whitespace.
Pretty-printed files are always UTF-8. In unsigned documents some details may change without
changing the content: lxml writes double-quoted attributes, puts namespace declarations first,
writes `<a></a>` as `<a/>` and character references like `&#65;` as the character. Use
`--no-pretty` if you need the exploded files to be the exact stored bytes.

Across 507 real documents (Microsoft Office templates, themes and add-ins, plus a PowerPoint
deck), 62% of XML parts were pretty-printed, nearly all the others were already indented in
the original, and `verify` passed for every file.

## The manifest

`.exploderino.json` sits at the root of every exploded directory, and of every exploded
embedded document.

```json
{
  "tool": "exploderino",
  "tool_version": "1.0.1",
  "manifest_version": 1,
  "source": { "name": "deck.pptx", "size": 12325221, "sha256": "6638…" },
  "format": "zip",
  "comment": "",
  "entries": [
    {
      "name": "[Content_Types].xml",
      "compress_type": 8,
      "date_time": [1980, 1, 1, 0, 0, 0],
      "xml": {
        "declaration": "<?xml version=\"1.0\" encoding=\"UTF-8\" standalone=\"yes\"?>\r\n",
        "encoding": "UTF-8",
        "bom": false,
        "trailer": ""
      }
    },
    { "name": "ppt/media/image1.jpeg", "compress_type": 8, "date_time": [1980, 1, 1, 0, 0, 0] }
  ]
}
```

| Field | Meaning |
|---|---|
| `source` | Name, size and SHA-256 of the file that was exploded |
| `format` | `zip` or `ole` |
| `entries[].name`, `.compress_type`, `.date_time` | Part path, `0` stored or `8` deflated, timestamp |
| `entries[].xml` | Present if pretty-printed: how to restore declaration, encoding, byte-order mark, trailing whitespace |
| `entries[].nested` | An embedded document exploded into a subdirectory |
| `entries[].encrypted`, `.obfuscated` | Encrypted by the format (never parsed); obfuscated EPUB font |
| `entries[].name_encoding` | A non-ASCII name stored without the ZIP UTF-8 flag: `utf-8` or `cp437`, the bytes to write back |
| `entries[].is_dir` | An explicit directory entry (rare) |

## Limitations

- **No document model.** exploderino doesn't update relationships, content types,
  manifests, slide order, cached previews or calculated values. If an edit breaks a
  cross-reference, the application may call the document corrupt or offer to repair it.
- **Legacy OLE files are read-only**, and embedded OLE objects and `vbaProject.bin` are not
  exploded.
- **Encrypted content stays encrypted.** Password protection *inside* legacy `.doc`, `.xls`
  and `.ppt` files isn't detected (password-protected `.docx`, `.xlsx` and `.pptx` files are).
- **Binary content** in ZIP packages (`.xlsb` sheets, `.odb` databases, fonts, images) is
  copied, not decoded.
- **`--recursive` re-compresses embedded documents.** Their content is unchanged but their
  bytes differ, which is why signed documents keep them as files.
- **Unusual ZIP features** (per-file comments, extra fields, Zip64 on small files) aren't
  preserved, and compression methods other than stored and deflate are refused. Office doesn't
  use them.
- **Memory:** parsing XML can take many times a part's size in memory (around 170 bytes per
  byte for XML made of very many tiny elements). For untrusted input on a small machine, lower
  `--max-size`.
- **Hard links:** implode packs the content of a hard-linked file like any other file. Only
  someone with access to your file system can create one, so check the source of exploded
  directories that weren't made by a tool such as git, zip or exploderino.
- **Windows** isn't tested. Paths and names are checked for Windows hazards (drive letters,
  alternate data streams), but the Makefile and Docker commands need a POSIX shell.
