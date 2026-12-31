import zipfile

import pytest

from app.core.documents import DocumentError, extract_text, load_document, split_chunks


def _make_docx(path, texts):
    body = "".join(
        f"<w:p><w:r><w:t>{t}</w:t></w:r></w:p>" for t in texts
    )
    xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        f"<w:body>{body}</w:body></w:document>"
    )
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("word/document.xml", xml)


def test_extract_txt_supports_gbk(tmp_path):
    path = tmp_path / "a.txt"
    path.write_bytes("极限的定义".encode("gbk"))
    assert extract_text(path) == "极限的定义"


def test_extract_docx(tmp_path):
    path = tmp_path / "a.docx"
    _make_docx(path, ["第一章 力学", "牛顿第二定律 F=ma"])
    text = extract_text(path)
    assert "牛顿第二定律" in text
    assert "第一章 力学" in text


def test_extract_errors(tmp_path):
    with pytest.raises(DocumentError):
        extract_text(tmp_path / "missing.txt")
    empty = tmp_path / "empty.txt"
    empty.write_text("   \n", encoding="utf-8")
    with pytest.raises(DocumentError):
        extract_text(empty)
    bad = tmp_path / "a.xlsx"
    bad.write_text("x", encoding="utf-8")
    with pytest.raises(DocumentError):
        extract_text(bad)
    broken = tmp_path / "broken.docx"
    broken.write_text("not a zip", encoding="utf-8")
    with pytest.raises(DocumentError):
        extract_text(broken)


def test_split_by_markdown_headings():
    text = "# 第一章 极限\n极限的定义：……\n## 1.1 性质\n唯一性、局部有界性。\n# 第二章 导数\n导数定义。"
    chunks = split_chunks(text)
    titles = [c.title for c in chunks]
    assert titles == ["第一章 极限", "1.1 性质", "第二章 导数"]
    assert "局部有界性" in chunks[1].content


def test_split_by_chinese_headings():
    text = "第一章 函数\n函数的概念。\n一、集合\n集合的表示。"
    chunks = split_chunks(text)
    assert [c.title for c in chunks] == ["第一章 函数", "一、集合"]


def test_split_long_text_respects_max_chars():
    paragraph = "甲" * 120 + "。" + "乙" * 120 + "。" + "丙" * 120 + "。"
    chunks = split_chunks(paragraph, max_chars=130)
    assert len(chunks) >= 3
    assert all(len(c.content) <= 130 for c in chunks)
    joined = "".join(c.content for c in chunks)
    assert joined.count("甲") == 120 and joined.count("丙") == 120


def test_chunks_have_stable_ids():
    chunks = split_chunks("# A\n内容一\n# B\n内容二")
    assert [c.id for c in chunks] == ["c001", "c002"]


def _make_pdf(path, text="Hello PDF"):
    stream = f"BT /F1 12 Tf 20 100 Td ({text}) Tj ET\n".encode()
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 300 144] /Contents 4 0 R "
        b"/Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"endstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for idx, obj in enumerate(objects, start=1):
        offsets.append(len(out))
        out += f"{idx} 0 obj\n".encode() + obj + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objects) + 1}\n".encode()
    out += b"0000000000 65535 f \n"
    for off in offsets:
        out += f"{off:010d} 00000 n \n".encode()
    out += f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    path.write_bytes(bytes(out))


def test_extract_pdf_with_pypdf(tmp_path):
    path = tmp_path / "a.pdf"
    _make_pdf(path, "Hello PDF")
    assert "Hello PDF" in extract_text(path)


def _make_cjk_pdf(path, text="第一章 极限\n极限的定义：当 x 趋近于 x0 时，函数值趋近于 A。"):
    import pymupdf

    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((72, 72), text, fontname="china-s", fontsize=12)
    doc.save(str(path))
    doc.close()


def test_pdf_cjk_extraction_and_purify_on_load(tmp_path):
    path = tmp_path / "高数.pdf"
    _make_cjk_pdf(path)
    doc = load_document(path)
    assert doc.chunks
    assert doc.chunks[0].title == "第一章 极限"
    assert "极限的定义" in doc.chunks[0].content
    assert "趋近于 A" in doc.chunks[0].content


def test_pdf_without_text_raises_clear_error(tmp_path):
    import pymupdf

    path = tmp_path / "blank.pdf"
    doc = pymupdf.open()
    doc.new_page()
    doc.save(str(path))
    doc.close()
    with pytest.raises(DocumentError, match="没有可提取的文字"):
        extract_text(path)


def test_pdf_encrypted_raises_clear_error(tmp_path):
    import pymupdf

    path = tmp_path / "locked.pdf"
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((72, 72), "secret")
    doc.save(
        str(path),
        encryption=pymupdf.PDF_ENCRYPT_AES_256,
        owner_pw="owner",
        user_pw="user",
    )
    doc.close()
    with pytest.raises(DocumentError, match="加密"):
        extract_text(path)


def test_docx_noise_removed_when_loaded(tmp_path):
    path = tmp_path / "notes.docx"
    _make_docx(
        path,
        [
            "高等数学复习讲义",
            "第一章 极限",
            "极限的定义：函数值无限接近某个常数。",
            "- 12 -",
            "高等数学复习讲义",
            "更多资料关注公众号：example",
            "可导必连续。",
            "高等数学复习讲义",
        ],
    )
    doc = load_document(path)
    text = "\n".join(c.content for c in doc.chunks)
    assert text.count("高等数学复习讲义") == 1
    assert "更多资料" not in text
    assert "- 12 -" not in text
    assert "可导必连续。" in text


def test_load_document_metadata(tmp_path):
    path = tmp_path / "高数复习.md"
    path.write_text("# 极限\n内容", encoding="utf-8")
    doc = load_document(path)
    assert doc.name == "高数复习.md"
    assert doc.char_count == len("# 极限\n内容")
    assert doc.source_path == str(path)
    assert len(doc.chunks) == 1
