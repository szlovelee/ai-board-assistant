"""첨부된 Active Theory 토큰과 게시판 테마의 대비를 확인한다."""
import re
from pathlib import Path

CSS = (Path(__file__).resolve().parents[1] / "board" / "static" / "style.css").read_text()
PALETTE = {
    "--color-void-black": "#000000",
    "--color-ghost-white": "#ffffff",
    "--color-ash-border": "#4d4d4d",
    "--color-smoke": "#808080",
    "--color-fog": "#999999",
    "--color-pale-mist": "#c6c6c6",
    "--color-dusk-violet": "#343755",
    "--color-warning": "#DE6F8E",
    "--color-code-keyword": "#B9A5E6",
    "--color-code-value": "#9CCDBB",
}


def root_vars():
    block = re.search(r":root\s*{(.*?)}", CSS, re.S).group(1)
    return {k: v.strip() for k, v in re.findall(r"(--[\w-]+)\s*:\s*([^;]+);", block)}


def resolve(name, vars_):
    value = vars_[name]
    while value.startswith("var("):
        value = vars_[value[4:-1].strip()]
    return value


def luminance(hex_):
    rgb = [int(hex_.lstrip("#")[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    lin = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in rgb]
    return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]


def contrast(a, b):
    hi, lo = sorted((luminance(a), luminance(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def test_reference_palette_is_registered_verbatim():
    vars_ = root_vars()
    for name, hex_ in PALETTE.items():
        assert vars_[name] == hex_, name


def test_colors_are_only_defined_in_root_registry():
    body = re.sub(r":root\s*{.*?}", "", CSS, count=1, flags=re.S)
    assert not re.findall(r"#[0-9a-fA-F]{3,8}\b|rgba?\(", body)
    used = set(re.findall(r"var\((--[\w-]+)\)", CSS)) - {"--dx", "--dy", "--node-position", "--node-accent", "--node-accent-soft"}
    assert used <= set(root_vars()), used - set(root_vars())


def test_text_contrast_and_dark_theme():
    vars_ = root_vars()
    for fg, bg in [
        ("--text", "--bg"), ("--muted", "--bg"), ("--link", "--bg"),
        ("--on-primary", "--primary"), ("--input-text", "--input-bg"),
        ("--graph-label", "--graph-bg"), ("--tok-string", "--code-bg"),
        ("--color-warning", "--bg"), ("--tok-keyword", "--code-bg"),
        ("--tok-number", "--code-bg"),
        ("--color-node-left", "--graph-bg"), ("--color-node-right", "--graph-bg"),
    ]:
        assert contrast(resolve(fg, vars_), resolve(bg, vars_)) >= 4.5, (fg, bg)
    assert re.search(r"color-scheme:\s*dark", CSS)
    assert re.search(r'main\[data-view="detail"\]', CSS)
    assert "--reading-width" in vars_
    assert "linear-gradient(135deg" in CSS and "radial-gradient(" in CSS


def test_local_pretendard_and_shape_rules():
    fonts = Path(__file__).resolve().parents[1] / "board" / "static" / "fonts"
    for weight in ("ExtraLight", "Regular", "Medium", "Bold"):
        path = fonts / f"Pretendard-{weight}.woff2"
        assert path.is_file() and path.stat().st_size > 100_000
        assert f"/static/fonts/{path.name}" in CSS
    assert (fonts / "OFL.txt").is_file()
    assert re.search(r"body\s*{[^}]*font:\s*200\s+13px/1\.88\s+var\(--font-prose\)", CSS)
    assert re.search(r"input, textarea\s*{[^}]*font:\s*200\s+13px/1\.5\s+var\(--font-prose\)", CSS)
    assert re.search(r"header nav a\s*{[^}]*border-radius:\s*2px", CSS)


def test_home_title_uses_local_bodoni_moda_sc():
    fonts = Path(__file__).resolve().parents[1] / "board" / "static" / "fonts"
    path = fonts / "BodoniModaSC-Latin.woff2"
    assert path.is_file() and path.read_bytes()[:4] == b"wOF2"
    assert (fonts / "BodoniModaSC-OFL.txt").is_file()
    assert re.search(r"@font-face\s*{[^}]*font-family:\s*'Bodoni Moda SC'[^}]*/static/fonts/BodoniModaSC-Latin\.woff2", CSS)
    assert root_vars()["--font-display"].startswith("'Bodoni Moda SC'")
    assert re.search(r"\.home-title\s*{[^}]*font-family:\s*var\(--font-display\)", CSS)


def test_header_gradient_is_opaque_at_top_and_transparent_at_bottom():
    vars_ = root_vars()
    assert vars_["--surface-header-top"] == "#000000FF"  # 상단 투명도 0
    assert vars_["--surface-header-mid"] == "#000000B2"
    assert re.search(r"header\s*{[^}]*background:\s*linear-gradient\(180deg, var\(--surface-header-top\) 0%, "
                     r"var\(--surface-header-mid\) 52%, transparent 100%\)", CSS)


def test_page_scroll_is_locked_only_on_home_graph():
    assert re.search(r'html:has\(main\[data-view="graph"\]\)\s*{[^}]*overflow:\s*hidden', CSS)
    assert re.search(r'main\[data-view="graph"\]\s*{[^}]*height:\s*calc\(100dvh - var\(--header-height\)\)', CSS)
    # 다른 화면의 스크롤을 막는 전역 규칙은 없다
    assert not re.search(r"(^|})\s*(html|body)\s*{[^}]*overflow(-y)?:\s*hidden", CSS)



def test_home_graph_layer_fills_viewport_behind_left_content_and_header():
    canvas = re.search(r"\.graph-canvas\s*{([^}]*)}", CSS).group(1)
    assert re.search(r"position:\s*fixed", canvas) and re.search(r"inset:\s*0", canvas)  # 화면 가장자리에서만 잘린다
    assert re.search(r"pointer-events:\s*none", canvas)  # 빈 곳은 클릭을 가로채지 않는다
    assert re.search(r"\.graph-canvas \.node\s*{[^}]*pointer-events:\s*auto", CSS)
    z = lambda sel: int(re.search(r"z-index:\s*(-?\d+)", re.search(r"(?m)^" + sel + r"\s*{([^}]*)}", CSS).group(1)).group(1))
    layer = z(r"\.graph-canvas")
    # 후광 < 그래프 층 < 왼쪽 콘텐츠·안내 < 헤더
    assert z(r"\.home-visual::before") < layer < z(r"\.home-left") < z("header")
    assert layer < z(r"\.graph-meta")
    visual = re.search(r"(?m)^\.home-visual\s*{([^}]*)}", CSS).group(1)
    assert "isolation" not in visual and "z-index" not in visual  # 자체 쌓임 맥락이 생기면 후광이 그래프를 덮는다


def test_graph_node_label_font_is_10px():
    rule = re.search(r"(?m)^\.node\s*{([^}]*)}", CSS).group(1)
    assert re.search(r"font:\s*400 10px/1\.5 var\(--font-ui\)", rule)
