// 글 작성·수정 화면과 이미지 첨부(업로드 후 본문 커서 위치에 Markdown 삽입).
import { api, postUrl } from "./api.js";
import { app, el, formValues } from "./dom.js";
import { isCurrent } from "./view.js";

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
function postForm({ initial = {}, submitLabel, save, token }) {
  const initialTags = (initial.tags ?? []).join(", ");
  const status = el("p", { className: "error", role: "alert" });
  const uploadStatus = el("p", { className: "upload-status", role: "status" });
  const body = el("textarea", { id: "p-body", name: "body", required: true, maxLength: 50000, rows: 14, value: initial.body ?? "" });
  const image = el("input", { id: "p-image", type: "file", accept: "image/png,image/jpeg,image/gif,image/webp" });
  const submit = el("button", { type: "submit", className: "editor-save", textContent: submitLabel });
  const form = el("form", { className: "editor-form" },
    el("label", { htmlFor: "p-title", textContent: "제목" }),
    el("input", { id: "p-title", name: "title", required: true, maxLength: 200, value: initial.title ?? "" }),
    el("label", { htmlFor: "p-tags", textContent: "태그 (쉼표로 구분)" }),
    el("input", { id: "p-tags", name: "tags", value: initialTags }),
    el("label", { htmlFor: "p-body", textContent: "본문 (Markdown)" }),
    body,
    el("label", { htmlFor: "p-image", textContent: "이미지 첨부 (PNG·JPEG·GIF·WebP, 5MB 이하 — 본문 커서 위치에 삽입)" }),
    image,
    uploadStatus,
    submit,
    status);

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
  return form;
}

export function renderNew(token) {
  const form = postForm({
    submitLabel: "저장",
    token,
    save: (values) => api("/api/posts", { method: "POST", body: JSON.stringify(values) }),
  });
  app.replaceChildren(el("h1", { textContent: "글 작성" }), form);
}

export async function renderEdit(id, token) {
  const post = await api(postUrl(id));
  if (!isCurrent(token)) return;
  const form = postForm({
    initial: post,
    submitLabel: "수정 저장",
    token,
    save: (values) => api(postUrl(id), { method: "PUT", body: JSON.stringify(values) }),
  });
  app.replaceChildren(
    el("h1", { textContent: "글 수정" }),
    el("p", { className: "meta" }, el("a", { href: `#/posts/${encodeURIComponent(id)}`, textContent: "← 수정 취소하고 글로 돌아가기" })),
    form);
}
