# User guide

An exploded directory mirrors the document's internal structure exactly, plus the manifest
`.exploderino.json`. Don't edit or delete the manifest; implode needs it.

- [Where things are](#where-things-are)
- [Recipes](#recipes)
- [Adding or removing parts](#adding-or-removing-parts)
- [Embedded documents (`--recursive`)](#embedded-documents---recursive)

## Where things are

<details>
<summary><b>Word, Excel and PowerPoint</b></summary>

| Path | Contents |
|---|---|
| `word/document.xml` | Body: paragraphs (`<w:p>`), runs (`<w:r>`), text (`<w:t>`), tables |
| `word/styles.xml`, `word/numbering.xml` | Styles and list numbering |
| `word/header*.xml`, `word/footer*.xml`, `word/comments.xml`, `word/footnotes.xml` | Headers, footers, comments, footnotes |
| `word/media/`, `word/embeddings/` | Images; embedded objects |
| `word/vbaProject.bin` | Macros (`.docm` and `.dotm` only; binary) |
| `xl/workbook.xml` | Sheet names, defined names |
| `xl/worksheets/sheet1.xml` … | Cells (`<c r="B2"><v>42</v></c>`) and formulas (`<f>`) |
| `xl/sharedStrings.xml` | Text cells: a cell with `t="s"` holds an index into this list |
| `xl/styles.xml`, `xl/charts/`, `xl/drawings/` | Formats, charts, drawings |
| `ppt/presentation.xml` | Slide order (`<p:sldIdLst>`) and slide size |
| `ppt/slides/slideN.xml` | Shapes and text (`<a:t>`). File numbers don't necessarily match display order |
| `ppt/slides/_rels/slideN.xml.rels` | The layout, images, notes and links a slide uses |
| `ppt/notesSlides/`, `ppt/slideLayouts/`, `ppt/slideMasters/`, `ppt/theme/`, `ppt/media/` | Notes, layouts, masters, theme, media |
| `[Content_Types].xml` | Content type of every part (also in Visio and XPS). New parts must be registered here |
| `_rels/.rels`, `**/_rels/*.rels` | Relationships: how parts reference each other |
| `docProps/core.xml`, `docProps/app.xml` | Title, author, dates, application metadata |

In `.xlsb` files the `xl/` parts end in `.bin` and are binary.

</details>

<details>
<summary><b>OpenDocument</b></summary>

| Path | Contents |
|---|---|
| `mimetype` | The document type; always the first part, stored uncompressed |
| `content.xml` | Body: text (`<text:p>`, `<text:span>`), tables (`<table:table-cell>`), drawings, slides |
| `styles.xml`, `meta.xml`, `settings.xml` | Styles and page layouts; title and author; application settings |
| `META-INF/manifest.xml` | Every part and its media type. New parts must be registered here |
| `Pictures/`, `Thumbnails/thumbnail.png` | Images and the preview |
| `Object 1/`, … | Embedded charts and formulas, each with its own `content.xml` |

</details>

<details>
<summary><b>EPUB</b></summary>

| Path | Contents |
|---|---|
| `mimetype` | `application/epub+zip`; always the first part, stored uncompressed |
| `META-INF/container.xml` | Points to the package document (`.opf`) |
| `OEBPS/content.opf` (location varies) | Metadata, every resource, and the reading order (`<spine>`) |
| `*.xhtml` / `*.html`, `toc.ncx` | Chapters and the navigation document (EPUB 3); `toc.ncx` table of contents (EPUB 2) |
| `*.css`, `fonts/`, `images/` | Styles, fonts, images |
| `META-INF/encryption.xml` | Present when fonts are obfuscated or content is DRM-protected |

</details>

<details>
<summary><b>XPS</b></summary>

| Path | Contents |
|---|---|
| `FixedDocSeq.fdseq` (name varies) | The sequence of documents |
| `Documents/1/FixedDoc.fdoc` | The pages of one document |
| `Documents/1/Pages/N.fpage` | One page: `<Path>` graphics and `<Glyphs UnicodeString="…">` text |
| `Resources/` | Fonts (`.odttf`), images, resource dictionaries (`.dict`) |
| `Documents/1/Structure/` | Optional outline (`.struct`) and story fragments (`.frag`) |

</details>

## Recipes

### Extract text

```bash
for f in deck.pptx.exploded/ppt/slides/slide*.xml; do          # PowerPoint, per slide
  echo "== $f"; grep -o '<a:t>[^<]*</a:t>' "$f" | sed -E 's/<\/?a:t>//g'
done
grep -o '<w:t[^>]*>[^<]*</w:t>' report.docx.exploded/word/document.xml | sed -E 's/<[^>]+>//g'   # Word
```

### Find and replace

```bash
sed -i '' 's|<a:t>Q3 2025</a:t>|<a:t>Q4 2025</a:t>|g' deck.pptx.exploded/ppt/slides/*.xml   # macOS
sed -i    's|<a:t>Q3 2025</a:t>|<a:t>Q4 2025</a:t>|g' deck.pptx.exploded/ppt/slides/*.xml   # Linux
exploderino deck.pptx.exploded -o deck-q4.pptx
```

Word and PowerPoint often split one visible phrase across several runs (spell-check marks,
formatting changes), so it may not be one contiguous string. Search for a distinctive fragment
first, or parse the XML:

```python
from pathlib import Path
from lxml import etree

NS = {"a": "http://schemas.openxmlformats.org/drawingml/2006/main"}
for slide in Path("deck.pptx.exploded/ppt/slides").glob("slide*.xml"):
    tree = etree.parse(str(slide))
    for t in tree.iterfind(".//a:t", NS):
        t.text = t.text.replace("Acme", "Contoso") if t.text else t.text
    tree.write(str(slide), xml_declaration=True, encoding="UTF-8", standalone=True)
```

Check an edited file with `xmllint --noout file.xml` (built into macOS; on Debian and Ubuntu,
install `libxml2-utils`). Implode refuses pretty-printed or new XML parts that no longer
parse; parts kept as stored are packed as they are, so check those yourself. Parts whose
original encoding isn't UTF-8 (for example ISO-8859-1) are converted back to it, and implode
stops if an edit added characters that encoding can't hold in an element name, comment or
processing instruction.

### Replace an image

Overwrite it with an image of the **same format and file name**
(`cp new-logo.png deck.pptx.exploded/ppt/media/image3.png`). A different format also needs the
new name everywhere the document references it, and the new type registered (see
[Adding or removing parts](#adding-or-removing-parts)).

### Track documents in git

Exploded XML has one element per line, so diffs are readable and merges are feasible. Commit
`.exploderino.json` along with the parts.

```bash
exploderino deck.pptx && git add deck.pptx.exploded && git commit -m "Baseline deck"
git diff deck.pptx.exploded      # after editing
# -              <a:t>Draft</a:t>
# +              <a:t>Final</a:t>
```

### Query the manifest

```bash
M=deck.pptx.exploded/.exploderino.json
jq -r '.source.sha256' $M                              # fingerprint of the original
jq -r '.entries[] | select(.xml) | .name' $M           # pretty-printed parts
jq -r '.entries[] | select(.xml == null and .nested == null and .is_dir == null) | .name' $M   # parts kept exactly as stored
jq -r '.entries[] | select(.encrypted) | .name' $M     # encrypted parts
```

[The manifest](how-it-works.md#the-manifest) describes every field.

## Adding or removing parts

- **Remove** a part by deleting its file. Implode leaves it out and warns. Also remove every
  reference to it, or the application may call the document corrupt.
- **Add** a part by creating its file. Implode packs it at the end of the archive, compressed,
  and condenses it if it's XML. Register it yourself:

  | Format | Register new parts in |
  |---|---|
  | Office (Word, Excel, PowerPoint, Visio), XPS | `[Content_Types].xml`, plus a relationship in the relevant `_rels/*.rels` |
  | OpenDocument | `META-INF/manifest.xml` (a `<manifest:file-entry>`) |
  | EPUB | The `.opf` package document: `<manifest>`, and `<spine>` for a new chapter |

exploderino packs and unpacks files; it doesn't understand the document model. For
operations like "add a slide", generate content with python-pptx, python-docx, openpyxl or
odfpy, or copy an existing part and its references as a template.

Never packed as new parts: `.DS_Store`, `Thumbs.db`, `desktop.ini`, AppleDouble `._*` files,
editor swap and backup files (`*.swp`, `*.swo`, `*~`, `.#*`), `.git`, `.hg` and `.svn`
directories, and the manifest itself. Parts listed in the manifest are always packed.

## Embedded documents (`--recursive`)

Documents often contain other documents, such as a chart's data workbook or an Excel table
pasted into Word. With `--recursive`, each embedded ZIP-based document is exploded **in
place**: the file becomes a directory of the same name, with its own manifest. Implode
rebuilds them automatically.

```
report.docx.exploded/word/embeddings/Microsoft_Excel_Worksheet.xlsx/
├── .exploderino.json
├── [Content_Types].xml
└── xl/worksheets/sheet1.xml …
```

These stay as files:

- embedded documents of a **digitally signed** document, since rebuilding them would change
  their bytes and break the signature;
- a damaged embedded document, or one nested more than 8 levels deep (with a warning; the rest
  is exploded normally);
- legacy binary objects (`oleObject*.bin`) and macro storage (`vbaProject.bin`).

OpenDocument stores embedded charts and formulas as subdirectories (`Object 1/`), so they're
exploded without `--recursive`. Word and PowerPoint show a cached preview image of an embedded
object, which may stay stale after you edit it until someone opens the object in Office.
