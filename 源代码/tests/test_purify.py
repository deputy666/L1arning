from app.core.purify import purify_text


def test_removes_page_numbers_and_toc_lines():
    raw = (
        "目录\n"
        "第一章 极限 ........ 1\n"
        "第二章 导数 ........ 5\n"
        "- 12 -\n"
        "第 3 页 共 20 页\n"
        "Page 2 of 9\n"
        "12/20\n"
        "正文第一段内容。\n"
    )
    out = purify_text(raw)
    assert "目录" not in out
    assert "........" not in out
    assert "- 12 -" not in out
    assert "第 3 页" not in out
    assert "Page 2" not in out
    assert "12/20" not in out
    assert "正文第一段内容。" in out


def test_removes_watermarks_urls_separators_and_control_chars():
    raw = "更多资料关注公众号：xx\nwww.example.com\n=========\n★☆※◆\n正\u200b文\u3000内容\n"
    out = purify_text(raw)
    assert "公众号" not in out
    assert "example.com" not in out
    assert "=========" not in out
    assert "★" not in out
    assert out == "正文 内容"


def test_repeated_running_headers_kept_once():
    raw = (
        "高等数学复习讲义\n第一章 极限\n内容一。\n"
        "高等数学复习讲义\n内容二。\n"
        "高等数学复习讲义\n内容三。"
    )
    out = purify_text(raw)
    assert out.count("高等数学复习讲义") == 1
    assert "第一章 极限" in out
    assert "内容一。" in out and "内容三。" in out


def test_repeated_sentences_not_removed():
    raw = "可导必连续。\n内容一段。\n可导必连续。\n内容二段。\n可导必连续。"
    assert purify_text(raw).count("可导必连续。") == 3


def test_reflow_joins_wrapped_lines_but_keeps_headings_and_lists():
    raw = (
        "第一章 极限\n"
        "极限的定义是：当 x 趋近于 x0 时，函数值无限\n"
        "接近 A，则称 A 为极限。\n"
        "- 要点一\n"
        "- 要点二\n"
    )
    out = purify_text(raw)
    lines = out.split("\n")
    assert lines[0] == "第一章 极限"
    assert "函数值无限接近 A，则称 A 为极限。" in out
    assert "- 要点一" in lines
    assert "- 要点二" in lines


def test_purify_empty_input():
    assert purify_text("") == ""
    assert purify_text("   \n\n") == ""
