// 글 상세의 수정·삭제와 수정 화면, 화면 전환 경합 방어 테스트.
// 실행: node --experimental-vm-modules --test tests/post_edit.test.cjs
const test = require("node:test");
const assert = require("node:assert/strict");
const { all, byName, byClass, tick, ok, setup } = require("./helpers/fake-dom.cjs");

const ID = "a".repeat(24);
const post = (extra = {}) => ({
  id: ID, title: "원래 제목", author: "x", tags: ["a", "b"], created_at: "2026-12-11T00:00:00.000Z",
  updated_at: null, body: "# 원문 **Markdown**", body_html: "<p>b</p>", comments: [], ...extra,
});
const texts = (root) => all(root, () => true).map((n) => n._text).join("\n");
const button = (root, label) => all(root, (n) => n.tag === "button" && n.textContent === label)[0];

async function detail(opts = {}, data = post()) {
  const env = await setup(`#/posts/${ID}`, opts);
  env.pending[0].resolve(ok(data));
  await tick(); await tick();
  return env;
}

// --- 상세의 수정·삭제 ---

test("상세에 수정 링크와 삭제 버튼이 있고, 수정된 글은 수정 시각을 보여 준다", async () => {
  const { root } = await detail({}, post({ updated_at: "2026-12-12T00:00:00.000Z" }));
  assert.equal(all(root, (n) => n.tag === "a" && n.textContent === "수정")[0].href, `#/posts/${ID}/edit`);
  assert.ok(button(root, "삭제"));
  assert.match(texts(root), /· 수정 /);
  const plain = await detail();
  assert.doesNotMatch(texts(plain.root), /· 수정 /);
});

test("긴 글에서도 수정과 AI 질문을 옆 패널에서 이용한다", async () => {
  const env = await detail();
  const rail = byClass(env.root, "detail-rail")[0];
  assert.ok(rail);
  const scroll = byClass(rail, "side-rail-scroll")[0];
  assert.ok(scroll);
  assert.equal(rail.children[0], scroll);
  assert.equal(all(rail, n => n.tag === "a" && n.textContent === "수정하기")[0].href, `#/posts/${ID}/edit`);
  assert.ok(byName(rail, "question"));
  assert.equal(byClass(env.root, "notice").length, 0);
});

test("읽던 문구에서 수정하면 해당 원문 위치로 커서가 이동한다", async () => {
  const env = await detail({}, post({ body: "첫 문단\n\n다시 찾을 문구\n\n마지막", body_html: "<p>첫 문단</p><p>다시 찾을 문구</p><p>마지막</p>" }));
  const renderedBody = byClass(env.root, "markdown")[0];
  env.window.getSelection = () => ({ anchorNode: renderedBody, toString: () => "다시 찾을 문구" });
  const railLink = all(byClass(env.root, "detail-rail")[0], n => n.tag === "a" && n.textContent === "수정하기")[0];
  railLink.listeners.click();
  env.location.hash = railLink.href;
  const done = env.module("main.js").route();
  env.pending[1].resolve(ok(post({ body: "첫 문단\n\n다시 찾을 문구\n\n마지막" })));
  await done;
  assert.equal(byName(env.root, "body").selectionStart, "첫 문단\n\n".length);
});

test("수정·삭제는 노트 카드 제목 구간의 오른쪽에 놓인다", async () => {
  const { root } = await detail();
  const article = all(root, (n) => n.tag === "article")[0];
  const heading = byClass(article, "post-heading")[0];
  const actions = byClass(heading, "post-actions")[0];
  assert.equal(article.children[0], heading);
  assert.equal(heading.children[1], actions);
  assert.equal(actions.children[0].textContent, "수정");
  assert.equal(actions.children[1].textContent, "삭제");
});

test("삭제 확인을 취소하면 요청을 보내지 않는다", async () => {
  const env = await detail({ confirm: () => false });
  button(env.root, "삭제").listeners.click(); // 요청이 나가면 응답을 기다리며 멈추므로 await하지 않는다
  await tick();
  assert.equal(env.confirms.length, 1);
  assert.match(env.confirms[0], /"원래 제목" 글을 삭제할까요\?/);
  assert.equal(env.pending.length, 1);
  assert.equal(env.location.hash, `#/posts/${ID}`);
});

