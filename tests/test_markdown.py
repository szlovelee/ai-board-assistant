import pytest

from board.rendering import render_markdown


def test_inline_and_display_latex_are_kept_as_separate_math_elements():
    html = render_markdown("식 $x_i^2$와 $\\frac{a}{b}$\n\n$$\nE = mc^2\n$$")
    assert '<span class="math inline">x_i^2</span>' in html
    assert '<span class="math inline">\\frac{a}{b}</span>' in html
    assert '<div class="math block">' in html and "E = mc^2" in html


def test_latex_does_not_run_inside_code_or_unescaped_html():
    html = render_markdown("`$x_i$`\n\n```text\n$$\\frac{a}{b}$$\n```\n\n$<img src=x onerror=alert(1)>$")
    assert '<code>$x_i$</code>' in html
    assert "<pre><code" in html and "$$\\frac{a}{b}$$" in html
    assert html.count('class="math inline"') == 1
    assert "<img" not in html and "&lt;img" in html


# --- Mermaid: 서버는 원문을 코드블록으로 남기고, 다이어그램 변환은 브라우저가 맡는다 ---

def test_mermaid_fence_stays_escaped_code_block_for_client_rendering():
    # Notion 복사본처럼 ``` 뒤에 공백이 있어도 language-mermaid로 표시된다.
    html = render_markdown('``` mermaid\nflowchart LR\n  A["<b>x</b>"] --> B\n```')
    assert '<pre><code class="language-mermaid">' in html
    assert "&lt;b&gt;x&lt;/b&gt;" in html and "<b>" not in html


# --- Notion <aside> ---

def test_aside_block_is_rendered_with_inner_markdown():
    html = render_markdown("<aside>\n💡 **중요** [링크](https://example.com)\n\n</aside>\n\n뒤 문단")
    assert html.startswith("<aside>\n<p>💡 <strong>중요</strong> <a href=\"https://example.com\">링크</a></p>\n</aside>")
    assert "<p>뒤 문단</p>" in html


def test_aside_contents_stay_safe():
    html = render_markdown(
        "<aside>\n<script>alert(1)</script>\n\n<img src=x onerror=alert(1)>\n\n[x](javascript:alert(1))\n</aside>"
    )
    assert html.count("<aside>") == 1 and "</aside>" in html
    assert "<script>" not in html and "<img" not in html
    assert 'href="javascript:' not in html


def test_aside_with_attributes_or_other_html_is_not_rendered():
    for src in ('<aside onclick="alert(1)">\nx\n</aside>', '<aside style="x">\nx\n</aside>',
                "<div>\nx\n</div>", "<ASIDE >\nx\n</aside>x"):
        html = render_markdown(src)
        assert "<aside" not in html and "<div" not in html, src


def test_unclosed_aside_is_plain_text():
    html = render_markdown("<aside>\n내용")
    assert "<aside" not in html and "&lt;aside&gt;" in html


def test_aside_inside_code_block_is_not_rendered():
    html = render_markdown("```\n<aside>\nx\n</aside>\n```")
    assert "<aside>" not in html and "&lt;aside&gt;" in html


def test_aside_can_follow_paragraph_and_hold_lists():
    html = render_markdown("문단\n<aside>\n- 하나\n- 둘\n</aside>")
    assert "<p>문단</p>" in html
    assert "<aside>\n<ul>\n<li>하나</li>\n<li>둘</li>\n</ul>\n</aside>" in html


def test_aside_close_line_inside_code_fence_does_not_end_aside():
    html = render_markdown("<aside>\n```html\n</aside>\n```\n끝\n</aside>\n\n밖")
    # 안쪽 코드는 html 강조로 바뀌지만, `</aside>` 줄은 코드 내용으로 남고 aside는 "끝" 다음에서 닫힌다.
    assert html.startswith('<aside>\n<pre><code class="language-html"><span class="p">&lt;/</span><span class="nt">aside</span>'
                           '<span class="p">&gt;</span>\n</code></pre>\n<p>끝</p>\n</aside>')
    assert "<p>밖</p>" in html


def test_indented_fence_marker_inside_code_does_not_close_fence_or_aside():
    # 4칸 들여쓴 ~~~는 닫는 fence가 아니라 코드 내용이다.
    html = render_markdown("<aside>\n~~~\n    ~~~\n</aside>\n~~~\ntail\n</aside>\noutside")
    assert html.startswith("<aside>\n<pre><code>    ~~~\n&lt;/aside&gt;\n</code></pre>\n<p>tail</p>\n</aside>")
    assert "<p>outside</p>" in html


