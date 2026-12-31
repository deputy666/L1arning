"""文档识别与净化边界测试：分式、复杂公式、上下标、脱基线字母、上下文保留与 API 就绪。"""

from __future__ import annotations

import zipfile

import pymupdf

from app.core.documents import extract_text, load_document, split_chunks
from app.core.mathtext import normalize_math_text
from app.core.prompt import build_prompt
from app.core.purify import is_formula_only_text, purify_text


def _make_formula_pdf(path) -> None:
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    # 行内分式 + 说明 + 单位
    page.insert_text((72, 100), "速度公式：v = ", fontname="china-s", fontsize=12)
    page.insert_text((190, 88), "s + a", fontname="china-s", fontsize=9)
    page.insert_text((190, 110), "t - b", fontname="china-s", fontsize=9)
    page.draw_line((188, 96), (232, 96), width=0.8)
    page.insert_text((245, 100), "，其中 s 为路程，t 为时间，单位：m/s。", fontname="china-s", fontsize=12)

    # 上标、下标、单位与说明
    page.insert_text((72, 140), "能量公式 E = m", fontname="china-s", fontsize=12)
    page.insert_text((160, 135), "2", fontname="helv", fontsize=7)
    page.insert_text((170, 138), "c", fontname="helv", fontsize=11)
    page.insert_text((176, 142), "0", fontname="helv", fontsize=7)
    page.insert_text((186, 140), "，单位：J，其中 m 为质量。", fontname="china-s", fontsize=12)

    # 脱离基线/跨文本块的字母 v，应回到“速度为 v”原位
    page.insert_text((72, 175), "速度为 ", fontname="china-s", fontsize=12)
    page.insert_text((121, 172), "v", fontname="helv", fontsize=11)
    page.insert_text((131, 175), "，方向向东，单位：m/s。", fontname="china-s", fontsize=12)

    # 显示分式
    page.insert_text((72, 220), "洛伦兹因子：", fontname="china-s", fontsize=12)
    page.insert_text((160, 212), "1", fontname="helv", fontsize=11)
    page.insert_text((148, 236), "1 - v²/c²", fontname="helv", fontsize=11)
    page.draw_line((146, 216), (214, 216), width=0.8)
    doc.save(str(path))
    doc.close()


def test_pdf_reconstructs_fractions_scripts_and_detached_letters(tmp_path):
    pdf = tmp_path / "公式讲义.pdf"
    _make_formula_pdf(pdf)
    raw = extract_text(pdf)

    assert "(s + a)/(t - b)" in raw
    assert "其中 s 为路程，t 为时间，单位：m/s。" in raw
    # 分式所在行保持说明在前后，不拆成孤立分子/分母行
    assert "速度公式：v =(s + a)/(t - b)，其中 s 为路程" in raw
    assert "\ns + a\n" not in raw and "\nt - b\n" not in raw

    # 上标 2、下标 0 转换正确，且单位与说明仍在同一行
    assert "E = m²c₀，单位：J，其中 m 为质量。" in raw

    # 脱离基线/独立文本块的字母 v 回到原句正确位置，不丢失、不漂移到下一行
    assert "速度为 v，方向向东，单位：m/s。" in raw

    # 独立显示分式与标题合并为线性式
    assert "洛伦兹因子：1/(1 - v²/c²)" in raw


def test_pdf_loaded_chunks_keep_formula_with_explanation_and_unit(tmp_path):
    pdf = tmp_path / "公式讲义.pdf"
    _make_formula_pdf(pdf)
    doc = load_document(pdf)
    assert doc.chunks
    text = "\n".join(chunk.content for chunk in doc.chunks)
    assert "速度公式：v =(s + a)/(t - b)，其中 s 为路程，t 为时间，单位：m/s。" in text
    assert "E = m²c₀，单位：J，其中 m 为质量。" in text
    assert "速度为 v，方向向东，单位：m/s。" in text
    # 不能出现只有孤立公式的 chunk / 行
    assert not any(is_formula_only_text(chunk.content) for chunk in doc.chunks)
    for chunk in doc.chunks:
        for line in chunk.content.splitlines():
            if "=" in line and not line.startswith("第"):
                assert any("\u4e00" <= ch <= "\u9fff" for ch in line), f"孤立公式行：{line}"


def _write_docx(path, body_xml: str) -> None:
    xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" '
        'xmlns:m="http://schemas.openxmlformats.org/officeDocument/2006/math">'
        f"<w:body>{body_xml}</w:body></w:document>"
    )
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("word/document.xml", xml)


