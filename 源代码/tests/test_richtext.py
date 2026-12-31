from app.ui.richtext import find_formulas, to_rich_text


def test_formula_spans_detect_math_expressions():
    text = "由洛伦兹变换Δt′ = γ(Δt - uΔx/c²)，当S系中Δx = 0时，Δt′ = -γuΔx/c² ≠ 0，因此两事件不同时。"
    formulas = [text[a:b] for a, b in find_formulas(text)]
    assert formulas == ["Δt′ = γ(Δt - uΔx/c²)", "Δx = 0", "Δt′ = -γuΔx/c² ≠ 0"]

    text2 = "由公式 x² + y² = r² 得 1/√(1-u²/c²)，常数 b≈2.898×10⁻³ m·K。"
    formulas2 = [text2[a:b] for a, b in find_formulas(text2)]
    assert "x² + y² = r²" in formulas2
    assert "1/√(1-u²/c²)" in formulas2
    assert "b≈2.898×10⁻³ m·K" in formulas2


def test_plain_text_and_english_words_are_not_formula():
    for text in (
        "函数 f(x) 在点 x0 处可导，连续不一定可导。",
        "第 1 章 极限 与 18.2 节",
        "AI-powered tool and/or test",
        "2026-12-31 10:24",
    ):
        assert find_formulas(text) == [], text


def test_to_rich_text_wraps_formula_in_code_box_and_escapes_html():
    html = to_rich_text("由公式 F = ma（当 m>0）可得。")
    assert "background-color" in html
    assert "Consolas" in html
    assert "F = ma" in html
    # 未匹配的普通文本做 HTML 转义
    html2 = to_rich_text("当 a<b 且 c>d 时")
    assert "&lt;" in html2 and "&gt;" in html2
    # 没有公式时保持纯文本（仅做转义）
    assert to_rich_text("依据极限定义。") == "依据极限定义。"
