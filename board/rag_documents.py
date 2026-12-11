"""게시글 → RAG 문서 변환과 chunk 분할. Flask·MongoDB·Chroma를 모르며, 입력은 id·title·body·tags·comments를 가진 dict다."""
import hashlib
import json
import re

HEADING = re.compile(r"^(#{1,3})\s+(.+?)\s*#*\s*$")
FENCE = re.compile(r"^\s*(```|~~~)")
# ARCHITECTURE.md 6장 chunk 분할 규칙(1차값). 길이는 앞머리를 뺀 조각 내용의 글자 수다.
MAX_CHARS, OVERLAP_CHARS, MIN_CHARS = 1200, 200, 200


def post_to_documents(post):
    """본문 문서 하나와 댓글마다 문서 하나. 모두 출처(게시글 ID·제목)를 가진다."""
    source = {"post_id": post["id"], "title": post["title"]}
    tags = list(post.get("tags", []))
    docs = [{**source, "kind": "body", "tags": tags, "content": post["body"],
             "text": _head(post["title"], tags=tags) + post["body"]}]
    for c in post.get("comments", []):
        if c["author"] == "AI":
            continue  # 일반 설명을 다시 RAG 근거로 쓰지 않는다.
        docs.append({**source, "kind": "comment", "author": c["author"], "content": c["body"],
                     "text": _head(post["title"], author=c["author"]) + c["body"]})
    return docs


def post_to_chunks(post):
    """본문은 제목 구역 단위로, 댓글은 댓글마다 따로 조각을 만든다. 같은 입력이면 같은 결과다."""
    chunks = []
    for doc in post_to_documents(post):
        if doc["kind"] == "body":
            parts = _merge_short(_sections(doc["content"]))
        else:
            parts = [("", doc["content"])]
        for section, content in [(s, piece) for s, text in parts for piece in _split(text)]:
            head = _head(doc["title"], section, doc.get("tags"), doc.get("author"))
            chunks.append({"id": f"{doc['post_id']}:{len(chunks)}", "post_id": doc["post_id"],
                           "title": doc["title"], "kind": doc["kind"], "section": section,
                           "content": content, "text": head + content})
    return chunks


def fingerprint(post):
    """색인한 내용의 지문. 댓글 추가는 updated_at을 바꾸지 않으므로 시각 대신 내용으로 비교한다."""
    data = [post["title"], post["body"], list(post.get("tags", [])),
            [[c["author"], c["body"]] for c in post.get("comments", []) if c["author"] != "AI"]]
    return hashlib.sha256(json.dumps(data, ensure_ascii=False).encode()).hexdigest()


def _sections(body):
    """`#`~`###` 제목 줄마다 구역을 나눈다. 코드 블록 안의 `#` 줄은 제목이 아니다."""
    sections, title, lines, in_code = [], "", [], False
    for line in body.split("\n"):
        if FENCE.match(line):
            in_code = not in_code
        m = None if in_code else HEADING.match(line)
        if m:
            if "\n".join(lines).strip():
                sections.append((title, "\n".join(lines).strip()))
            title, lines = m.group(2), [line]
        else:
            lines.append(line)
    if "\n".join(lines).strip():
        sections.append((title, "\n".join(lines).strip()))
    return sections


def _merge_short(sections):
    """MIN_CHARS 미만 구역은 다음 구역 앞에 붙인다(구역 제목은 앞 구역 것). 마지막 구역이 짧으면 앞 구역 뒤에 붙인다."""
    merged = []
    for title, text in sections:
        if merged and len(merged[-1][1]) < MIN_CHARS:
            merged[-1] = (merged[-1][0], merged[-1][1] + "\n\n" + text)
        else:
            merged.append((title, text))
    if len(merged) > 1 and len(merged[-1][1]) < MIN_CHARS:
        last = merged.pop()
        merged[-1] = (merged[-1][0], merged[-1][1] + "\n\n" + last[1])
    return merged


def _split(text):
    """MAX_CHARS를 넘는 구역을 문단 경계에서 나눈다."""
    if len(text) <= MAX_CHARS:
        return [text]
    pieces, current = [], ""
    for unit in _units(text):
        joined = f"{current}\n\n{unit}" if current else unit
        if len(joined) <= MAX_CHARS:
            current = joined
            continue
        pieces.append(current)
        # 앞 조각 끝 약 OVERLAP_CHARS자를 이어 붙인다. 다음 문단이 커서 자리가 모자라면 겹침을 줄인다.
        tail = _tail(current, min(OVERLAP_CHARS, MAX_CHARS - len(unit) - 2))
        current = f"{tail}\n\n{unit}" if tail else unit
    pieces.append(current)
    return pieces


def _tail(text, size):
    """text 끝 size자 이하. 단어 중간에서 시작하지 않도록 첫 공백 뒤부터 쓴다."""
    if size <= 0:
        return ""
    tail = text[-size:]
    cut = len(tail) - len(tail.lstrip()) if tail[:1].isspace() else tail.find(" ") + 1
    return tail[cut:] if 0 < cut < len(tail) // 2 else tail


def _units(text):
    """빈 줄로 나눈 문단. 코드 블록 안의 빈 줄에서는 나누지 않는다.
    너무 긴 문단(코드 블록 포함)은 줄 단위로, 그래도 길면 글자 수로 자른다."""
    blocks, lines, in_code = [], [], False
    for line in text.split("\n"):
        if FENCE.match(line):
            in_code = not in_code
        if not line.strip() and not in_code:
            if lines:
                blocks.append("\n".join(lines))
            lines = []
        else:
            lines.append(line)
    if lines:
        blocks.append("\n".join(lines))
    return [unit for block in blocks for unit in _cut(block)]


def _cut(block):
    if len(block) <= MAX_CHARS:
        return [block]
    parts, current = [], ""
    for line in block.split("\n"):
        for i in range(0, max(len(line), 1), MAX_CHARS):
            seg = line[i:i + MAX_CHARS]
            joined = f"{current}\n{seg}" if current else seg
            if len(joined) <= MAX_CHARS:
                current = joined
            else:
                parts.append(current)
                current = seg
    parts.append(current)
    return parts


def _head(title, section="", tags=None, author=None):
    """조각 앞머리: 본문만으로 주제가 드러나지 않을 때를 위해 제목 정보를 함께 벡터로 만든다."""
    lines = [f"제목: {title}"]
    if section:
        lines.append(f"구역: {section}")
    if tags:
        lines.append(f"태그: {', '.join(tags)}")
    if author:
        lines.append(f"댓글 작성자: {author}")
    return "\n".join(lines) + "\n\n"
