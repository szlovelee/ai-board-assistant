// 화면 전환마다 증가하는 번호. 늦게 끝난 이전 요청이 새 화면을 덮어쓰지 않게 한다.
let view = 0;
let editPosition = null;

export function nextView() {
  return ++view;
}

export function isCurrent(token) {
  return token === view;
}

// 상세에서 읽던 문구(선택 영역 또는 화면에 보이는 문단)를 원문 커서 위치로 잇는다.
export function rememberEditPosition(id, renderedBody) {
  const selection = window.getSelection?.();
  let node = selection?.anchorNode;
  let inside = false;
  while (node) {
    if (node === renderedBody) { inside = true; break; }
    node = node.parentNode ?? node.parentElement;
  }
  let excerpt = inside ? selection.toString().trim().slice(0, 80) : "";
  if (!excerpt && renderedBody.getBoundingClientRect) {
    const blocks = renderedBody.querySelectorAll("p, li, h1, h2, h3, h4, blockquote, pre");
    const visible = [...blocks].find((block) => {
      const rect = block.getBoundingClientRect();
      return rect.bottom > 0 && rect.top < window.innerHeight;
    });
    excerpt = visible?.textContent.trim().slice(0, 80) ?? "";
  }
  const rect = renderedBody.getBoundingClientRect?.();
  const ratio = rect && rect.height ? Math.max(0, Math.min(1, -rect.top / rect.height)) : 0;
  editPosition = { id, excerpt, ratio };
}

export function takeEditPosition(id, source) {
  if (editPosition?.id !== id) { editPosition = null; return null; }
  const { excerpt, ratio } = editPosition;
  editPosition = null;
  const matched = excerpt ? source.indexOf(excerpt) : -1;
  return matched >= 0 ? matched : Math.round(source.length * ratio);
}
