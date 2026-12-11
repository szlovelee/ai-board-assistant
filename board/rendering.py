"""Markdown 원문을 화면용 HTML로 바꾼다. 원문 HTML은 escape하고 Notion `<aside>` 블록만 추가로 허용한다."""
import re

from markdown_it import MarkdownIt
from mdit_py_plugins.dollarmath import dollarmath_plugin
from pygments import highlight
from pygments.formatters import HtmlFormatter
from pygments.lexers import get_lexer_by_name
from pygments.util import ClassNotFound

_FORMATTER = HtmlFormatter(nowrap=True)  # <span class="k"> 같은 짧은 토큰 클래스만 만든다. 색은 style.css가 정한다.


def _highlight(code, lang, _attrs):
    """명시한 언어만 Pygments로 강조한다. 빈 문자열을 돌려주면 markdown-it이 원문을 escape해 그대로 둔다."""
    if not lang or lang.lower() == "mermaid":  # mermaid는 브라우저의 다이어그램 렌더러가 원문으로 받는다
        return ""
    try:
        lexer = get_lexer_by_name(lang)
    except ClassNotFound:
        return ""
    return highlight(code, lexer, _FORMATTER)  # Pygments가 코드 글자를 escape한다


def _line(state, n):
    return state.src[state.bMarks[n] + state.tShift[n]:state.eMarks[n]].rstrip()


def _aside_rule(state, startLine, endLine, silent):
    """Notion에서 복사한 `<aside>` … `</aside>` 줄 사이를 Markdown으로 다시 해석해 속성 없는 <aside>로 감싼다.

    원문 HTML은 계속 꺼져 있으므로, 이 규칙이 만들 수 있는 HTML 태그는 속성 없는 aside 하나뿐이다.
    """
    if state.is_code_block(startLine) or _line(state, startLine) != "<aside>":
        return False
    close, fence = startLine + 1, None
    while close < endLine:
        line = _line(state, close)
        # 안쪽 코드 fence 속의 `</aside>` 줄은 닫는 줄로 보지 않는다. fence 판정은 엔진 규칙을 따른다:
        # 4칸 이상 들여쓴 줄은 fence 표시가 아니고, ``` 여는 줄의 info에는 `가 올 수 없으며,
        # 닫는 줄은 같은 문자·같거나 긴 길이에 뒤가 공백뿐이어야 한다.
        marker = None if state.is_code_block(close) else re.match(r"(`{3,}|~{3,})(.*)", line)
        if fence is None:
            if line == "</aside>" and not state.is_code_block(close):
                break
            if marker and not (marker[1][0] == "`" and "`" in marker[2]):
                fence = marker[1]
        elif marker and marker[1][0] == fence[0] and len(marker[1]) >= len(fence) and not marker[2]:
            fence = None
        close += 1
    if close >= endLine:  # 닫히지 않으면 일반 글자로 둔다
        return False
    if silent:
        return True
    old_max, old_parent = state.lineMax, state.parentType
    state.lineMax, state.parentType = close, "aside"
    state.push("aside_open", "aside", 1).map = [startLine, close + 1]
    state.md.block.tokenize(state, startLine + 1, close)
    state.push("aside_close", "aside", -1)
    state.lineMax, state.parentType = old_max, old_parent
    state.line = close + 1
    return True


_BR = re.compile(r"<br ?/?>", re.IGNORECASE)


def _br_rule(state, silent):
    """속성 없는 `<br>`, `<br/>`, `<br />`(대소문자 무관)만 줄바꿈으로 바꾼다. 원문 HTML은 계속 꺼져 있다.

    코드 span·수식·escape는 앞선 규칙이 먼저 소비하므로 그 안의 `<br>`은 글자로 남는다.
    """
    m = _BR.match(state.src, state.pos)
    if not m:
        return False
    if not silent:
        state.push("hardbreak", "br", 0)
    state.pos = m.end()
    return True


# js-default: 원문 HTML 비활성화(escape), javascript:/vbscript: 등 위험한 링크 차단
_md = MarkdownIt("js-default", {"highlight": _highlight})
_md.use(dollarmath_plugin, allow_labels=False, allow_digits=False)
_md.inline.ruler.before("html_inline", "br", _br_rule)
_md.block.ruler.before("fence", "aside", _aside_rule, {"alt": ["paragraph", "reference", "blockquote", "list"]})


def render_markdown(text):
    return _md.render(text)