def test_backtick_fence_with_backtick_in_info_is_not_a_fence():
    # CommonMark: ``` 뒤 info에 `가 있으면 fence가 아니므로 다음 </aside>에서 닫힌다.
    html = render_markdown("<aside>\n``` a`b\n</aside>\nafter")
    assert html.startswith("<aside>\n<p>")
    assert "<p>after</p>" in html


# --- 언어별 코드 하이라이트 ---

import re


def _code(html):
    m = re.search(r'<pre><code class="language-([^"]+)">(.*?)</code></pre>', html, re.S)
    return m.group(1), m.group(2)


def test_known_languages_are_highlighted_with_token_spans():
    cases = {
        "python": 'def f():\n    return "s"  # c\n',
        "js": "const x = 1; // c\n",
        "json": '{"a": 1}\n',
        "bash": "echo $HOME\n",
    }
    seen = {}
    for lang, code in cases.items():
        cls, inner = _code(render_markdown(f"```{lang}\n{code}```"))
        assert cls == lang
        assert '<span class="' in inner, lang
        seen[lang] = inner
    assert '<span class="k">def</span>' in seen["python"]
    assert '<span class="kd">const</span>' in seen["js"]
    assert '<span class="nt">"a"</span>' in seen["json"]  # 글자 노드 속 따옴표는 escape하지 않아도 안전하다
    assert '<span class="nv">$HOME</span>' in seen["bash"]


def test_language_name_is_case_insensitive_and_notion_space_is_allowed():
    cls, inner = _code(render_markdown("``` Python\nimport os\n```"))
    assert cls == "Python" and '<span class="kn">import</span>' in inner


def test_highlighted_code_stays_escaped():
    html = render_markdown('```python\nx = "</code><script>alert(1)</script>"\n```')
    assert "<script>" not in html and "&lt;/code&gt;&lt;script&gt;" in html
    assert html.count("</code></pre>") == 1


def test_unknown_or_missing_language_falls_back_to_plain_escaped_text():
    for src in ("```foobar\n<b>x</b>\n```", "```\n<b>x</b>\n```", "    <b>x</b>\n"):
        html = render_markdown(src)
        assert "<span" not in html and "&lt;b&gt;x&lt;/b&gt;" in html, src


def test_mermaid_fence_is_not_highlighted():
    html = render_markdown("``` mermaid\nflowchart LR\n  A --> B\n```")
    assert html == '<pre><code class="language-mermaid">flowchart LR\n  A --&gt; B\n</code></pre>\n'


def test_hostile_info_string_does_not_break_out_of_class_attribute():
    html = render_markdown('```python" onmouseover="alert(1)\nx = 1\n```')
    assert "onmouseover=\"" not in html and "<span" not in html


# --- <br>: 속성 없는 <br>, <br/>, <br /> 세 형태만 줄바꿈으로 허용(대소문자 무관) ---

@pytest.mark.parametrize("tag", ["<br>", "<br/>", "<br />", "<BR>", "<Br />"])
def test_plain_br_tag_becomes_line_break(tag):
    assert render_markdown(f"첫 줄{tag}둘째 줄") == "<p>첫 줄<br>\n둘째 줄</p>\n"


def test_br_works_in_lists_tables_and_aside():
    assert "<li>a<br>\nb</li>" in render_markdown("- a<br>b")
    assert "<td>a<br>\nb</td>" in render_markdown("| h |\n|---|\n| a<br>b |")
    assert "<p>a<br>\nb</p>" in render_markdown("<aside>\na<br>b\n</aside>")


@pytest.mark.parametrize("src", [
    '<br onclick="alert(1)">', "<br class=x>", "<br  />", "<br/ >", "</br>", "<brx>", "<br\n>",
    "<script>alert(1)</script>", '<img src=x onerror="alert(1)">', "<p>x</p>", "<b>x</b>",
])
def test_other_html_and_br_with_attributes_stay_escaped(src):
    html = render_markdown(f"앞 {src} 뒤")
    for tag in ("<br", "</br", "<script", "<img", "<p>x", "<b>"):
        assert tag not in html, html
    assert "&lt;" in html


def test_br_inside_code_math_and_escape_stays_text():
    html = render_markdown("`a<br>b`\n\n```\nx<br>y\n```\n\n    i<br>j\n\n$a<br>b$\n\n\\<br>")
    assert "<br" not in html
    assert html.count("&lt;br&gt;") == 5


def test_br_does_not_enable_raw_html_setting():
    from board.rendering import _md
    assert _md.options["html"] is False
