// 글 목록과 상세(본문·댓글·수정 링크·삭제).
import { api, postUrl } from "./api.js";
import { app, el, formatDate, formValues, tags } from "./dom.js";
import { renderMermaid } from "./mermaid.js";
import { isCurrent } from "./view.js";

export async function renderList(token) {
  const { posts } = await api("/api/posts");
  if (!isCurrent(token)) return;
  if (posts.length === 0) {
    app.replaceChildren(el("p", { className: "card", textContent: "아직 게시글이 없습니다. 상단 '글 작성'으로 첫 글을 작성해 보세요." }));
    return;
  }
  app.replaceChildren(
    el("h1", { textContent: "게시글 목록" }),
    el("ul", { className: "posts" }, ...posts.map((p) =>
      el("li", { className: "card" },
        el("a", { className: "post-row", href: `#/posts/${encodeURIComponent(p.id)}` },
          el("span", { className: "post-title", textContent: p.title }),
          el("div", { className: "post-row-meta" },
            el("span", { textContent: p.author }),
            el("time", { dateTime: p.created_at, textContent: formatDate(p.created_at) }),
            el("span", { textContent: `note ${p.comment_count}` })),
          tags(p.tags)),
      ))),
  );
}

function postActions(post, token) {
  const status = el("p", { className: "error", role: "alert" });
  const remove = el("button", { type: "button", className: "danger", textContent: "삭제" });
  remove.addEventListener("click", async () => {
    if (!confirm(`"${post.title}" 글을 삭제할까요? 이 글의 note도 함께 사라지며 되돌릴 수 없습니다.`)) return;
    remove.disabled = true;
    try {
      await api(postUrl(post.id), { method: "DELETE" });
      if (isCurrent(token)) location.hash = "#/";
    } catch (err) {
      status.textContent = err.message;
      remove.disabled = false;
    }
  });
  return el("div", { className: "post-actions" },
    el("a", { href: `#/posts/${encodeURIComponent(post.id)}/edit`, textContent: "수정" }),
    remove,
    status);
}

// innerHTML은 서버가 render_markdown으로 escape해 만든 HTML(게시글 body_html, AI 답변 answer_html)에만 쓴다.
export function markdownBlock(html) {
  const node = el("div", { className: "markdown" });
  node.innerHTML = html;
  return node;
}

export async function renderDetail(id, token) {
  const post = await api(postUrl(id));
  if (!isCurrent(token)) return;
  const body = markdownBlock(post.body_html);

  // note: 글을 읽으며 남기는 짧은 기록. 저장은 기존 comments 배열과 /comments API를 그대로 쓴다.
  const notes = el("div", {}, ...post.comments.map((c) =>
    el("div", { className: "note" },
      el("div", { className: "meta", textContent: `${c.author} · ${formatDate(c.created_at)}` }),
      el("div", { textContent: c.body }))));

  const status = el("p", { className: "error", role: "alert" });
  const form = el("form", {},
    el("label", { htmlFor: "c-body", textContent: "새 note" }),
    el("textarea", { id: "c-body", name: "body", required: true, maxLength: 5000, rows: 3 }),
    el("button", { type: "submit", textContent: "note 남기기" }),
    status);
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      await api(`${postUrl(id)}/comments`, { method: "POST", body: JSON.stringify(formValues(form)) });
      // 같은 화면의 재조회라 화면 번호를 그대로 쓴다: 이전 DOM의 삭제 완료 이동도 계속 유효하다.
      if (isCurrent(token)) await renderDetail(id, token);
    } catch (err) {
      status.textContent = err.message;
    }
  });

  const edited = post.updated_at ? ` · 수정 ${formatDate(post.updated_at)}` : "";
  app.replaceChildren(
    el("article", { className: "card" },
      el("div", { className: "post-heading" },
        el("div", { className: "post-heading-copy" },
          el("h1", { textContent: post.title }),
          el("div", { className: "meta", textContent: `${post.author} · ${formatDate(post.created_at)}${edited}` }),
          tags(post.tags)),
        postActions(post, token)),
      body),
    el("section", { className: "card notice" },
      el("button", { type: "button", disabled: true, textContent: "AI 요약" }),
      el("p", { textContent: "AI 요약은 아직 구현하지 않았습니다." })),
    el("section", { className: "card notes" },
      el("h2", { textContent: `note ${post.comments.length}개` }),
      el("p", { className: "meta", textContent: "이 글을 읽으며 떠오른 보충 설명, 질문, 정정할 점을 짧게 기록해 두는 곳입니다." }),
      notes,
      form),
  );
  await renderMermaid(body);
}
