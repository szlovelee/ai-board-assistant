// AI 도우미: 게시판 글을 근거로 질문에 답한다(/api/rag/ask). 답변은 서버가 렌더링한 answer_html을 게시글과 같은 방식으로 보인다.
import { api } from "./api.js";
import { app, el, formValues } from "./dom.js";
import { markdownBlock } from "./posts.js";
import { renderMath } from "./math.js";

export function assistantWidget() {
  // 다른 화면으로 가면 result가 화면에서 떨어지므로 늦은 응답이 새 화면을 덮어쓰지 않는다.
  const result = el("section", { className: "assistant-result" });
  const submit = el("button", { type: "submit", className: "editor-save", textContent: "질문하기" });
  const form = el("form", { className: "editor-form assistant-form" },
    el("label", { htmlFor: "assistant-question", textContent: "질문" }),
    el("textarea", { id: "assistant-question", name: "question", required: true, maxLength: 1000, rows: 3 }),
    submit);
  let busy = false; // 비활성 버튼만으로는 이미 시작된 제출을 막지 못한다
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    if (busy) return;
    busy = true;
    submit.disabled = true;
    result.replaceChildren(el("p", { className: "meta", textContent: "게시판 글에서 근거를 찾는 중입니다…" }));
    try {
      const data = await api("/api/rag/ask", { method: "POST", body: JSON.stringify(formValues(form)) });
      result.replaceChildren(...answerView(data));
      await renderMath(result);
    } catch (err) {
      result.replaceChildren(el("p", { className: "error", role: "alert", textContent: err.message }));
    } finally {
      busy = false;
      submit.disabled = false;
    }
  });
  return el("div", { className: "assistant-widget" }, form, result);
}

export function renderAssistant() {
  app.replaceChildren(
    el("h1", { textContent: "AI 도우미" }),
    el("p", { className: "meta assistant-intro", textContent: "작성한 글을 근거로 답합니다. 근거가 되는 글을 찾지 못하면 답을 지어내지 않고 알려 줍니다." }),
    assistantWidget());
}

function answerView(data) {
  if (!data.grounded) {
    return [el("div", { className: "assistant-ungrounded", role: "status" },
      el("p", { className: "assistant-label", textContent: "근거 부족" }),
      markdownBlock(data.answer_html))];
  }
  return [
    el("div", { className: "assistant-answer" },
      el("p", { className: "assistant-label", textContent: "답변" }),
      markdownBlock(data.answer_html)),
    el("h2", { textContent: "참고 글" }),
    el("ul", { className: "assistant-sources" }, ...data.sources.map((s) =>
      el("li", {}, el("a", { href: `#/posts/${encodeURIComponent(s.id)}`, textContent: s.title })))),
  ];
}
