// 공용 DOM 도구. 사용자 입력은 textContent로만 넣는다.
export const app = document.getElementById("app");

export function el(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  Object.assign(node, props);
  node.append(...children.filter((c) => c != null));
  return node;
}

export function formatDate(iso) {
  return new Date(iso).toLocaleString("ko-KR");
}

export function tags(list) {
  return el("div", {}, ...list.map((t) => el("span", { className: "tag", textContent: t })));
}

export function formValues(form) {
  return Object.fromEntries(new FormData(form).entries());
}

export function showError(err) {
  app.replaceChildren(el("p", { className: "error", textContent: err.message }));
}