test("삭제를 확인하면 DELETE 후 홈으로 이동한다", async () => {
  const env = await detail();
  const done = button(env.root, "삭제").listeners.click();
  assert.equal(env.pending[1].url, `/api/posts/${ID}`);
  assert.equal(env.pending[1].opts.method, "DELETE");
  env.pending[1].resolve({ ok: true, status: 204, json: async () => { throw new SyntaxError("no body"); } });
  await done;
  assert.equal(env.location.hash, "#/");
});

test("삭제 실패는 상세에 오류로 보이고 버튼을 다시 쓸 수 있다", async () => {
  const env = await detail();
  const remove = button(env.root, "삭제");
  const done = remove.listeners.click();
  assert.equal(remove.disabled, true);
  env.pending[1].resolve(ok({ error: { message: "게시글을 찾을 수 없습니다." } }, 404));
  await done;
  assert.match(texts(env.root), /게시글을 찾을 수 없습니다/);
  assert.equal(remove.disabled, false);
  assert.equal(env.location.hash, `#/posts/${ID}`);
});

test("삭제가 끝나기 전에 다른 화면으로 가면 그 화면을 바꾸지 않는다", async () => {
  const env = await detail();
  const done = button(env.root, "삭제").listeners.click();
  env.location.hash = "#/new";
  await env.module("main.js").route();
  env.pending[1].resolve({ ok: true, status: 204, json: async () => null });
  await done;
  assert.equal(env.location.hash, "#/new");
});

// --- 수정 화면 ---

async function editPage(data = post()) {
  const env = await setup(`#/posts/${ID}/edit`);
  assert.equal(env.pending[0].url, `/api/posts/${ID}`);
  env.pending[0].resolve(ok(data));
  await tick();
  const form = all(env.root, (n) => n.tag === "form")[0];
  return { ...env, form, submit: all(env.root, (n) => n.type === "submit")[0] };
}

test("수정 화면은 기존 값(Markdown 원문 포함)을 채우고 PUT으로 저장한 뒤 상세로 간다", async () => {
  const env = await editPage();
  assert.equal(env.root.children[0].textContent, "글 수정");
  assert.equal(byName(env.root, "title").value, "원래 제목");
  assert.equal(byName(env.root, "author"), undefined, "작성자 입력 없음");
  assert.equal(byName(env.root, "tags").value, "a, b");
  assert.equal(byName(env.root, "body").value, "# 원문 **Markdown**");
  assert.ok(all(env.root, (n) => n.type === "file").length === 1, "수정 화면에서도 이미지 첨부 가능");

  byName(env.root, "title").value = "새 제목";
  byName(env.root, "tags").value = " c , ,d ";
  const done = env.form.listeners.submit({ preventDefault() {} });
  assert.equal(env.submit.disabled, true, "저장 중 중복 제출 방지");
  assert.equal(env.pending[1].url, `/api/posts/${ID}`);
  assert.equal(env.pending[1].opts.method, "PUT");
  assert.deepEqual(JSON.parse(env.pending[1].opts.body),
    { title: "새 제목", tags: ["c", "d"], body: "# 원문 **Markdown**" });
  env.pending[1].resolve(ok(post({ title: "새 제목" })));
  await done;
  assert.equal(env.location.hash, `#/posts/${ID}`);
});

test("수정 저장 실패는 폼에 오류를 보이고 입력을 유지한다", async () => {
  const env = await editPage();
  byName(env.root, "title").value = "바꾼 제목";
  const done = env.form.listeners.submit({ preventDefault() {} });
  env.pending[1].resolve(ok({ error: { message: "제목은(는) 200자 이하여야 합니다." } }, 400));
  await done;
  assert.match(texts(env.root), /200자 이하/);
  assert.equal(byName(env.root, "title").value, "바꾼 제목");
  assert.equal(env.submit.disabled, false);
  assert.equal(env.location.hash, `#/posts/${ID}/edit`);
});

test("없는 글의 수정 화면은 오류를 보여 준다", async () => {
  const env = await setup(`#/posts/${ID}/edit`);
  env.pending[0].resolve(ok({ error: { message: "게시글을 찾을 수 없습니다." } }, 404));
  await tick();
  assert.equal(env.root.children[0].textContent, "게시글을 찾을 수 없습니다.");
});