def test_docx_omml_fraction_scripts_radical_and_context(tmp_path):
    path = tmp_path / "公式文档.docx"
    body = (
        "<w:p><w:r><w:t>第一章 力学与公式</w:t></w:r></w:p>"
        "<w:p><w:r><w:t>能量公式：E = mc</w:t></w:r>"
        "<w:r><w:rPr><w:vertAlign w:val=\"superscript\"/></w:rPr><w:t>2</w:t></w:r>"
        "<w:r><w:t>，单位：J。</w:t></w:r></w:p>"
        "<w:p><w:r><w:t>初值 m</w:t></w:r>"
        "<w:r><w:rPr><w:vertAlign w:val=\"subscript\"/></w:rPr><w:t>0</w:t></w:r>"
        "<w:r><w:t> 为静止质量。</w:t></w:r></w:p>"
        "<w:p><w:r><w:t>速度：</w:t></w:r>"
        "<m:oMath><m:f><m:num><m:r><m:t>s + a</m:t></m:r></m:num>"
        "<m:den><m:r><m:t>t</m:t></m:r></m:den></m:f></m:oMath>"
        "<w:r><w:t>，其中 s 为路程，t 为时间，单位：m/s。</w:t></w:r></w:p>"
        "<w:p><w:r><w:t>根号：</w:t></w:r>"
        "<m:oMath><m:rad><m:deg><m:r><m:t>3</m:t></m:r></m:deg>"
        "<m:e><m:r><m:t>x + 1</m:t></m:r></m:e></m:rad></m:oMath>"
        "<w:r><w:t>，定义域为 x ≥ -1。</w:t></w:r></w:p>"
        "<w:p><m:oMath><m:f><m:num><m:r><m:t>a + b</m:t></m:r></m:num>"
        "<m:den><m:r><m:t>c</m:t></m:r></m:den></m:f></m:oMath>"
        "<w:r><w:t> 表示分式结果，其中 a、b、c 为常数。</w:t></w:r></w:p>"
    )
    _write_docx(path, body)
    raw = extract_text(path)
    assert "E = mc²，单位：J。" in raw
    assert "m₀ 为静止质量" in raw
    assert "速度：(s + a)/t，其中 s 为路程，t 为时间，单位：m/s。" in raw
    assert "根号：³√(x + 1)，定义域为 x ≥ -1。" in raw
    assert "(a + b)/c 表示分式结果，其中 a、b、c 为常数。" in raw

    doc = load_document(path)
    content = "\n".join(chunk.content for chunk in doc.chunks)
    for expected in ("E = mc²", "m₀", "(s + a)/t", "单位：m/s", "³√(x + 1)", "(a + b)/c"):
        assert expected in content
    assert not any(is_formula_only_text(chunk.content) for chunk in doc.chunks)


def test_purify_keeps_definition_condition_derivation_units_with_formula():
    raw = (
        "速度定义：\n"
        "v = s/t\n"
        "其中 s 为路程，t 为时间，单位：m/s。\n"
        "能量公式：\n"
        "E = mc²\n"
        "条件：当 v ≪ c 时成立。\n"
        "推导说明：\n"
        "F = dp/dt\n"
        "由动量定理可得，式中 F 为合外力，单位：N。\n"
    )
    out = purify_text(raw)
    lines = [line for line in out.splitlines() if line.strip()]
    # 孤立公式行必须与相邻说明合并，并保留定义/条件/推导/单位
    for line in lines:
        assert not is_formula_only_text(line), f"存在孤立公式行：{line}"
    joined = "\n".join(lines)
    assert "速度定义：v = s/t，其中 s 为路程，t 为时间，单位：m/s。" in joined
    assert "能量公式：E = mc²，条件：当 v ≪ c 时成立。" in joined
    assert "推导说明：F = dp/dt，由动量定理可得，式中 F 为合外力，单位：N。" in joined


def test_purify_protects_formula_lines_and_drops_noise_around_them():
    raw = (
        "高等数学讲义\n"
        "第一章 导数\n"
        "- 12 -\n"
        "更多资料关注公众号\n"
        "F = ma\n"
        "说明一。\n"
        "F = ma\n"
        "说明二。\n"
        "F = ma\n"
        "说明三。\n"
        "∑\n"
        "第 3 页 共 10 页\n"
        "结论：上式成立。\n"
    )
    out = purify_text(raw)
    # 重复出现的公式行不得被当成页眉/水印删除
    assert out.count("F = ma") == 3
    assert "说明一。" in out and "说明二。" in out and "说明三。" in out
    # 数学符号行不当纯符号噪声删除
    assert "∑" in out
    # 页码、水印、重复页眉首行保留一次
    assert "- 12 -" not in out
    assert "第 3 页" not in out
    assert "更多资料" not in out
    assert out.count("高等数学讲义") == 1


def test_purify_normalizes_latex_complex_formulas_with_context():
    raw = (
        "1. 速度：$v = \\frac{s}{t}$，其中 s 为路程，t 为时间，单位：m/s。\n"
        "2. 动能：$E_k = \\frac{1}{2} m v^2$，单位：J。\n"
        "3. 均方根：$v_{rms} = \\sqrt{\\frac{3kT}{m}}$，其中 k 为玻尔兹曼常数。\n"
        "4. 极限：$\\lim_{x \\to 0} \\frac{\\sin x}{x} = 1$。\n"
        "5. 关系：$F＝ma$，$\\alpha \\le \\beta$。\n"
    )
    out = purify_text(raw)
    assert "\\frac" not in out and "\\sqrt" not in out and "\\lambda" not in out
    assert "v = s/t" in out and "其中 s 为路程，t 为时间，单位：m/s。" in out
    assert "Eₖ = 1/2 m v²，单位：J。" in out
    assert "√(3kT/m)" in out
    assert "其中 k 为玻尔兹曼常数。" in out
    assert "lim_(x → 0) (sin x)/x = 1" in out
    assert "F=ma" in out and "α ≤ β" in out
    # 所有含公式的句子都带中文说明，不留孤立式子
    for line in out.splitlines():
        if line.strip():
            assert not is_formula_only_text(line), f"孤立公式行：{line}"


