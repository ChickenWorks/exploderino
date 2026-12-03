# Formats

- [Supported formats](#supported-formats)
- [Pretty-printed part types](#pretty-printed-part-types)
- [Format notes](#format-notes)
- [Protected and signed documents](#protected-and-signed-documents)
- [Legacy binary files (.doc, .xls, .ppt)](#legacy-binary-files-doc-xls-ppt)

## Supported formats

| Family | Extensions | Explode | Implode |
|---|---|---|---|
| Word | `.docx` `.docm` `.dotx` `.dotm` | Yes | Yes |
| Excel | `.xlsx` `.xlsm` `.xltx` `.xltm` `.xlam` `.xlsb` | Yes | Yes |
| PowerPoint | `.pptx` `.pptm` `.potx` `.potm` `.ppsx` `.ppsm` `.ppam` `.sldx` `.sldm` `.thmx` | Yes | Yes |
| Visio | `.vsdx` `.vsdm` `.vstx` `.vstm` `.vssx` `.vssm` | Yes | Yes |
| OpenDocument | `.odt` `.ott` `.ods` `.ots` `.odp` `.otp` `.odg` `.otg` `.odc` `.otc` `.odi` `.oti` `.odf` `.otf` `.odm` `.otm` `.oth` `.odb` | Yes | Yes |
| XPS | `.xps` (Microsoft XPS) `.oxps` (OpenXPS) | Yes | Yes |
| EPUB | `.epub` (EPUB 2 and 3) | Yes | Yes |
| Legacy Office (OLE) | `.doc` `.dot` `.wbk` `.xls` `.xlt` `.xla` `.xlw` `.ppt` `.pot` `.pps` `.ppa` `.vsd` `.vss` `.vst` `.pub` `.mpp` `.mpt` `.msg` | Yes, read-only; needs `[ole]` | No |

Explode accepts any ZIP-based file, because the format is detected from the file's first
bytes. The extensions above only decide which embedded files `--recursive` treats as
documents.

## Pretty-printed part types

`.xml` `.rels` `.vml` (Office and ODF), `.xhtml` `.html` `.htm` `.opf` `.ncx` (EPUB),
`.fdseq` `.fdoc` `.fpage` `.dict` `.struct` `.frag` (XPS), `.psmdcp` (package core
properties) and `.psdsxs` (package signatures). In Office and XPS packages, any part that
`[Content_Types].xml` declares as XML counts too, whatever its name. Everything else (images,
fonts, CSS, `.bin` files) is copied byte for byte.

## Format notes

- **`.xlsb`** has the same package structure as `.xlsx`, but sheets, shared strings and styles
  are binary `.bin` records. Relationships, content types, metadata and media become readable;
  the cell data doesn't.
- **`.odb`** (LibreOffice Base): forms, reports and settings are ODF XML. The embedded database
  files (such as `database/script` or `database/firebird.fbk`) are copied as they are.
- **XPS** keeps page text in the `UnicodeString` attribute of `<Glyphs>` elements. Fonts are
  obfuscated `.odttf` files. A part split into pieces (`page.fpage/[0].piece` …
  `[n].last.piece`) is kept as raw pieces.
- **EPUB** chapters are XHTML. Their `<head>` is indented, but their `<body>` never is, because
  whitespace there is text (see [Round trips](how-it-works.md#round-trips)).

## Protected and signed documents

Some formats encrypt parts of a document themselves. exploderino detects this, warns, and
copies encrypted parts untouched without ever parsing them, so implode rebuilds a document
that still opens with its password.

| Situation | Detected by | What happens |
|---|---|---|
| **Password-protected OpenDocument** | `<manifest:encryption-data>` entries in `META-INF/manifest.xml` (ODF and OpenOffice.org 1.x), including LibreOffice's whole-file `encrypted-package` | Encrypted parts are opaque. `mimetype` and `META-INF/manifest.xml` stay readable. |
| **DRM-protected EPUB** | Resources listed in `META-INF/encryption.xml` with an encryption algorithm | Encrypted resources are opaque. |
| **Other DRM markers** | `rights.xml`, `META-INF/rights.xml`, `META-INF/license.lcpl` or `META-INF/sinf.xml`, with nothing listed as encrypted (Kobo DRM doesn't list its files) | A warning that content may be encrypted. |
| **EPUB font obfuscation** | Fonts listed with the IDPF or Adobe obfuscation algorithm | Not protection, so no warning; the fonts are flagged `"obfuscated": true`. |
| **Password-protected Word, Excel or PowerPoint** | An OLE container with an `EncryptedPackage` stream | Exploded read-only as a legacy file; the document is inside the encrypted stream. |
| **Digitally signed documents** | `_xmlsignatures/` (Office), `*.psdsxs` (XPS), parts with the OPC signature content type, `META-INF/documentsignatures.xml`, `macrosignatures.xml` and `packagesignatures.xml` (OpenDocument), `META-INF/signatures.xml` (EPUB) | XML is pretty-printed only where it comes back **byte for byte**, so an unedited round trip keeps the signature valid. |

The result's `encrypted` list names the encrypted parts and `signed` is `true` for signed
documents; in the manifest, parts are flagged `"encrypted": true`. If `META-INF/manifest.xml`
or `META-INF/encryption.xml` itself can't be parsed, explode warns that encrypted parts can't
be detected.

To work with encrypted content, remove the password in the application first (save a copy
without a password in LibreOffice or Word). Editing any part of a signed document invalidates
its signature, as in any other tool; re-sign it in the application if needed.

## Legacy binary files (.doc, .xls, .ppt)

Pre-2007 Office files, plus Publisher (`.pub`), Project (`.mpp`), Visio 2010 and earlier
(`.vsd`) and Outlook messages (`.msg`), use the OLE compound-file format: a small file system
of binary streams. With the `[ole]` extra installed, each stream becomes a file:

```
old.doc.exploded/
├── .exploderino.json
├── WordDocument
├── 1Table
├── %01CompObj
└── %05SummaryInformation
```

Control characters and characters unsafe in file names become `%XX` escapes; the original
stream path is in the manifest under `entries[].stream`. The streams are binary, so this is
for **inspection and extraction only**, and implode refuses OLE directories. To edit, convert
first: Office's "Save As", or LibreOffice's `soffice --headless --convert-to docx old.doc`.
