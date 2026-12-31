"""开发辅助：离屏渲染各页面截图，用于检查排版（不参与打包）。

用法：python scripts/screenshot.py [输出目录]
"""

from __future__ import annotations

import os
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("EXAM_REVIEW_HOME", tempfile.mkdtemp(prefix="examreview-preview-"))

from app.core.essence import prime_essence  # noqa: E402
from app.core.models import Chunk, Document, Question, QuestionSet  # noqa: E402
from app.core.store import Store  # noqa: E402
from app.main import build_app  # noqa: E402
from app.ui.main_window import MainWindow  # noqa: E402
from app.ui.splash import SplashScreen  # noqa: E402


def seed(store: Store) -> None:
    doc = Document(
        id="d1",
        name="高等数学（上）期末重点.md",
        source_path="D:/复习资料/高等数学（上）期末重点.md",
        added_at="2026-12-31 10:20",
        char_count=1520,
        chunks=[
            Chunk(
                id="c001",
                title="第一章 极限与连续",
                content="极限的定义：设函数 f(x) 在点 x0 的某去心邻域内有定义，若对任意给定的正数 ε，总存在正数 δ，"
                "使得当 0 < |x - x0| < δ 时，恒有 |f(x) - A| < ε，则称 A 为 f(x) 当 x→x0 时的极限。\n"
                "重要结论：函数在一点连续的条件是左极限、右极限存在且等于该点函数值。",
            ),
            Chunk(
                id="c002",
                title="第二章 导数与微分",
                content="导数定义：f'(x0) = lim(Δx→0) [f(x0+Δx) - f(x0)] / Δx。\n"
                "几何意义：曲线 y=f(x) 在点 (x0, f(x0)) 处切线的斜率。可导必连续，连续不一定可导。",
            ),
            Chunk(
                id="c003",
                title="第三章 中值定理",
                content="罗尔定理：若 f(x) 在 [a,b] 上连续、在 (a,b) 内可导，且 f(a)=f(b)，则存在 ξ∈(a,b) 使 f'(ξ)=0。\n"
                "拉格朗日中值定理：f(b)-f(a)=f'(ξ)(b-a)。",
            ),
        ],
    )
    store.add_document(doc)
    store.save_provider_config("deepseek", "deepseek-flash", "sk-demo")
    qset = QuestionSet(
            id="s1",
            doc_id="d1",
            doc_name="高等数学（上）期末重点.md",
            mode="generate",
            created_at="2026-12-31 10:24",
            provider_name="DeepSeek",
            model="deepseek-flash",
            questions=[
                Question(
                    type="单选题",
                    stem="设函数 f(x) 在点 x0 处可导，则下列结论正确的是（ ）。",
                    options=[
                        "A. f(x) 在 x0 处必连续",
                        "B. f(x) 在 x0 处不一定连续",
                        "C. f(x) 在 x0 处必可微但未必连续",
                        "D. f(x) 在 x0 处一定取得极值",
                    ],
                    answer="A",
                    explanation="可导必连续：由导数定义与极限运算法则可推出 f(x) 在 x0 处连续；连续不一定可导。",
                    knowledge_point="导数与连续的关系",
                    difficulty="简单",
                ),
                Question(
                    type="填空题",
                    stem="曲线 y = x² 在点 (1, 1) 处切线的斜率为 ______。",
                    options=[],
                    answer="2",
                    explanation="y' = 2x，在 x = 1 处斜率为 2。",
                    knowledge_point="导数的几何意义",
                    difficulty="简单",
                ),
                Question(
                    type="简答题",
                    stem="叙述罗尔定理的条件与结论，并说明三个条件缺一不可的理由。",
                    options=[],
                    answer="条件：f(x) 在 [a,b] 上连续，在 (a,b) 内可导，且 f(a)=f(b)；结论：存在 ξ∈(a,b)，使 f'(ξ)=0。"
                    "缺连续、可导或端点值相等等任一条，都可能找不到导数为零的点。",
                    explanation="可分别构造反例：如区间端点不等的直线函数、含尖点的绝对值函数、以及端点不等但连续可导的函数。",
                    knowledge_point="罗尔定理",
                    difficulty="中等",
                ),
            ],
        )
    store.add_set(qset)
    mistake, _added = store.add_mistake(
        qset.questions[2], doc_id="d1", doc_name=qset.doc_name, source="s1"
    )
    for q in qset.questions:
        prime_essence(store, q, doc)


def settle(app, ms: int = 200) -> None:
    """让布局、重绘与字体度量稳定下来再截图。"""
    deadline = time.time() + ms / 1000
    while time.time() < deadline:
        app.processEvents()
        time.sleep(0.01)


def main() -> None:
    out_dir = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "build" / "preview"
    out_dir.mkdir(parents=True, exist_ok=True)
    app = build_app(["screenshot"])
    store = Store()
    seed(store)

    # 启动载入动画预览
    splash = SplashScreen(duration_ms=400)
    splash.show()
    settle(app)
    splash.grab().save(str(out_dir / "00-splash.png"))
    splash._finish()
    app.processEvents()

    win = MainWindow(store)
    win.resize(1200, 800)
    win.show()
    settle(app)

    win.navigate("home")
    settle(app)
    win.grab().save(str(out_dir / "01-home.png"))

    win.navigate("import")
    settle(app)
    win.grab().save(str(out_dir / "02-import.png"))
    import_page = win.pages["import"]
    import_page._on_doc_double_clicked("d1")
    settle(app)
    win.grab().save(str(out_dir / "02b-import-detail.png"))
    import_page._back_btn.click()
    settle(app)

    win.navigate("generate")
    settle(app)
    win.grab().save(str(out_dir / "03-generate-setup.png"))

    page = win.pages["generate"]
    page._per_kp_check.setChecked(True)
    settle(app)
    win.grab().save(str(out_dir / "03b-generate-setup-per-kp.png"))
    page._per_kp_check.setChecked(False)
    settle(app)

    qset = store.list_sets()[0]
    page._on_generated(qset)
    settle(app)
    win.grab().save(str(out_dir / "04-quiz-page.png"))

    # 演示答对后的判分、精华知识点与上一题/下一题
    quiz = page._quiz
    session = quiz.session
    for correct_index in session.correct_indices():
        session.toggle_option(correct_index)
    session.submit()
    quiz.refresh()
    settle(app)
    win.grab().save(str(out_dir / "05-quiz-correct.png"))

    # 第二题（填空题）查看参考答案：展示字号与公式代码框
    quiz._next_btn.click()
    quiz._option_buttons = []
    session.reveal_answer()
    quiz.refresh()
    settle(app)
    win.grab().save(str(out_dir / "05b-quiz-formula.png"))

    win.navigate("bank")
    settle(app)
    win.grab().save(str(out_dir / "06-bank.png"))

    win.navigate("mistakes")
    settle(app)
    win.grab().save(str(out_dir / "07-mistakes.png"))

    win.navigate("settings")
    settle(app)
    win.grab().save(str(out_dir / "08-settings.png"))

    print(f"screenshots saved to {out_dir}")


if __name__ == "__main__":
    main()