def test_cleaned_text_used_by_prompt_is_compact_and_api_ready():
    raw = (
        "公众号引流\n"
        "第一章 速度\n"
        "速度定义：\n"
        r"$v = \frac{s}{t}$" + "\n"
        "其中 s 为路程，t 为时间，单位：m/s。\n"
        "- 12 -\n"
    )
    cleaned = purify_text(raw)
    assert "公众号" not in cleaned and "- 12 -" not in cleaned
    assert "速度定义：v = s/t，其中 s 为路程，t 为时间，单位：m/s。" in cleaned
    assert "\\frac" not in cleaned

    chunks = split_chunks(cleaned)
    assert len(chunks) == 1
    assert chunks[0].title == "第一章 速度"
    system, user = build_prompt(
        mode="generate",
        doc_name="速度.md",
        chunks=chunks,
        count=1,
        question_type="单选题",
    )
    assert "JSON" in system
    assert "速度定义：v = s/t，其中 s 为路程，t 为时间，单位：m/s。" in user
    assert "\\frac" not in user and "公众号" not in user
    assert not any(is_formula_only_text(chunk.content) for chunk in chunks)


def test_split_chunks_merges_orphan_formula_chunk_with_neighbor():
    # 长文本被切块后，若公式单独成块，应并入相邻同主题块，不产生孤立公式 chunk
    long_text = "定义与推导说明：" + "前提条件与推导过程描述。" * 12
    text = (
        "# 定理\n"
        + long_text
        + "\n\nF = ma\n\n"
        + "其中 F 为合外力，m 为质量，a 为加速度，单位：N。" * 4
    )
    chunks = split_chunks(text, max_chars=70)
    assert len(chunks) >= 2
    assert all(chunk.title == "定理" for chunk in chunks)
    assert "F = ma" in "\n".join(chunk.content for chunk in chunks)
    assert not any(is_formula_only_text(chunk.content) for chunk in chunks)


def test_probability_overbar_text_normalization():
    # 文本层中分离式上划线（¯ ‾ ￣）附着到被覆盖的字母，而不是孤立在式子末尾
    assert normalize_math_text("不多于一个发生：AB‾∪A‾B∪A‾B‾。") == "不多于一个发生：AB\u0305∪A\u0305B∪A\u0305B\u0305。"
    # 已有的组合上划线不能因为后面还有字母而被移位
    assert normalize_math_text("A\u0305B\u0305 表示 A、B 都不发生") == "A\u0305B\u0305 表示 A、B 都不发生"
    # LaTeX 上划线/重音与概率集合符号
    out = normalize_math_text(
        r"$P(\overline{A} \cup \overline{B}) = 1 - P(AB)$；"
        r"$\overline{AB} \cup \bar{A}B \cup \bar{A}\bar{B}$；"
        r"$A \setminus B = A \cap \overline{B},\ P(\emptyset)=0$；"
        r"$\hat{p} = \frac{k}{n}$"
    )
    assert "P(A\u0305 ∪ B\u0305) = 1 - P(AB)" in out
    assert "(AB)\u0305 ∪ A\u0305B ∪ A\u0305B\u0305" in out
    assert "A ∖ B = A ∩ B\u0305, P(∅)=0" in out
    assert "p\u0302 = k/n" in out
    assert "\\overline" not in out and "\\bar" not in out and "\\emptyset" not in out


def test_purify_keeps_probability_formula_with_explanation():
    raw = (
        "随机事件：\n"
        "不多于一个发生：\n"
        "AB\u0305 ∪ A\u0305B ∪ A\u0305B\u0305\n"
        "其中 A、B 为样本空间中的事件，且 P(AB)=0，单位：无。\n"
    )
    out = purify_text(raw)
    for line in out.splitlines():
        assert not is_formula_only_text(line), f"孤立公式行：{line}"
    assert "不多于一个发生：AB\u0305 ∪ A\u0305B ∪ A\u0305B\u0305，其中 A、B 为样本空间中的事件，且 P(AB)=0，单位：无。" in out


def test_pdf_probability_overbars_attach_to_letters(tmp_path):
    import pymupdf

    pdf = tmp_path / "概率论.pdf"
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    page.insert_text((72, 100), "不多于一个发生：", fontname="china-s", fontsize=12)
    page.insert_text((180, 100), "AB∪AB∪AB。", fontname="china-s", fontsize=12)
    chars = []
    raw = page.get_text("rawdict")
    for block in raw["blocks"]:
        if block.get("type", 0) != 0:
            continue
        for line in block["lines"]:
            for sp in line["spans"]:
                text = "".join(ch["c"] for ch in sp.get("chars", []))
                if text.startswith("AB"):
                    chars.extend((ch["c"], ch["bbox"]) for ch in sp["chars"])
    letters = [i for i, (c, _bb) in enumerate(chars) if c in "AB"]
    # 第 1 项 B 上划线；第 2 项 A 上划线；第 3 项 A、B 都上划线
    for pos in (letters[1], letters[2], letters[4], letters[5]):
        _c, bb = chars[pos]
        y = bb[1] - 1.0
        page.draw_line((bb[0], y), (bb[2], y), width=0.8)
    doc.save(str(pdf))
    doc.close()

    extracted = extract_text(pdf)
    assert "AB\u0305∪A\u0305B∪A\u0305B\u0305" in extracted
    chunk_text = "\n".join(c.content for c in load_document(pdf).chunks)
    assert "不多于一个发生：AB\u0305∪A\u0305B∪A\u0305B\u0305。" in chunk_text


