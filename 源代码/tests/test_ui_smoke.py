import time

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLabel, QPushButton

from app.core.ai_client import AiError
from app.core.models import Chunk, Document, Question, QuestionSet
from app.core.store import Store
from app.ui.main_window import MainWindow
from app.ui.pages.generate_page import GeneratePage
from app.ui.pages.import_page import DocCard
from app.ui.widgets import QuestionCard


def _wait_until(qapp, predicate, timeout=4.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        qapp.processEvents()
        if predicate():
            return True
        time.sleep(0.02)
    return False


def _sample_doc(doc_id="d1"):
    return Document(
        id=doc_id,
        name="高数复习.md",
        source_path="C:/tmp/高数复习.md",
        added_at="2026-12-31 10:00",
        char_count=24,
        chunks=[Chunk(id="c001", title="第一章 极限", content="极限的定义与性质。")],
    )


def _sample_set(set_id="s1"):
    return QuestionSet(
        id=set_id,
        doc_id="d1",
        doc_name="高数复习.md",
        mode="generate",
        created_at="2026-12-31 10:01",
        provider_name="DeepSeek",
        model="deepseek-chat",
        questions=[
            Question(
                type="单选题",
                stem="极限的定义是什么？",
                options=["A. 选项一", "B. 选项二", "C. 选项三", "D. 选项四"],
                answer="A",
                explanation="依据极限定义。",
                knowledge_point="极限",
                difficulty="简单",
            ),
            Question(
                type="判断题",
                stem="函数在一点可导必连续。",
                answer="正确",
                explanation="可导必连续。",
                knowledge_point="导数",
                difficulty="中等",
            ),
        ],
    )


def _configure(store):
    store.save_provider_config("deepseek", "deepseek-chat", "sk-test")


def test_navigation_switches_pages_in_same_window(qapp, tmp_path):
    win = MainWindow(Store(tmp_path / "data"))
    try:
        assert win.stack.count() == 6
        for key in ("import", "generate", "bank", "mistakes", "settings", "home"):
            win.navigate(key)
            assert win.stack.currentWidget() is win.pages[key]
            assert win._nav_buttons[key].isChecked()
    finally:
        win.close()


def test_import_page_imports_and_handles_errors(qapp, tmp_path):
    store = Store(tmp_path / "data")
    win = MainWindow(store)
    try:
        win.navigate("import")
        page = win.pages["import"]
        assert page._stack.currentWidget() is page._library_page
        assert not page._library_empty.isHidden()
        notes = tmp_path / "notes.md"
        notes.write_text("# 第一章 极限\n极限的定义。\n# 第二章 导数\n导数的定义。", encoding="utf-8")
        imported = page.import_paths([str(notes)])
        assert len(imported) == 1
        assert page._list_title.text() == "资料库（1）"
        assert page._library_empty.isHidden()
        cards = page.findChildren(DocCard)
        assert len(cards) == 1
        # 导入后仍停留在资料库页
        assert page._stack.currentWidget() is page._library_page

        # 双击资料卡片 → 进入独立详情页
        card = cards[0]
        card.double_clicked.emit(card.doc_id)
        qapp.processEvents()
        assert page._stack.currentWidget() is page._detail_page
        assert "notes.md" in page._detail_name.text()
        # 详情页底部是知识点卡片
        assert page._detail_scroll.vbox.count() == 2

        # 左上角「返回」回到资料库；再次双击同一资料仍进入详情（不再切换关闭）
        page._back_btn.click()
        qapp.processEvents()
        assert page._stack.currentWidget() is page._library_page
        cards = page.findChildren(DocCard)
        cards[0].double_clicked.emit(cards[0].doc_id)
        qapp.processEvents()
        assert page._stack.currentWidget() is page._detail_page
        page._back_btn.click()
        qapp.processEvents()

        bad = tmp_path / "table.xlsx"
        bad.write_text("x", encoding="utf-8")
        page.import_paths([str(bad)])
        assert not page._error_label.isHidden()
        assert "不支持" in page._error_label.text()
        assert len(store.list_documents()) == 1
        assert page._stack.currentWidget() is page._library_page
    finally:
        win.close()


def test_import_library_grid_three_columns_and_full_width_drop_zone(qapp, tmp_path):
    store = Store(tmp_path / "data")
    win = MainWindow(store)
    try:
        win.resize(1200, 800)
        win.show()
        win.navigate("import")
        page = win.pages["import"]
        paths = []
        for i in range(5):
            f = tmp_path / f"资料{i}.md"
            f.write_text(f"# 第一章 主题{i}\n内容{i}", encoding="utf-8")
            paths.append(str(f))
        page.import_paths(paths)
        qapp.processEvents()

        # 拖入框横向拉满资料库内容区，标题/提示居中
        assert page._drop_zone.width() > 600
        assert abs(page._drop_zone.width() - (page._library_page.width() - 56)) <= 8
        labels = [lbl for lbl in page._drop_zone.findChildren(QLabel) if lbl.text() == "拖入知识点文档"]
        assert labels and labels[0].alignment() & Qt.AlignHCenter

        # 资料库：从左到右一行三个，满了换行
        grid = page._grid
        assert grid is not None
        assert page.findChildren(DocCard).__len__() == 5
        cards = [grid.itemAtPosition(0, col).widget() for col in range(3)]
        cards += [grid.itemAtPosition(1, col).widget() for col in range(2)]
        assert all(isinstance(card, DocCard) for card in cards)
        assert grid.itemAtPosition(0, 3) is None
        assert grid.itemAtPosition(1, 2) is None
        row0 = [card.geometry() for card in cards[:3]]
        row1 = [card.geometry() for card in cards[3:]]
        assert row0[0].y() == row0[1].y() == row0[2].y()
        assert row0[0].x() < row0[1].x() < row0[2].x()
        assert row1[0].y() > row0[0].y() and row1[1].y() == row1[0].y()
        assert abs(row1[0].x() - row0[0].x()) <= 2
        assert abs(row1[1].x() - row0[1].x()) <= 2

        # 双击切换到其他资料详情，删除后回到资料库并刷新网格
        cards[1].double_clicked.emit(cards[1].doc_id)
        qapp.processEvents()
        assert page._stack.currentWidget() is page._detail_page
        first_name = page._detail_name.text()
        page._back_btn.click()
        qapp.processEvents()
        cards[2].double_clicked.emit(cards[2].doc_id)
        qapp.processEvents()
        assert page._detail_name.text() != first_name
        page._delete_btn.click()
        page._delete_btn.click()
        qapp.processEvents()
        assert page._stack.currentWidget() is page._library_page
        assert page._list_title.text() == "资料库（4）"
        assert len(page.findChildren(DocCard)) == 4
    finally:
        win.close()


def test_custom_title_bar_matches_frameless_window(qapp, tmp_path):
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QPushButton

    win = MainWindow(Store(tmp_path / "data"))
    try:
        assert bool(win.windowFlags() & Qt.FramelessWindowHint)
        assert win._title_bar.objectName() == "TitleBar"
        texts = {b.text() for b in win._title_bar.findChildren(QPushButton)}
        assert {"−", "□", "×"} <= texts
        assert win._size_grip is not None
        win.show()
        qapp.processEvents()
        win._title_bar.toggle_maximized()
        qapp.processEvents()
        win._title_bar.toggle_maximized()
        qapp.processEvents()
        assert not win.isMaximized()
    finally:
        win.close()


def test_settings_fixed_provider_and_endpoint(qapp, tmp_path):
    store = Store(tmp_path / "data")
    win = MainWindow(store)
    try:
        win.navigate("settings")
        page = win.pages["settings"]
        assert page._provider_combo.count() == 8
        assert page._endpoint_edit.isReadOnly()
        index = page._provider_combo.findData("deepseek")
        page._provider_combo.setCurrentIndex(index)
        assert page._endpoint_edit.text() == "https://api.deepseek.com/v1"
        page._model_combo.setCurrentText("deepseek-v4-pro")
        page._key_edit.setText("sk-demo")
        page.save_config()
        config = store.active_config()
        assert config is not None
        assert config.provider.id == "deepseek"
        assert config.model == "deepseek-v4-pro"
        assert "已保存" in page._status_label.text()
        # 保存后概览出现当前使用
        texts = [w.text() for w in page._overview_layout.parentWidget().findChildren(QLabel)]
        assert "当前使用" in texts
        # 切换服务商后地址自动变化、模型列表随之切换
        page._provider_combo.setCurrentIndex(page._provider_combo.findData("claude"))
        assert page._endpoint_edit.text() == "https://api.anthropic.com/v1"
        assert page._model_combo.currentText().startswith("claude")
    finally:
        win.close()


def test_settings_model_manual_input_and_saved_models(qapp, tmp_path):
    store = Store(tmp_path / "data")
    store.save_provider_models("deepseek", ["deepseek-chat", "deepseek-reasoner", "deepseek-new-2027"])
    win = MainWindow(store)
    try:
        win.navigate("settings")
        page = win.pages["settings"]
        assert page._model_combo.isEditable()
        assert page._fetch_btn.isEnabled()
        page._provider_combo.setCurrentIndex(page._provider_combo.findData("deepseek"))
        items = [page._model_combo.itemText(i) for i in range(page._model_combo.count())]
        assert items == ["deepseek-chat", "deepseek-reasoner", "deepseek-new-2027"]
        page._model_combo.setEditText("my-custom-model-2027")
        page._key_edit.setText("sk-manual")
        page.save_config()
        config = store.active_config()
        assert config is not None
        assert config.model == "my-custom-model-2027"
        assert config.provider.base_url == "https://api.deepseek.com/v1"
        assert page._endpoint_edit.text() == "https://api.deepseek.com/v1"
        page._provider_combo.setCurrentIndex(page._provider_combo.findData("qwen"))
        page._provider_combo.setCurrentIndex(page._provider_combo.findData("deepseek"))
        assert page._model_combo.currentText() == "my-custom-model-2027"
    finally:
        win.close()


def test_settings_fetch_models_flow(qapp, tmp_path, monkeypatch):
    store = Store(tmp_path / "data")
    win = MainWindow(store)
    try:
        win.navigate("settings")
        page = win.pages["settings"]
        page._provider_combo.setCurrentIndex(page._provider_combo.findData("deepseek"))
        page.fetch_models()
        assert page._worker is None
        assert "API Key" in page._status_label.text()

        page._key_edit.setText("sk-fetch")
        captured = {}

        def fake_list(config):
            captured["config"] = config
            return ["deepseek-flash", "deepseek-v4-pro", "deepseek-v9"]

        monkeypatch.setattr("app.ui.pages.settings_page.list_models", fake_list)
        page.fetch_models()
        assert _wait_until(
            qapp,
            lambda: page._worker is None
            and page._fetch_btn.isEnabled()
            and "deepseek-v9" in [page._model_combo.itemText(i) for i in range(page._model_combo.count())],
        )
        assert captured["config"].api_key == "sk-fetch"
        assert store.provider_models("deepseek") == ["deepseek-flash", "deepseek-v4-pro", "deepseek-v9"]
        assert "已获取 3 个模型" in page._status_label.text()
        assert page._model_combo.currentText() == "deepseek-flash"

        def failing(_config):
            raise AiError("API Key 无效或没有访问权限")

        monkeypatch.setattr("app.ui.pages.settings_page.list_models", failing)
        before = [page._model_combo.itemText(i) for i in range(page._model_combo.count())]
        page.fetch_models()
        assert _wait_until(
            qapp,
            lambda: page._worker is None and page._fetch_btn.isEnabled() and "失败" in page._status_label.text(),
        )
        after = [page._model_combo.itemText(i) for i in range(page._model_combo.count())]
        assert before == after
        assert "API Key 无效" in page._status_label.text()
    finally:
        win.close()


def test_settings_model_dropdown_opens_from_arrow(qapp, tmp_path):
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtTest import QTest

    store = Store(tmp_path / "data")
    store.save_provider_config("deepseek", "deepseek-chat", "sk-test")
    win = MainWindow(store)
    try:
        win.show()
        win.navigate("settings")
        page = win.pages["settings"]
        page._provider_combo.setCurrentIndex(page._provider_combo.findData("deepseek"))
        qapp.processEvents()
        combo = page._model_combo
        assert combo.count() >= 2
        # 点击右侧箭头区域应展开模型下拉列表
        QTest.mouseClick(combo, Qt.LeftButton, pos=QPoint(combo.width() - 10, combo.height() // 2))
        assert _wait_until(qapp, lambda: combo.view().isVisible(), timeout=1.5)
        assert combo.view().model().rowCount() == combo.count()
        combo.hidePopup()
    finally:
        win.close()


def test_generate_page_flow_and_render(qapp, tmp_path, monkeypatch):
    store = Store(tmp_path / "data")
    store.add_document(_sample_doc())
    _configure(store)
    win = MainWindow(store)
    try:
        win.navigate("generate")
        page = win.pages["generate"]
        assert isinstance(page, GeneratePage)
        assert page._doc_combo.count() == 1
        assert "DeepSeek" in page._model_label.text()
        assert page._stack.currentWidget() is page._setup_page
        assert {b.text() for b in page._mode_buttons.values()} == {"AI 原创出题", "查找对应题目", "混合出题"}

        qset = _sample_set()
        captured = {}

        def fake_generate(store_, doc, **kwargs):
            captured.update(kwargs)
            store_.add_set(qset)
            return qset

        monkeypatch.setattr("app.ui.pages.generate_page.generate_questions", fake_generate)
        page._focus_edit.setText("极限")
        page.set_mode("find")
        page.start_generate()
        assert _wait_until(qapp, lambda: page._current_qset is qset and page._generate_btn.isEnabled())
        assert captured["mode"] == "find"
        assert captured["focus"] == "极限"
        assert captured["count"] == 5
        assert captured["per_knowledge_point"] is False
        assert page._generate_btn.text() == "开始生成"
        assert "2 题" in page._meta_label.text()
        # 生成后直接进入独立做题页，而不是和设置挤在同一页
        assert page._stack.currentWidget() is page._quiz_page
        assert "返回" in page._back_btn.text()
        assert page._export_btn.isEnabled()
        session = page._quiz.session
        assert session.total == 2

        # 选择题交互：点选 A → 提交 → 判对并展示精华知识点
        session.toggle_option(0)
        session.submit()
        page._quiz.refresh()
        assert session.states[0].submitted and session.states[0].is_correct is True
        texts = [lbl.text() for lbl in page._quiz.findChildren(QLabel)]
        assert any("精华知识点" == t for t in texts)
        assert any("依据极限定义" in t for t in texts)
        assert "教材要点" not in texts  # 只保留解析，不再展示教材要点

        # 做题页左上角「返回」回到出题设置，再切回做题页时会话状态保留
        page._back_btn.click()
        assert page._stack.currentWidget() is page._setup_page
        page.show_quiz()
        assert page._stack.currentWidget() is page._quiz_page
        assert session.states[0].is_correct is True

        # 下一题（判断题，正确答案“正确”），故意选“错误” → 答错 → 一键加入错题本
        page._quiz._next_btn.click()
        assert session.index == 1
        page._quiz._option_buttons[1].click()
        assert 1 in session.states[1].selected
        page._quiz._submit_btn.click()
        assert session.states[1].is_correct is False
        add_btn = next(b for b in page._quiz.findChildren(QPushButton) if b.text() == "加入错题本")
        add_btn.click()
        assert len(store.list_mistakes()) == 1
        assert session.states[1].in_mistakes is True

        # 上一题回看：已作答状态保留
        page._quiz._prev_btn.click()
        assert session.index == 0
        assert session.states[0].submitted and session.states[0].is_correct is True
        assert "已作答 2 / 2" in page._quiz._answered_label.text()

        page._export()
        exported = list(store.exports_dir.glob("*.md"))
        assert len(exported) == 1
        assert "极限的定义是什么" in exported[0].read_text(encoding="utf-8")
    finally:
        win.close()


def test_generate_page_blocks_without_config(qapp, tmp_path):
    store = Store(tmp_path / "data")
    store.add_document(_sample_doc())
    win = MainWindow(store)
    try:
        win.navigate("generate")
        page = win.pages["generate"]
        page.start_generate()
        assert not page._error_label.isHidden()
        assert "设置" in page._error_label.text()
        assert page._generate_btn.isEnabled()
        assert page._current_qset is None
    finally:
        win.close()


def _multi_doc():
    return Document(
        id="d3",
        name="大学物理.md",
        source_path="C:/tmp/大学物理.md",
        added_at="2026-12-31 10:00",
        char_count=90,
        chunks=[
            Chunk(id="c001", title="第一章 力学", content="牛顿第二定律 F=ma。"),
            Chunk(id="c002", title="第二章 热学", content="维恩位移定律 λmT=b。"),
            Chunk(id="c003", title="第三章 电磁学", content="法拉第电磁感应定律。"),
        ],
    )


def test_generate_per_knowledge_point_toggle_and_mixed_mode(qapp, tmp_path, monkeypatch):
    store = Store(tmp_path / "data")
    store.add_document(_multi_doc())
    _configure(store)
    win = MainWindow(store)
    try:
        win.navigate("generate")
        page = win.pages["generate"]
        assert page._per_kp_check.isChecked() is False
        assert page._count_spin.isEnabled() and page._minus_btn.isEnabled() and page._plus_btn.isEnabled()
        assert page._count_spin.value() == 5

        page.set_mode("mix")
        assert page._mode() == "mix"

        # 开启「每个知识点一道题」：数量自动等于知识点数，加减与自定义数量不可用
        page._per_kp_check.setChecked(True)
        qapp.processEvents()
        assert not page._count_spin.isEnabled()
        assert not page._minus_btn.isEnabled() and not page._plus_btn.isEnabled()
        assert page._count_spin.value() == 3
        assert not page._kp_hint.isHidden() and "3 道题" in page._kp_hint.text()

        # 聚焦知识点命中 1 个片段时，数量随之变为 1
        page._focus_edit.setText("第二章 热学")
        qapp.processEvents()
        assert page._count_spin.value() == 1
        page._focus_edit.setText("")
        qapp.processEvents()
        assert page._count_spin.value() == 3

        # 生成参数带上 per_knowledge_point 与混合模式；生成完成后进入做题页
        captured = {}
        qset = _sample_set("s-mix")
        qset.mode = "mix"

        def fake_generate(store_, doc, **kwargs):
            captured.update(kwargs)
            return qset

        monkeypatch.setattr("app.ui.pages.generate_page.generate_questions", fake_generate)
        page.start_generate()
        assert _wait_until(qapp, lambda: page._current_qset is qset and page._generate_btn.isEnabled())
        assert captured["mode"] == "mix"
        assert captured["per_knowledge_point"] is True
        assert captured["count"] == 3
        assert page._stack.currentWidget() is page._quiz_page
        assert "混合出题" in page._meta_label.text()

        # 关闭开关后恢复手动数量
        page.show_setup()
        page._per_kp_check.setChecked(False)
        qapp.processEvents()
        assert page._count_spin.isEnabled() and page._minus_btn.isEnabled() and page._plus_btn.isEnabled()
        assert page._count_spin.value() == 5
        assert page._kp_hint.isHidden()
    finally:
        win.close()


def test_quiz_essence_uses_larger_text_and_formula_code_box(qapp, tmp_path):
    from PySide6.QtCore import Qt

    store = Store(tmp_path / "data")
    doc = _sample_doc()
    store.add_document(doc)
    _configure(store)
    win = MainWindow(store)
    try:
        win.navigate("generate")
        page = win.pages["generate"]
        qset = _sample_set("s-formula")
        qset.questions[0].explanation = "由牛顿第二定律 F = ma 可知，加速度 a = F/m。"
        qset.questions[0].knowledge_point = "第一章 极限"
        qset.questions[0].answer = "A"
        page._on_generated(qset)
        qapp.processEvents()
        session = page._quiz.session
        session.toggle_option(0)
        session.submit()
        page._quiz.refresh()
        qapp.processEvents()

        essence_labels = [
            lbl for lbl in page._quiz.findChildren(QLabel) if lbl.objectName() == "EssenceText"
        ]
        assert essence_labels, "解析与教材要点应使用 EssenceText 样式（更大字号）"
        html_texts = [lbl.text() for lbl in essence_labels]
        assert any("F = ma" in t and "background-color" in t for t in html_texts)
        assert any("a = F/m" in t and "background-color" in t for t in html_texts)
        assert all(lbl.textFormat() == Qt.RichText for lbl in essence_labels)
    finally:
        win.close()


def test_bank_and_mistakes_empty_state_centered(qapp, tmp_path):
    win = MainWindow(Store(tmp_path / "data"))
    try:
        win.resize(1200, 800)
        win.show()
        for key, text in (("bank", "题库还是空的"), ("mistakes", "错题本还是空的")):
            win.navigate(key)
            qapp.processEvents()
            page = win.pages[key]
            empty = page._empty_state
            assert empty.isVisible()
            assert page._left_panel.isHidden()  # 空态隐藏左侧列表，让提示占满整页中部
            title = next(lbl for lbl in empty.findChildren(QLabel) if lbl.text() == text)
            center = title.mapTo(page, title.rect().center())
            assert abs(center.x() - page.width() / 2) <= 4
            assert page.height() * 0.4 < center.y() < page.height() * 0.7
    finally:
        win.close()


def test_quiz_card_fills_available_area(qapp, tmp_path):
    store = Store(tmp_path / "data")
    store.add_document(_sample_doc())
    _configure(store)
    win = MainWindow(store)
    try:
        win.resize(1200, 800)
        win.show()
        win.navigate("generate")
        page = win.pages["generate"]
        page._on_generated(_sample_set())
        for _ in range(3):
            qapp.processEvents()
        quiz = page._quiz
        assert quiz._current_card is not None
        viewport_height = quiz._scroll.viewport().height()
        assert viewport_height > 200
        assert quiz._current_card.height() >= viewport_height - 4
        assert quiz._current_card.width() >= quiz._scroll.viewport().width() - 8
        # 选项按钮之间留出明显间距，避免下方大片空白
        b0, b1 = quiz._option_buttons[0], quiz._option_buttons[1]
        assert b0.height() >= 40
        assert b1.y() - (b0.y() + b0.height()) >= 22

        # 作答后：反馈/正确答案/解析被推到卡片下方，且只保留解析（无教材要点）
        session = quiz.session
        session.toggle_option(0)
        session.submit()
        quiz.refresh()
        for _ in range(3):
            qapp.processEvents()
        card = quiz._current_card
        last_option = quiz._option_buttons[-1]
        feedback = next(lbl for lbl in card.findChildren(QLabel) if lbl.objectName() == "FeedbackCorrect")
        assert feedback.y() > last_option.y() + last_option.height() + 20
        card_texts = [lbl.text() for lbl in card.findChildren(QLabel)]
        assert "教材要点" not in card_texts
        essence_labels = [lbl for lbl in card.findChildren(QLabel) if lbl.objectName() == "EssenceText"]
        assert essence_labels
        essence_y = essence_labels[0].mapTo(card, essence_labels[0].rect().topLeft()).y()
        assert essence_y > feedback.y()
    finally:
        win.close()


def test_mistake_page_repractice_and_remove(qapp, tmp_path):
    store = Store(tmp_path / "data")
    store.add_document(_sample_doc())
    qset = _sample_set()
    store.add_mistake(qset.questions[0], doc_id="d1", doc_name="高数复习.md", source="s1")
    store.add_mistake(qset.questions[1], doc_id="d1", doc_name="高数复习.md", source="s1")
    win = MainWindow(store)
    try:
        win.navigate("mistakes")
        page = win.pages["mistakes"]
        assert page._list.count() == 2
        assert page._stack.currentWidget() is page._quiz
        session = page._quiz.session
        assert session.total == 2
        assert not page._quiz._prev_btn.isEnabled()

        # 错题重刷：当前是判断题（最新错题在前），选对并提交 → 出现「移出错题本」
        for correct_index in session.correct_indices():
            session.toggle_option(correct_index)
        assert session.submit() is True
        page._quiz.refresh()
        qapp.processEvents()
        remove_btn = next(b for b in page._quiz.findChildren(QPushButton) if b.text() == "移出错题本")
        remove_btn.click()
        qapp.processEvents()
        assert len(store.list_mistakes()) == 1
        assert page._list.count() == 1
        assert page._quiz.session.total == 1

        # 首页错题数量同步
        win.navigate("home")
        assert win.pages["home"]._mistake_value.text() == "1"

        # 错题清空后显示空态
        remaining = store.list_mistakes()[0]
        store.remove_mistake(remaining.id)
        win.navigate("mistakes")
        assert page._list.count() == 0
        assert page._stack.currentWidget() is page._empty_state
    finally:
        win.close()


def test_bank_page_filter_and_home_stats(qapp, tmp_path):
    store = Store(tmp_path / "data")
    store.add_document(_sample_doc())
    qset = _sample_set()
    store.add_set(qset)
    win = MainWindow(store)
    try:
        page = win.pages["bank"]
        win.navigate("bank")
        assert page._set_list.count() == 1
        assert not page._header_box.isHidden()
        assert page._scroll.vbox.count() == 3
        page._search_edit.setText("导数")
        assert page._scroll.vbox.count() == 2
        assert "筛选到 1 题" in page._meta_label.text()
        page._search_edit.setText("不存在的关键词")
        assert page._scroll.vbox.count() == 1
        page._search_edit.setText("")
        assert page._scroll.vbox.count() == 3
        page._toggle_answer()
        assert page._toggle_btn.text() == "显示答案"

        home = win.pages["home"]
        win.navigate("home")
        assert home._doc_value.text() == "1"
        assert home._set_value.text() == "1"
        assert home._question_value.text() == "2"
        assert home._model_label.text() == "未配置"

        win.open_bank_set(qset.id)
        assert win.stack.currentWidget() is page
        assert page._current_set_id == qset.id
    finally:
        win.close()
