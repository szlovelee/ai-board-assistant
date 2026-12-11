// 화면 라우팅: 주소의 # 경로에 맞는 화면을 그린다.
import { app, el, showError } from "./dom.js";
import { renderEdit, renderNew } from "./editor.js";
import { renderGraph, stopGraphObservation } from "./graph.js";
import { renderDetail, renderList } from "./posts.js";
import { isCurrent, nextView } from "./view.js";

function renderAssistant() {
  app.replaceChildren(
    el("h1", { textContent: "AI 도우미" }),
    el("p", { className: "card notice", textContent: "AI 도우미(RAG 질문 답변·Agent)는 아직 구현하지 않았습니다." }),
  );
}

export async function route() {
  const token = nextView();
  stopGraphObservation();
  const hash = location.hash || "#/";
  const detail = hash.match(/^#\/posts\/([^/]+)$/);
  const edit = hash.match(/^#\/posts\/([^/]+)\/edit$/);
  // 화면 종류를 CSS에 알린다(상세만 가운데 좁은 읽기 폭).
  app.dataset.view = detail ? "detail" : edit ? "edit"
    : { "#/new": "new", "#/assistant": "assistant", "#/list": "list" }[hash] ?? "graph";
  for (const link of document.querySelectorAll("header nav a")) {
    if (link.getAttribute("href") === hash) link.setAttribute("aria-current", "page");
    else link.removeAttribute("aria-current");
  }
  try {
    if (detail) await renderDetail(decodeURIComponent(detail[1]), token);
    else if (edit) await renderEdit(decodeURIComponent(edit[1]), token);
    else if (hash === "#/new") renderNew(token);
    else if (hash === "#/assistant") renderAssistant();
    else if (hash === "#/list") await renderList(token);
    else await renderGraph(token);
  } catch (err) {
    if (isCurrent(token)) showError(err);
  }
}

window.addEventListener("hashchange", route);
route();