def test_pdf_spacing_overline_glyph_attaches_by_position(tmp_path):
    import pymupdf

    pdf = tmp_path / "上划线字符.pdf"
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    page.insert_text((72, 100), "概率公式：", fontname="china-s", fontsize=12)
    page.insert_text((150, 100), "A", fontname="helv", fontsize=12)
    page.insert_text((165, 100), "B", fontname="helv", fontsize=12)
    page.insert_text((190, 100), "∪", fontname="china-s", fontsize=12)
    page.insert_text((210, 100), "A", fontname="helv", fontsize=12)
    page.insert_text((225, 100), "B", fontname="helv", fontsize=12)
    # 分离式上划线字符分别位于第一个 A 和第二个 B 上方
    page.insert_text((150, 96), "¯", fontname="helv", fontsize=12)
    page.insert_text((225, 96), "¯", fontname="helv", fontsize=12)
    page.insert_text((245, 100), "，其中 A、B 为事件。", fontname="china-s", fontsize=12)
    doc.save(str(pdf))
    doc.close()

    extracted = extract_text(pdf)
    assert "A\u0305" in extracted and "B\u0305" in extracted
    # 上划线应贴到对应字母，不再作为独立符号留在式子末尾
    assert "A\u0305B∪AB\u0305" in extracted.replace(" ", "") or "A\u0305 B∪A B\u0305" in extracted
    assert "¯" not in extracted


def test_pdf_two_columns_read_column_by_column(tmp_path):
    import pymupdf

    pdf = tmp_path / "双栏笔记.pdf"
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=400)
    page.insert_textbox(pymupdf.Rect(40, 80, 250, 220), "左栏第一行\n左栏第二行\n左栏第三行", fontname="china-s", fontsize=11)
    page.insert_textbox(pymupdf.Rect(320, 80, 560, 220), "右栏第一行\n右栏第二行\n右栏第三行", fontname="china-s", fontsize=11)
    doc.save(str(pdf))
    doc.close()

    text = extract_text(pdf)
    # 先读完左栏再读右栏，不能按同一水平线交叉合并
    assert text.index("左栏第三行") < text.index("右栏第一行")
    assert "左栏第一行右栏第一行" not in text.replace("\n", "")


def test_purify_splits_inline_headings_and_preserves_structure():
    raw = (
        "不多于一个发生：AB\u0305∪A\u0305B\u0305。"
        "【练习】1.2-A 设 A、B 为事件，化简：(A∪B)(A\u0305∪B\u0305)。"
        "单元 1.3 概率的定义与性质\n内容说明。"
    )
    out = purify_text(raw)
    lines = out.splitlines()
    assert lines[0].startswith("不多于一个发生：")
    assert any(line.startswith("【练习】1.2-A") for line in lines)
    assert any(line.startswith("单元 1.3") for line in lines)
    assert any(line == "内容说明。" for line in lines)
    assert not any("。单元" in line or "。【练习】" in line for line in lines)


def test_pdf_overbar_rule_not_confused_with_fraction_when_formula_above(tmp_path):
    import pymupdf

    pdf = tmp_path / "上划线分式区分.pdf"
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=400)
    page.insert_text((216, 82), "x", fontname="helv", fontsize=11)
    page.insert_text((72, 100), "性质：P(A)=1-P(A)。", fontname="china-s", fontsize=12)
    chars = []
    raw = page.get_text("rawdict")
    for block in raw["blocks"]:
        if block.get("type", 0) != 0:
            continue
        for line in block["lines"]:
            for sp in line["spans"]:
                for ch in sp.get("chars", []):
                    if ch["c"] == "A":
                        chars.append(ch["bbox"])
    bb = chars[-1]
    page.draw_line((bb[0], bb[1] - 1.5), (bb[2], bb[1] - 1.5), width=0.8)
    doc.save(str(pdf))
    doc.close()

    text = extract_text(pdf)
    assert "P(A)=1-P(A\u0305)" in text
    assert "x" in text and "P(A)" in text


def test_pdf_high_bar_glyph_over_letter(tmp_path):
    import pymupdf

    pdf = tmp_path / "高位上划线.pdf"
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=400)
    page.insert_text((72, 100), "对立事件：A 与 A 之和为 1。", fontname="china-s", fontsize=12)
    chars = []
    raw = page.get_text("rawdict")
    for block in raw["blocks"]:
        if block.get("type", 0) != 0:
            continue
        for line in block["lines"]:
            for sp in line["spans"]:
                for ch in sp.get("chars", []):
                    if ch["c"] == "A":
                        chars.append(ch["bbox"])
    page.insert_text((chars[-1][0], 96), "-", fontname="helv", fontsize=12)
    doc.save(str(pdf))
    doc.close()

    text = extract_text(pdf)
    assert "A 与 A\u0305 之和为 1" in text
    assert "-\n" not in text


