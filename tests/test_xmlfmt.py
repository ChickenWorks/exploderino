from __future__ import annotations

import pytest
from lxml import etree

from exploderino import xmlfmt

ODF_DOC = (
    b'<office:document-content xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0" '
    b'xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0"><office:body><office:text>%s'
    b"</office:text></office:body></office:document-content>"
)


def round_trip(src: bytes) -> bytes:
    """What implode writes for an unedited part that explode produced from ``src``."""
    result = xmlfmt.pretty(src)
    if result is None:
        return src  # kept as stored
    pretty, info = result
    return xmlfmt.compact(pretty, info)


# --------------------------------------------------------------------------- reversibility


def test_indent_is_reversible_and_respects_preserve():
    src = (
        b'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
        b'<w:document xmlns:w="urn:w" xmlns:mc="urn:mc" mc:Ignorable="w14">'
        b'<w:body><w:p><w:r><w:t xml:space="preserve"> a </w:t></w:r>'
        b'<w:r xml:space="preserve"><w:t>x</w:t> <w:t>y</w:t></w:r>'
        b"<mixed>text<b>bold</b> tail</mixed></w:p></w:body></w:document>"
    )
    pretty, info = xmlfmt.pretty(src)
    assert b"\n    <w:p>" in pretty
    assert b"<w:t>x</w:t> <w:t>y</w:t>" in pretty  # xml:space=preserve untouched
    assert b"<mixed>text<b>bold</b> tail</mixed>" in pretty  # mixed content untouched
    assert b'xmlns:mc="urn:mc"' in pretty  # unused-looking namespace kept
    assert pretty.startswith(b'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<w:document')
    assert xmlfmt.compact(pretty, info) == src


@pytest.mark.parametrize(
    "src",
    [
        b'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\r\n<a><b/></a>',
        b"<?xml version='1.0'?><a><b/></a>",
        b'\xef\xbb\xbf<?xml version="1.0" encoding="utf-8"?><a><b>\xc3\xa9</b></a>',
        b"<a><b/></a>",
    ],
)
def test_serialization_is_byte_exact(src):
    assert xmlfmt.pretty(src) is not None
    assert round_trip(src) == src


# --------------------------------------------------------------------------- whitespace that is content


def test_odf_space_between_spans_survives():
    src = ODF_DOC % b"<text:p><text:span>a</text:span> <text:span>b</text:span></text:p>"
    assert round_trip(src) == src


def test_odf_paragraphs_are_never_reindented():
    src = ODF_DOC % (
        b"<text:p><text:span>a</text:span><text:span>b</text:span></text:p>"
        b"<text:h><text:span>c</text:span></text:h>"
    )
    pretty, _ = xmlfmt.pretty(src)
    assert b"<text:p><text:span>a</text:span><text:span>b</text:span></text:p>" in pretty
    assert b"<text:h><text:span>c</text:span></text:h>" in pretty
    assert b"\n      <text:p>" in pretty  # the structure around paragraphs is still indented
    assert round_trip(src) == src


def test_xhtml_body_is_never_reindented():
    src = (
        b'<html xmlns="http://www.w3.org/1999/xhtml"><head><title>t</title></head>'
        b"<body><p><i>c</i><b>d</b></p><p><i>e</i> <b>f</b></p></body></html>"
    )
    pretty, _ = xmlfmt.pretty(src)
    assert b"\n  <head>\n    <title>t</title>\n  </head>" in pretty
    assert b"<body><p><i>c</i><b>d</b></p><p><i>e</i> <b>f</b></p></body>" in pretty
    assert round_trip(src) == src


def test_visio_shape_text_is_never_reindented():
    src = (
        b'<PageContents xmlns="http://schemas.microsoft.com/office/visio/2012/main"><Shapes>'
        b'<Shape ID="1"><Text><cp IX="0"/><pp IX="0"/></Text></Shape></Shapes></PageContents>'
    )
    pretty, _ = xmlfmt.pretty(src)
    assert b'<Text><cp IX="0"/><pp IX="0"/></Text>' in pretty
    assert round_trip(src) == src


def test_xml_signature_is_never_reindented():
    src = (
        b'<Signature xmlns="http://www.w3.org/2000/09/xmldsig#"><SignedInfo>'
        b'<CanonicalizationMethod Algorithm="http://www.w3.org/TR/2001/REC-xml-c14n-20010315"/>'
        b"</SignedInfo><SignatureValue>AA==</SignatureValue></Signature>"
    )
    pretty, _ = xmlfmt.pretty(src)
    assert src in pretty
    assert round_trip(src) == src


# --------------------------------------------------------------------------- reversibility gate


def test_already_formatted_parts_are_kept_as_stored():
    # Indenting would replace whitespace that is part of the content.
    assert xmlfmt.pretty(b"<a>\n  <b/>\n</a>") is None
    assert xmlfmt.pretty(b"<a><b/> <b/></a>") is None


@pytest.mark.parametrize(
    "src",
    [
        b"<a><b c='1'/></a>",  # single-quoted attribute: lxml writes double quotes
        b"<a><b></b></a>",  # explicit empty element: lxml writes <b/>
        b"<a><b>&#65;</b></a>",  # character reference: lxml writes the character
        b'<a b="1" xmlns:x="urn:x"><x:c/></a>',  # lxml writes namespace declarations first
    ],
)
def test_serialization_only_differences(src):
    pretty, info = xmlfmt.pretty(src)  # same XML content: pretty-printed by default
    out = xmlfmt.compact(pretty, info)
    assert out != src
    assert xmlfmt.same_content(out, src)
    assert xmlfmt.pretty(src, exact=True) is None  # signed packages need the exact bytes