test("늦게 도착한 수정 화면 응답은 이후 화면을 덮어쓰지 않는다", async () => {
  const env = await setup(`#/posts/${ID}/edit`);
  env.location.hash = "#/new";
  await env.module("main.js").route();
  env.pending[0].resolve(ok(post()));
  await tick();
  assert.equal(env.root.children[0].textContent, "글 작성");
});

test("태그 입력을 건드리지 않으면 쉼표가 든 기존 태그를 그대로 보낸다", async () => {
  const env = await editPage(post({ tags: ["C,C++", "b"] }));
  assert.equal(byName(env.root, "tags").value, "C,C++, b");
  byName(env.root, "title").value = "제목만 수정";
  env.form.listeners.submit({ preventDefault() {} });
  assert.deepEqual(JSON.parse(env.pending[1].opts.body).tags, ["C,C++", "b"]);
});

test("태그 입력을 바꾸면 쉼표로 나눈 새 태그를 보낸다", async () => {
  const env = await editPage(post({ tags: ["C,C++"] }));
  byName(env.root, "tags").value = "C, Go";
  env.form.listeners.submit({ preventDefault() {} });
  assert.deepEqual(JSON.parse(env.pending[1].opts.body).tags, ["C", "Go"]);
});

// --- 기존 화면 전환 경합 방어(이전 검토 probe를 테스트로 옮김) ---

test("늦게 실패한 상세 요청은 이후 화면을 덮어쓰지 않는다", async () => {
  const env = await setup(`#/posts/${ID}`);
  env.location.hash = "#/new";
  await env.module("main.js").route();
  env.pending[0].resolve(ok({ error: { message: "DB down" } }, 503));
  await tick();
  assert.equal(env.root.children[0].textContent, "글 작성");
});

function commentForm(root) {
  const form = all(root, (n) => n.tag === "form")[0];
  form.children.find((n) => n.name === "body").value = "c";
  return form;
}

test("note 저장이 끝나기 전에 화면을 떠나면 상세를 다시 불러오지 않는다", async () => {
  const env = await detail();
  const done = commentForm(env.root).listeners.submit({ preventDefault() {} });
  env.location.hash = "#/new";
  await env.module("main.js").route();
  env.pending[1].resolve(ok({}, 201));
  await tick(); await tick(); // 재조회가 나가면 done은 끝나지 않으므로 기다리지 않는다
  void done;
  assert.equal(env.pending.length, 2);
  assert.equal(env.root.children[0].textContent, "글 작성");
});

test("같은 상세에 있으면 note 저장 후 다시 불러와 갱신한다", async () => {
  const env = await detail();
  const done = commentForm(env.root).listeners.submit({ preventDefault() {} });
  env.pending[1].resolve(ok({}, 201));
  await tick();
  assert.equal(env.pending[2].url, `/api/posts/${ID}`);
  env.pending[2].resolve(ok(post({ comments: [{ author: "a", body: "c", created_at: "2026-12-11T00:00:00.000Z" }] })));
  await done;
  assert.ok(all(env.root, (n) => n.tag === "h2" && n.textContent === "note 1개").length === 1);
});

test("같은 상세에서 note 재조회 중 삭제가 끝나도 홈으로 이동한다", async () => {
  const env = await detail();
  const comment = commentForm(env.root).listeners.submit({ preventDefault() {} });
  env.pending[1].resolve(ok({}, 201)); // note 저장 → 상세 재조회 시작
  await tick();
  assert.equal(env.pending[2].url, `/api/posts/${ID}`);
  const removed = button(env.root, "삭제").listeners.click(); // 아직 보이는 이전 상세의 삭제
  assert.equal(env.pending[3].opts.method, "DELETE");
  env.pending[2].resolve(ok(post({ comments: [{ author: "a", body: "c", created_at: "2026-12-11T00:00:00.000Z" }] })));
  await comment;
  env.pending[3].resolve({ ok: true, status: 204, json: async () => null });
  await removed;
  assert.equal(env.location.hash, "#/");
});