def test_pdf_wide_overline_rule_wraps_group(tmp_path):
    import pymupdf

    pdf = tmp_path / "宽上划线.pdf"
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=400)
    page.insert_text((72, 100), "事件：P(AB)=0.2。", fontname="china-s", fontsize=12)
    chars = []
    raw = page.get_text("rawdict")
    for block in raw["blocks"]:
        if block.get("type", 0) != 0:
            continue
        for line in block["lines"]:
            for sp in line["spans"]:
                for ch in sp.get("chars", []):
                    chars.append((ch["c"], ch["bbox"]))
    for idx in range(len(chars) - 1):
        if chars[idx][0] == "A" and chars[idx + 1][0] == "B":
            a, b = chars[idx][1], chars[idx + 1][1]
            page.draw_line((a[0], a[1] - 1.5), (b[2], a[1] - 1.5), width=0.8)
            break
    doc.save(str(pdf))
    doc.close()

    text = extract_text(pdf)
    assert "(AB)\u0305" in text


def test_pdf_chinese_fraction_and_multiple_inline_fractions(tmp_path):
    import pymupdf

    pdf = tmp_path / "中式分式.pdf"
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=400)
    # 中文分子分母的分式
    page.insert_text((72, 100), "此时 P(A) =", fontname="china-s", fontsize=12)
    page.insert_text((170, 88), "A包含的样本点数", fontname="china-s", fontsize=10)
    page.insert_text((170, 112), "S中样本点总数", fontname="china-s", fontsize=10)
    page.draw_line((168, 96), (258, 96), width=0.8)
    page.insert_text((270, 100), "= m/n。", fontname="china-s", fontsize=12)
    # 同一行两个分式 1/4 与 1/8
    page.insert_text((72, 150), "练习：P(A) =", fontname="china-s", fontsize=12)
    page.insert_text((165, 142), "1", fontname="helv", fontsize=8)
    page.insert_text((165, 157), "4", fontname="helv", fontsize=8)
    page.draw_line((164.5, 148), (170, 148), width=0.6)
    page.insert_text((180, 150), "，P(AC) =", fontname="china-s", fontsize=12)
    page.insert_text((255, 142), "1", fontname="helv", fontsize=8)
    page.insert_text((255, 157), "8", fontname="helv", fontsize=8)
    page.draw_line((254.5, 148), (260, 148), width=0.6)
    page.insert_text((268, 150), "，求概率。", fontname="china-s", fontsize=12)
    doc.save(str(pdf))
    doc.close()

    text = extract_text(pdf)
    assert "(A包含的样本点数)/(S中样本点总数)" in text
    assert text.count("1/4") >= 1 and text.count("1/8") >= 1
    assert "练习：P(A) =1/4" in text
    assert "P(AC) =1/8" in text


def test_docx_omml_bar_and_accent_math(tmp_path):
    path = tmp_path / "概率公式.docx"
    body = (
        "<w:p><w:r><w:t>对立事件：</w:t></w:r>"
        "<m:oMath><m:bar><m:barPr><m:pos m:val=\"top\"/></m:barPr>"
        "<m:e><m:r><m:t>A</m:t></m:r></m:e></m:bar></m:oMath>"
        "<w:r><w:t>，且 </w:t></w:r>"
        "<m:oMath><m:bar><m:barPr><m:pos m:val=\"top\"/></m:barPr>"
        "<m:e><m:r><m:t>AB</m:t></m:r></m:e></m:bar></m:oMath>"
        "<w:r><w:t> 表示 A、B 不同时发生。</w:t></w:r></w:p>"
        "<w:p><m:oMath><m:acc><m:accPr><m:chr m:val=\"̂\"/></m:accPr>"
        "<m:e><m:r><m:t>p</m:t></m:r></m:e></m:acc></m:oMath>"
        "<w:r><w:t> 为估计值，单位：无。</w:t></w:r></w:p>"
    )
    _write_docx(path, body)
    raw = extract_text(path)
    assert "A\u0305" in raw and "(AB)\u0305" in raw
    assert "p\u0302" in raw
    assert "A、B 不同时发生" in raw


def test_normalize_math_text_handles_nested_structures():
    assert normalize_math_text(r"\frac{\frac{a}{b}}{c}") == "(a/b)/c"
    assert normalize_math_text(r"\sqrt[3]{x}") == "³√(x)"
    assert normalize_math_text(r"x^{2} + y_{1}^{2} = r^2") == "x² + y₁² = r²"
    assert normalize_math_text(r"\left( \frac{1}{2} \right)^2") == "(1/2)²"
    assert normalize_math_text("F＝ma，a＝F／m") == "F=ma，a=F/m"
    assert normalize_math_text("集合 {1, 2} 保持不变") == "集合 {1, 2} 保持不变"
    assert normalize_math_text("价格 $5 与 $10 不同") == "价格 $5 与 $10 不同"


def test_math_alphanumeric_letters_normalized_to_ascii():
    # 数学斜体/粗体字母（U+1D400–1D7FF）还原成普通字母，才能参与关键词匹配与上划线附着
    assert normalize_math_text("𝑋⋅𝑋̅= 0，𝐴𝐵= 1") == "X⋅X̅= 0，AB= 1"
    from app.core.documents import _map_pdf_glyph

    assert _map_pdf_glyph("LatinModernMath-Regular", "𝑋") == "X"
    assert _map_pdf_glyph("LatinModernMath-Regular", "𝑤") == "w"
    assert _map_pdf_glyph("CMEX10", "∑") == "∑"