def test_trailing_whitespace_is_restored():
    src = b'<?xml version="1.0"?>\r\n<a><b/></a>\r\n  '
    assert xmlfmt.pretty(src, exact=True) is not None
    assert round_trip(src) == src


def test_doctype_is_kept():
    src = b'<!DOCTYPE html><html xmlns="http://www.w3.org/1999/xhtml"><head><title>t</title></head></html>'
    pretty, info = xmlfmt.pretty(src)
    assert pretty.startswith(b'<?xml version="1.0" encoding="UTF-8"?>\n<!DOCTYPE html>')
    assert xmlfmt.compact(pretty, info).startswith(b"<!DOCTYPE html>")


def test_same_content_keeps_whitespace_and_doctype_differences():
    assert xmlfmt.same_content(b"<a b='1'><c/></a>", b'<a b="1"><c></c></a>')
    assert not xmlfmt.same_content(b"<a><c/> <c/></a>", b"<a><c/><c/></a>")
    with_default = b'<!DOCTYPE r [<!ATTLIST v unit CDATA "kg">]><r><v/></r>'
    assert not xmlfmt.same_content(with_default, with_default.replace(b"kg", b"lb"))
    assert not xmlfmt.same_content(with_default, b"<r><v/></r>")


# --------------------------------------------------------------------------- encodings, nesting and entities


@pytest.mark.parametrize(
    "src",
    [
        '<?xml version="1.0" encoding="UTF-16LE"?><a><b>é</b></a>'.encode("utf-16-le"),  # no BOM
        '<?xml version="1.0" encoding="UTF-16"?><a><b>é</b></a>'.encode("utf-16"),  # BOM
        "<a><b>é</b></a>".encode("utf-16"),  # BOM, no declaration
        '<?xml version="1.0" encoding="UTF-32"?><a><b/></a>'.encode("utf-32"),
    ],
)
def test_wide_encodings_are_kept_as_stored(src):
    assert xmlfmt.pretty(src) is None
    assert xmlfmt.compact_new(src) == src


def test_deep_nesting_does_not_crash():
    src = b"<d>" * 1500 + b"<e/>" + b"</d>" * 1500
    if not xmlfmt._HUGE_TREE:
        # libxml2 before 2.11 is only safe with its default limits, which refuse this depth
        with pytest.raises(etree.XMLSyntaxError, match="depth"):
            xmlfmt.pretty(src)
        return
    assert round_trip(src) == src


def test_edit_that_the_original_encoding_cannot_represent_is_refused():
    src = b'<?xml version="1.0" encoding="ISO-8859-1"?><r><v>caf\xe9</v></r>'
    pretty, info = xmlfmt.pretty(src)
    text = pretty.decode()
    assert xmlfmt.compact(text.replace("caf", "café ").encode(), info)  # text: character references are fine
    for edit in ("<名前>x</名前>", "<!-- price €5 -->"):
        with pytest.raises(xmlfmt.XmlEncodingError):
            xmlfmt.compact(text.replace("</r>", edit + "</r>").encode(), info)


def test_only_xml_whitespace_is_formatting():
    src = "<a><b/>\u00a0<b/></a>".encode()  # a no-break space is a character: mixed content
    pretty, _ = xmlfmt.pretty(src)
    assert src in pretty
    assert xmlfmt.compact_new(src) == src


def test_entity_references_are_text():
    src = (
        b'<!DOCTYPE html PUBLIC "-//W3C//DTD XHTML 1.1//EN" "http://www.w3.org/TR/xhtml11/DTD/xhtml11.dtd">'
        b'<html xmlns="http://www.w3.org/1999/xhtml"><head><title>&nbsp;</title></head></html>'
    )
    result = xmlfmt.pretty(src)  # kept as stored: unexpanded entities have no canonical form
    assert result is None or b"<title>&nbsp;</title>" in result[0]
    assert round_trip(src) == src
    title = xmlfmt.parse(src)[0].getroot()[0][0]
    assert not xmlfmt._element_only(title, preserve=False)


@pytest.mark.parametrize(
    "element",
    [
        b'<loext:p xmlns:loext="urn:org:documentfoundation:names:experimental:office:xmlns:loext:1.0">'
        b"<loext:s/><loext:s/></loext:p>",
        b'<math xmlns="http://www.w3.org/1998/Math/MathML"><mi>x</mi><mo>+</mo></math>',
        b'<v:textbox xmlns:v="urn:schemas-microsoft-com:vml"><div><font>x</font></div></v:textbox>',
        b'<Text xmlns="http://schemas.microsoft.com/office/visio/2011/1/core">'
        b'<cp IX="0"/><fld IX="0">x</fld></Text>',
        b'<Cell xmlns="http://schemas.microsoft.com/office/visio/2012/main" N="X">'
        b'<RefBy T="Shape" ID="1"/></Cell>',
    ],
)
def test_more_whitespace_sensitive_elements(element):
    src = b"<root><wrap>" + element + b"</wrap></root>"
    pretty, _ = xmlfmt.pretty(src)
    assert element in pretty
    assert b"\n    " in pretty  # the surroundings are still indented
