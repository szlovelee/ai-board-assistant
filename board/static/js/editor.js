// 글 작성·수정 화면과 이미지 첨부(업로드 후 본문 커서 위치에 Markdown 삽입).
import { api, postUrl } from "./api.js";
import { app, el, formValues } from "./dom.js";
import { isCurrent, takeEditPosition } from "./view.js";

// 파일명을 alt로 쓴다. Markdown 문법으로 해석될 문자는 escape하고 줄바꿈은 공백으로 바꾼다.
export function markdownImage(filename, url) {
  const alt = filename.replace(/[\r\n]+/g, " ").replace(/[\\`*_{}\[\]()#+\-.!<>|~]/g, "\\$&");
  return `![${alt}](${encodeURI(url)})`;
}

function insertAtCursor(textarea, text) {
  textarea.setRangeText(text, textarea.selectionStart, textarea.selectionEnd, "end");
  textarea.focus();
}

// 작성과 수정이 같은 폼을 쓴다. save(values)는 저장된 글을 돌려준다.
function postForm({ initial = {}, postId = null, submitLabel, save, token }) {
  const initialTags = (initial.tags ?? []).join(", ");
  const status = el("p", { className: "error", role: "alert" });
  const uploadStatus = el("p", { className: "upload-status", role: "status" });
  const body = el("textarea", { id: "p-body", name: "body", required: true, maxLength: 50000, rows: 14, value: initial.body ?? "" });
  const title = el("input", { id: "p-title", name: "title", required: true, maxLength: 200, value: initial.title ?? "" });
  const tagInput = el("input", { id: "p-tags", name: "tags", value: initialTags });
  const aiButton = el("button", { type: "button", className: "editor-ai-button", textContent: "AI 제안 받기" });
  const aiStatus = el("p", { className: "editor-ai-status", role: "status" });
  const suggestions = el("section", { className: "editor-suggestions", "ariaLabel": "AI 제안" });
  const selectedTags = new Set();
  const image = el("input", { id: "p-image", type: "file", accept: "image/png,image/jpeg,image/gif,image/webp" });
  const submit = el("button", { type: "submit", className: "editor-save", textContent: submitLabel });
  const form = el("form", { className: "editor-form" },
    el("label", { htmlFor: "p-title", textContent: "제목" }),
    title,
    el("label", { htmlFor: "p-tags", textContent: "태그 (최대 3개, 쉼표로 구분)" }),
    tagInput,
    el("label", { htmlFor: "p-body", textContent: "본문 (Markdown)" }),
    body,
    el("label", { htmlFor: "p-image", textContent: "이미지 첨부 (PNG·JPEG·GIF·WebP, 5MB 이하 — 본문 커서 위치에 삽입)" }),
    image,
    uploadStatus,
    submit,
    status);

  aiButton.addEventListener("click", async () => {
    if (!body.value.trim()) {
      aiStatus.textContent = "AI 제안을 받으려면 본문을 먼저 입력해 주세요.";
      return;
    }
    const snapshot = { title: title.value, body: body.value, ...(postId ? { post_id: postId } : {}) };
    const currentTags = tagInput.value;
    aiButton.disabled = true;
    aiStatus.textContent = "제안을 만드는 중…";
    suggestions.replaceChildren();
    selectedTags.clear();
    try {
      const result = await api("/api/editor/suggest", { method: "POST", body: JSON.stringify(snapshot) });
      if (!isCurrent(token)) return;
      if (title.value !== snapshot.title || body.value !== snapshot.body) {
        aiStatus.textContent = "초안이 바뀌었습니다. 최신 내용으로 다시 제안을 받아 주세요.";
        return;
      }
      const titleCompare = el("div", { className: "editor-compare" },
        el("p", { className: "meta", textContent: `현재 제목: ${snapshot.title || "없음"}` }),
        el("p", { textContent: `제안 제목: ${result.title}` }));
      const applyTitle = el("button", { type: "button", textContent: "제목 적용" });
      applyTitle.addEventListener("click", () => { title.value = result.title; title.focus(); });
      const existing = new Set(result.existing_tags);
      const tagList = el("div", { className: "editor-tag-options" });
      for (const tag of result.tags) {
        const option = el("button", { type: "button", className: "suggested-tag", textContent: tag,
          ariaPressed: "false", title: existing.has(tag) ? "기존 태그" : "새 태그" });
        option.addEventListener("click", () => {
          if (selectedTags.has(tag)) selectedTags.delete(tag);
          else selectedTags.add(tag);
          option.ariaPressed = String(selectedTags.has(tag));
        });
        tagList.append(el("span", { className: "editor-tag-option" }, option,
          el("span", { className: "meta", textContent: existing.has(tag) ? "기존 태그" : "새 태그" })));
      }
      const issues = el("ul", { className: "editor-issues" }, ...result.issues.map((issue) =>
        el("li", {}, el("strong", { textContent: issue.excerpt }),
          el("p", { textContent: `확인할 점: ${issue.reason}` }),
          el("p", { textContent: `수정 제안: ${issue.suggestion}` }))));
      suggestions.replaceChildren(el("h2", { textContent: "AI 제안 · 적용할 내용만 선택하세요" }),
        ...(result.comment_count ? [el("p", { className: "meta", textContent: `기존 note ${result.comment_count}개를 참고했습니다. 내용은 직접 확인해 주세요.` })] : []),
        titleCompare, applyTitle,
        el("h3", { textContent: "태그 비교" }),
        el("p", { className: "meta", textContent: `현재 태그: ${currentTags || "없음"}` }),
        el("p", { textContent: "추천 태그 (선택하면 저장 시 추가)" }), tagList,
        el("h3", { textContent: "내용 점검" }),
        result.issues.length ? issues : el("p", { textContent: "지적한 내용이 없습니다. AI의 검토가 정확성을 보장하지는 않습니다." }));
      aiStatus.textContent = "제안을 확인하고 제목·태그·본문을 직접 결정해 주세요. 내용은 자동 수정되지 않습니다.";
    } catch (err) {
      if (isCurrent(token)) aiStatus.textContent = err.message;
    } finally {
      aiButton.disabled = false;
    }
  });

  let uploading = false;
  image.addEventListener("change", async () => {
    const file = image.files[0];
    if (!file || uploading) return;
    uploading = true;
    const data = new FormData();
    data.append("file", file);
    // 한 번에 하나만 올린다. 업로드가 끝나기 전에 저장하면 이미지 Markdown이 빠진다.
    submit.disabled = true;
    image.disabled = true;
    uploadStatus.className = "upload-status";
    uploadStatus.textContent = `${file.name} 올리는 중…`;
    try {
      const { url } = await api("/api/uploads", { method: "POST", body: data });
      insertAtCursor(body, markdownImage(file.name, url));
      uploadStatus.textContent = `${file.name}을(를) 본문에 삽입했습니다.`;
    } catch (err) {
      uploadStatus.className = "upload-status error";
      uploadStatus.textContent = err.message;
    } finally {
      uploading = false;
      submit.disabled = false;
      image.disabled = false;
      image.value = "";
    }
  });

  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    if (uploading) {
      status.textContent = "이미지 업로드가 끝난 뒤 저장해 주세요.";
      return;
    }
    const values = formValues(form);
    // 태그 입력을 그대로 두면 원래 배열을 보낸다: 쉼표가 든 기존 태그(예: "C,C++")가 쪼개지지 않는다.
    values.tags = values.tags === initialTags ? (initial.tags ?? [])
      : values.tags.split(",").map((t) => t.trim()).filter(Boolean);
    values.tags = [...new Set([...values.tags, ...selectedTags])];
    submit.disabled = true;
    try {
      const post = await save(values);
      if (isCurrent(token)) location.hash = `#/posts/${encodeURIComponent(post.id)}`;
    } catch (err) {
      status.textContent = err.message;
    } finally {
      submit.disabled = false;
    }
  });
  const rail = el("aside", { className: "editor-rail side-rail", ariaLabel: "AI 작성 도우미" },
    el("div", { className: "side-rail-scroll" },
      el("h2", { textContent: "AI 작성 도우미" }),
      el("p", { className: "meta", textContent: "작성 중 언제든 제안을 받아 원문과 나란히 비교하세요." }),
      aiButton, aiStatus, suggestions));
  return { form, rail, body };
}