def test_cmex_glyph_mapping_for_integrals_braces_and_delimiters():
    from app.core.documents import _map_pdf_glyph

    # 大运算符与定界符：不能把 ∫ 映射成 ∐、∑ 映射成 ⨁、括号变成控制字符
    assert _map_pdf_glyph("CMEX10", "R") == "∫"
    assert _map_pdf_glyph("CMEX10", "Z") == "∫"
    assert _map_pdf_glyph("CMEX10", "P") == "∑"
    assert _map_pdf_glyph("CMEX10", "X") == "∑"
    assert _map_pdf_glyph("CMEX10", "p") == "√"
    assert _map_pdf_glyph("CMEX10", "\x00") == "("
    assert _map_pdf_glyph("CMEX10", "\x01") == ")"
    assert _map_pdf_glyph("CMEX10", "\x02") == "["
    assert _map_pdf_glyph("CMEX10", "\x03") == "]"
    assert _map_pdf_glyph("CMEX10", "\uf8f1") == "⎧"
    assert _map_pdf_glyph("CMEX10", "\uf8f2") == "⎨"
    assert _map_pdf_glyph("CMEX10", "\uf8f3") == "⎩"
    assert _map_pdf_glyph("CMEX10", "\uf8f4") == "⎪"
    assert _map_pdf_glyph("CMEX10", "\x0c") == ""


def test_cmex_brace_tokens_compose_piecewise_function_lines():
    from app.core.documents import (
        _BraceToken,
        _PdfLine,
        _PdfSegment,
        _compose_piecewise,
        _segments_to_text,
    )

    def mk(segments, y0, y1):
        line = _PdfLine(segments=[_PdfSegment(t, x0, x1, 10.0) for t, x0, x1 in segments])
        line.x0 = min(x0 for _, x0, _ in segments)
        line.x1 = max(x1 for _, _, x1 in segments)
        line.y0, line.y1 = y0, y1
        return line

    lines = [
        mk([("f(x) =", 100, 130)], 90, 101),
        mk([("cx, 0≤x≤4", 150, 230)], 85, 96),
        mk([("0,", 150, 158)], 105, 116),
        mk([("其他", 175, 200)], 105, 116),
    ]
    braces = [
        _BraceToken(135, 75, 145, 86, "⎧"),
        _BraceToken(135, 84, 145, 95, "⎨"),
        _BraceToken(135, 103, 145, 114, "⎩"),
    ]
    out = _compose_piecewise(lines, braces)
    texts = sorted(_segments_to_text(l.segments) for l in out)
    assert texts == ["f(x) = { cx, 0≤x≤4；0, 其他 }。"]
    # 再运行一次不应重复组合或产生括号乱码
    again = _compose_piecewise(out, braces)
    assert len(again) == 1 and "⎧" not in _segments_to_text(again[0].segments)


def test_cmex_big_operator_limits_attach_without_grabbing_next_line(tmp_path):
    from app.core.documents import _PdfSpan, _attach_big_operator_limits

    def sp(text, x0, y0, x1, y1, size, baseline, font):
        return _PdfSpan(
            text=text, x0=x0, y0=y0, x1=x1, y1=y1, size=size, baseline=baseline,
            flags=0, block=0, chars=[[text, (x0, y0, x1, y1)]], font=font,
        )

    op = sp("∑", 221.3, 164.6, 234.6, 173.6, 9.0, 171.8, "CMEX9")
    upper = sp("n+1", 221.0, 164.4, 234.8, 170.3, 6.0, 169.0, "CMMI6")
    lower = sp("i=1", 222.0, 186.0, 233.9, 192.0, 6.0, 190.7, "CMMI6")
    main = sp("(n-i+1)", 240.0, 173.3, 300.0, 182.2, 9.0, 180.3, "CMR9")
    next_line = sp("所以", 62.4, 196.0, 90.0, 206.0, 10.9, 204.8, "SimSun")
    out = _attach_big_operator_limits([op, upper, lower, main, next_line])
    texts = [s.text for s in out]
    assert any(t.startswith("∑") and "ᵢ₌₁" in t and "ⁿ⁺¹" in t for t in texts)
    assert "n+1" not in texts and "i=1" not in texts
    assert "所以" in texts


def test_overline_char_does_not_attach_to_neighbour_digit():
    from app.core.documents import _PdfSpan, _attach_overline_chars

    minus = _PdfSpan(
        text="−", x0=471.7, y0=196.1, x1=480.2, y1=207.0, size=10.9, baseline=204.8,
        flags=0, block=0, chars=[["−", (471.7, 196.1, 480.2, 207.0)]], font="CMSY10",
    )
    eight = _PdfSpan(
        text="8", x0=483.0, y0=202.3, x1=487.3, y1=210.3, size=8.0, baseline=208.55,
        flags=0, block=0, chars=[["8", (483.0, 202.3, 487.3, 210.3)]], font="CMR8",
    )
    out = _attach_overline_chars([minus, eight])
    texts = [s.text for s in out]
    assert "8" in texts
    assert any("−" in t for t in texts)


def test_pdf_adjacent_superscript_spans_merge_into_one_exponent(tmp_path):
    path = tmp_path / "sup_merge.pdf"
    doc = pymupdf.open()
    page = doc.new_page(width=400, height=200)
    page.insert_text((72, 100), "e", fontname="helv", fontsize=12)
    page.insert_text((82, 96), "-", fontname="helv", fontsize=8)
    page.insert_text((87, 96), "2x", fontname="helv", fontsize=8)
    page.insert_text((105, 100), "，单位：无。", fontname="china-s", fontsize=12)
    doc.save(str(path))
    doc.close()
    text = extract_text(path)
    assert "e^(-" in text
    assert "2x)" in text
    assert "e^(-)2x" not in text


def test_split_chunks_handles_numbered_and_spaced_chapter_headings():
    from app.core.documents import _match_heading

    # 表格行含分号/逗号，不是标题
    assert _match_heading("一、选择题 5 题 15 分；最大值的概率") is None
    assert _match_heading("1.1、1.2") is None
    assert _match_heading("1.1 基本概念（掌握）") == "1.1 基本概念（掌握）"
    assert _match_heading("第 1 章绪论") == "第 1 章绪论"

    text = (
        "封面总览\n课程地图\n第 1 章绪论\n片段一\n"
        "1.1 基本概念（掌握）\n内容甲。\n"
        "1.2 算法（掌握）\n内容乙。\n"
    )
    chunks = split_chunks(text)
    # 第一个编号小节前的封面/目录碎片合并为一个无标题片段，不再产生假章节标题
    assert [c.title for c in chunks] == ["", "1.1 基本概念（掌握）", "1.2 算法（掌握）"]
    assert "封面总览" in chunks[0].content and "片段一" in chunks[0].content

    chunks2 = split_chunks("第 1 章 绪论\n本章要求\n1.1 基本概念\n正文")
    assert [c.title for c in chunks2] == ["第 1 章 绪论", "1.1 基本概念"]


def test_purify_keeps_repeated_short_headings_and_avoids_double_punctuation():
    text = "第 1 章绪论\n内容一。\n第 1 章绪论\n内容二。\n第 1 章绪论\n内容三。"
    out = purify_text(text)
    assert out.count("第 1 章绪论") == 3
    from app.core.purify import purify_text as purify

    merged = purify("公式：\nf(x) = x，\n则 f(1)=1，单位：无。")
    assert "。，" not in merged


def test_math_alphanumeric_letters_normalized_to_ascii():
    # 数学斜体/粗体字母（U+1D400–1D7FF）还原成普通字母，才能参与关键词匹配与上划线附着
    assert normalize_math_text("𝑋⋅𝑋̅= 0，𝐴𝐵= 1") == "X⋅X̅= 0，AB= 1"
    from app.core.documents import _map_pdf_glyph

    assert _map_pdf_glyph("LatinModernMath-Regular", "𝑋") == "X"
    assert _map_pdf_glyph("LatinModernMath-Regular", "𝑤") == "w"
    assert _map_pdf_glyph("CMEX10", "∑") == "∑"


def test_cmex_glyph_mapping_for_integrals_braces_and_delimiters():
    from app.core.documents import _map_pdf_glyph

    # 大运算符与定界符：不能把 ∫ 映射成 ∐、∑ 映射成 ⨁、括号变成控制字符
    assert _map_pdf_glyph("CMEX10", "R") == "∫"
    assert _map_pdf_glyph("CMEX10", "Z") == "∫"
    assert _map_pdf_glyph("CMEX10", "P") == "∑"
    assert _map_pdf_glyph("CMEX10", "X") == "∑"
    assert _map_pdf_glyph("CMEX10", "p") == "√"
    assert _map_pdf_glyph("CMEX10", "\x00") == "("
    assert _map_pdf_glyph("CMEX10", "\x01") == ")"
    assert _map_pdf_glyph("CMEX10", "\x02") == "["
    assert _map_pdf_glyph("CMEX10", "\x03") == "]"
    assert _map_pdf_glyph("CMEX10", "\uf8f1") == "⎧"
    assert _map_pdf_glyph("CMEX10", "\uf8f2") == "⎨"
    assert _map_pdf_glyph("CMEX10", "\uf8f3") == "⎩"
    assert _map_pdf_glyph("CMEX10", "\uf8f4") == "⎪"
    assert _map_pdf_glyph("CMEX10", "\x0c") == ""


def test_cmex_brace_tokens_compose_piecewise_function_lines():
    from app.core.documents import (
        _BraceToken,
        _PdfLine,
        _PdfSegment,
        _compose_piecewise,
        _segments_to_text,
    )

    def mk(segments, y0, y1):
        line = _PdfLine(segments=[_PdfSegment(t, x0, x1, 10.0) for t, x0, x1 in segments])
        line.x0 = min(x0 for _, x0, _ in segments)
        line.x1 = max(x1 for _, _, x1 in segments)
        line.y0, line.y1 = y0, y1
        return line

    lines = [
        mk([("f(x) =", 100, 130)], 90, 101),
        mk([("cx, 0≤x≤4", 150, 230)], 85, 96),
        mk([("0,", 150, 158)], 105, 116),
        mk([("其他", 175, 200)], 105, 116),
    ]
    braces = [
        _BraceToken(135, 75, 145, 86, "⎧"),
        _BraceToken(135, 84, 145, 95, "⎨"),
        _BraceToken(135, 103, 145, 114, "⎩"),
    ]
    out = _compose_piecewise(lines, braces)
    texts = sorted(_segments_to_text(l.segments) for l in out)
    assert texts == ["f(x) = { cx, 0≤x≤4；0, 其他 }。"]
    # 再运行一次不应重复组合或产生括号乱码
    again = _compose_piecewise(out, braces)
    assert len(again) == 1 and "⎧" not in _segments_to_text(again[0].segments)