export function renderNew(token) {
  const { form, rail } = postForm({
    submitLabel: "저장",
    token,
    save: (values) => api("/api/posts", { method: "POST", body: JSON.stringify(values) }),
  });
  app.replaceChildren(el("h1", { textContent: "글 작성" }), form, rail);
}

export async function renderEdit(id, token) {
  const post = await api(postUrl(id));
  if (!isCurrent(token)) return;
  const { form, rail, body } = postForm({
    initial: post,
    postId: id,
    submitLabel: "수정 저장",
    token,
    save: (values) => api(postUrl(id), { method: "PUT", body: JSON.stringify(values) }),
  });
  app.replaceChildren(
    el("h1", { textContent: "글 수정" }),
    el("p", { className: "meta" }, el("a", { href: `#/posts/${encodeURIComponent(id)}`, textContent: "← 수정 취소하고 글로 돌아가기" })),
    form, rail);
  const offset = takeEditPosition(id, body.value);
  if (offset !== null) {
    body.focus({ preventScroll: true });
    body.setSelectionRange(offset, offset);
    body.scrollIntoView({ block: "center" });
    requestAnimationFrame(() => {
      const line = body.value.slice(0, offset).split("\n").length - 1;
      body.scrollTop = Math.max(0, line * parseFloat(getComputedStyle(body).lineHeight || "24") - body.clientHeight / 3);
    });
  }
}