def test_cmex_big_operator_limits_attach_without_grabbing_next_line(tmp_path):
    from app.core.documents import _PdfSpan, _attach_big_operator_limits

    def sp(text, x0, y0, x1, y1, size, baseline, font):
        return _PdfSpan(
            text=text, x0=x0, y0=y0, x1=x1, y1=y1, size=size, baseline=baseline,
            flags=0, block=0, chars=[[text, (x0, y0, x1, y1)]], font=font,
        )

    op = sp("∑", 221.3, 164.6, 234.6, 173.6, 9.0, 171.8, "CMEX9")
    upper = sp("n+1", 221.0, 164.4, 234.8, 170.3, 6.0, 169.0, "CMMI6")
    lower = sp("i=1", 222.0, 186.0, 233.9, 192.0, 6.0, 190.7, "CMMI6")
    main = sp("(n-i+1)", 240.0, 173.3, 300.0, 182.2, 9.0, 180.3, "CMR9")
    next_line = sp("所以", 62.4, 196.0, 90.0, 206.0, 10.9, 204.8, "SimSun")
    out = _attach_big_operator_limits([op, upper, lower, main, next_line])
    texts = [s.text for s in out]
    assert any(t.startswith("∑") and "ᵢ₌₁" in t and "ⁿ⁺¹" in t for t in texts)
    assert "n+1" not in texts and "i=1" not in texts
    assert "所以" in texts


def test_overline_char_does_not_attach_to_neighbour_digit():
    from app.core.documents import _PdfSpan, _attach_overline_chars

    minus = _PdfSpan(
        text="−", x0=471.7, y0=196.1, x1=480.2, y1=207.0, size=10.9, baseline=204.8,
        flags=0, block=0, chars=[["−", (471.7, 196.1, 480.2, 207.0)]], font="CMSY10",
    )
    eight = _PdfSpan(
        text="8", x0=483.0, y0=202.3, x1=487.3, y1=210.3, size=8.0, baseline=208.55,
        flags=0, block=0, chars=[["8", (483.0, 202.3, 487.3, 210.3)]], font="CMR8",
    )
    out = _attach_overline_chars([minus, eight])
    texts = [s.text for s in out]
    assert "8" in texts
    assert any("−" in t for t in texts)


def test_pdf_adjacent_superscript_spans_merge_into_one_exponent(tmp_path):
    path = tmp_path / "sup_merge.pdf"
    doc = pymupdf.open()
    page = doc.new_page(width=400, height=200)
    page.insert_text((72, 100), "e", fontname="helv", fontsize=12)
    page.insert_text((82, 96), "-", fontname="helv", fontsize=8)
    page.insert_text((87, 96), "2x", fontname="helv", fontsize=8)
    page.insert_text((105, 100), "，单位：无。", fontname="china-s", fontsize=12)
    doc.save(str(path))
    doc.close()
    text = extract_text(path)
    assert "e^(-" in text
    assert "2x)" in text
    assert "e^(-)2x" not in text


def test_split_chunks_handles_numbered_and_spaced_chapter_headings():
    from app.core.documents import _match_heading

    # 表格行含分号/逗号，不是标题
    assert _match_heading("一、选择题 5 题 15 分；最大值的概率") is None
    assert _match_heading("1.1、1.2") is None
    assert _match_heading("1.1 基本概念（掌握）") == "1.1 基本概念（掌握）"
    assert _match_heading("第 1 章绪论") == "第 1 章绪论"

    text = (
        "封面总览\n课程地图\n第 1 章绪论\n片段一\n"
        "1.1 基本概念（掌握）\n内容甲。\n"
        "1.2 算法（掌握）\n内容乙。\n"
    )
    chunks = split_chunks(text)
    # 第一个编号小节前的封面/目录碎片合并为一个无标题片段，不再产生假章节标题
    assert [c.title for c in chunks] == ["", "1.1 基本概念（掌握）", "1.2 算法（掌握）"]
    assert "封面总览" in chunks[0].content and "片段一" in chunks[0].content

    chunks2 = split_chunks("第 1 章 绪论\n本章要求\n1.1 基本概念\n正文")
    assert [c.title for c in chunks2] == ["第 1 章 绪论", "1.1 基本概念"]


def test_purify_keeps_repeated_short_headings_and_avoids_double_punctuation():
    text = "第 1 章绪论\n内容一。\n第 1 章绪论\n内容二。\n第 1 章绪论\n内容三。"
    out = purify_text(text)
    assert out.count("第 1 章绪论") == 3
    from app.core.purify import purify_text as purify

    merged = purify("公式：\nf(x) = x，\n则 f(1)=1，单位：无。")
    assert "。，" not in merged
