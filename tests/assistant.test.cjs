// AI 도우미 화면(#/assistant): 질문 → 답변·참고 글, 근거 부족·오류 구분 표시 (RAG_TESTS T29·T30).
// 실행: node --experimental-vm-modules --test tests/assistant.test.cjs
const test = require("node:test");
const assert = require("node:assert/strict");
const { all, byName, byClass, tick, ok, setup } = require("./helpers/fake-dom.cjs");

const ID = "b".repeat(24);
const submitEvent = { preventDefault() {} };
const texts = (root) => all(root, () => true).map((n) => n._text).join("\n");
const form = (root) => all(root, (n) => n.tag === "form")[0];
const submitButton = (root) => all(root, (n) => n.tag === "button" && n.type === "submit")[0];

async function assistant() {
  const env = await setup("#/assistant");
  assert.equal(env.pending.length, 0); // 화면을 여는 것만으로 요청하지 않는다
  return env;
}

// async 함수가 Promise를 그대로 돌려주면 await가 응답까지 기다리므로 객체로 감싼다.
async function ask(env, question) {
  byName(env.root, "question").value = question;
  const done = form(env.root).listeners.submit(submitEvent);
  await tick();
  return { done };
}

const grounded = { answer: "`SYN` → **SYN-ACK** → ACK", answer_html: "<p><code>SYN</code> → <strong>SYN-ACK</strong> → ACK</p>\n",
  grounded: true, sources: [{ id: ID, title: "TCP" }], general_answer: "일반 설명", general_answer_html: "<p>일반 설명</p>\n" };
const ungrounded = { answer: "게시판 글에서 이 질문에 답할 근거를 찾지 못했습니다.",
  answer_html: "<p>게시판 글에서 이 질문에 답할 근거를 찾지 못했습니다.</p>\n", grounded: false, sources: [],
  general_answer: "일반 설명", general_answer_html: "<p>일반 설명</p>\n" };
// 서버가 render_markdown으로 만든 HTML이 markdown 블록에 그대로 들어갔는가(가짜 DOM은 innerHTML 문자열을 보관한다).
const markdownHtml = (box) => byClass(box, "markdown").map((n) => n._text);

test("T29 질문을 보내면 답변과 참고 글이 보이고, 참고 글을 누르면 그 글 상세로 간다", async () => {
  const env = await assistant();
  assert.ok(all(env.root, (n) => n.tag === "label" && n.htmlFor === byName(env.root, "question").id)[0]);
  const { done } = await ask(env, "TCP 3-way handshake?");
  assert.equal(env.pending[0].url, "/api/rag/ask");
  assert.equal(env.pending[0].opts.method, "POST");
  assert.deepEqual(JSON.parse(env.pending[0].opts.body), { question: "TCP 3-way handshake?" });
  assert.equal(submitButton(env.root).disabled, true);
  assert.match(texts(env.root), /근거를 찾는 중/);

  env.pending[0].resolve(ok(grounded));
  await done;
  assert.equal(submitButton(env.root).disabled, false);
  const [answer] = byClass(env.root, "assistant-answer");
  assert.deepEqual(markdownHtml(answer), [grounded.answer_html]); // T31: 원문이 아니라 서버 HTML을 보인다
  const [link] = all(byClass(env.root, "assistant-sources")[0], (n) => n.tag === "a");
  assert.equal(link.textContent, "TCP");
  assert.equal(link.href, `#/posts/${ID}`);
  assert.equal(byClass(env.root, "error").length, 0);
  assert.equal(markdownHtml(byClass(env.root, "assistant-general")[0])[0], grounded.general_answer_html);
  assert.equal(byClass(env.root, "assistant-general")[0].textContent.includes("노트 근거와 별개"), true);

  env.location.hash = link.href;
  env.module("main.js").route(); // 상세 응답을 주지 않으므로 기다리지 않고 요청만 확인한다
  await tick();
  assert.equal(env.pending[1].url, `/api/posts/${ID}`);
});

test("T29 답변을 기다리는 동안 다시 제출해도 요청은 하나다", async () => {
  const env = await assistant();
  const { done } = await ask(env, "첫 질문");
  await form(env.root).listeners.submit(submitEvent); // 비활성 버튼을 거치지 않고 핸들러를 직접 불러도
  assert.equal(env.pending.length, 1);
  env.pending[0].resolve(ok(grounded));
  await done;
});

test("T30 근거 부족은 답변·참고 글과 다른 표시로 보인다", async () => {
  const env = await assistant();
  const { done } = await ask(env, "김치찌개 끓이는 법");
  env.pending[0].resolve(ok(ungrounded));
  await done;
  const [box] = byClass(env.root, "assistant-ungrounded");
  assert.match(texts(box), /근거 부족/);
  assert.deepEqual(markdownHtml(box), [ungrounded.answer_html]);
  assert.equal(byClass(env.root, "assistant-answer").length, 0);
  assert.equal(byClass(env.root, "assistant-sources").length, 0);
  assert.equal(markdownHtml(byClass(env.root, "assistant-general")[0])[0], ungrounded.general_answer_html);
  assert.equal(byClass(env.root, "error").length, 0);
});

test("T30 오류는 경고로 보이고 앞선 답변을 지운다, 다시 물으면 회복한다", async () => {
  const env = await assistant();
  let { done } = await ask(env, "TCP?");
  env.pending[0].resolve(ok(grounded));
  await done;

  ({ done } = await ask(env, "TCP 다시?"));
  env.pending[1].resolve(ok({ error: { message: "AI 답변을 지금 만들 수 없습니다. 잠시 후 다시 시도해 주세요." } }, 503));
  await done;
  const [error] = byClass(env.root, "error");
  assert.equal(error.role, "alert");
  assert.match(error.textContent, /잠시 후 다시/);
  assert.equal(byClass(env.root, "assistant-answer").length, 0); // 이전 답변이 남지 않는다
  assert.equal(byClass(env.root, "assistant-sources").length, 0);
  assert.equal(submitButton(env.root).disabled, false);

  ({ done } = await ask(env, "TCP 세 번째?"));
  env.pending[2].resolve(ok(grounded));
  await done;
  assert.equal(byClass(env.root, "error").length, 0);
  assert.equal(byClass(env.root, "assistant-answer").length, 1);
});

test("답변이 오기 전에 다른 화면으로 가면 그 화면을 바꾸지 않는다", async () => {
  const env = await assistant();
  const { done } = await ask(env, "TCP?");
  env.location.hash = "#/new";
  await env.module("main.js").route();
  const before = texts(env.root);
  env.pending[0].resolve(ok(grounded));
  await done;
  assert.equal(texts(env.root), before);
});

test("글 상세에서 일반 설명을 확인한 뒤 AI 작성자 note로 저장한다", async () => {
  const env = await setup(`#/posts/${ID}`);
  const post = { id: ID, title: "TCP", author: "unknown", tags: [], created_at: "2026-12-11T00:00:00.000Z",
    updated_at: null, body: "본문", body_html: "<p>본문</p>", comments: [] };
  env.pending[0].resolve(ok(post));
  await tick(); await tick();
  const form = all(env.root, n => n.tag === "form" && n.className.includes("assistant-form"))[0];
  byName(form, "question").value = "TCP란?";
  const asked = form.listeners.submit(submitEvent);
  assert.equal(env.pending.length, 2);
  env.pending[1].resolve(ok(grounded));
  await asked;
  assert.equal(env.pending.length, 2);
  byName(form, "question").value = "아직 보내지 않은 다른 질문"; // 답변을 만든 질문을 써야 한다
  const save = all(env.root, n => n.tag === "button" && n.textContent === "AI 설명을 note로 저장")[0];
  assert.ok(save);
  const saved = save.listeners.click();
  assert.equal(env.pending[2].url, `/api/posts/${ID}/comments`);
  assert.deepEqual(JSON.parse(env.pending[2].opts.body), { author: "AI", body: "Q: TCP란?\n\nA : 일반 설명" });
  env.pending[2].resolve(ok({ author: "AI", body: "일반 설명" }, 201));
  await tick();
  env.pending[3].resolve(ok({ ...post, comments: [{ id: "c".repeat(24), author: "AI", body: "Q: TCP란?\n\nA : 일반 설명",
    body_html: "<p>Q: TCP란?</p>\n<p>A : 일반 설명</p>\n", created_at: post.created_at, updated_at: null }] }));
  await saved;
  assert.match(env.root.textContent, /AI[\s\S]*A : 일반 설명/);
});

test("AI 도우미 화면에서는 참고 글을 골라 AI 설명을 note로 저장한다", async () => {
  const env = await assistant();
  const { done } = await ask(env, "  TCP란?  ");
  env.pending[0].resolve(ok(grounded));
  await done;
  byName(env.root, "question").value = "다른 질문";
  const general = byClass(env.root, "assistant-general")[0];
  const save = all(general, n => n.tag === "button" && n.textContent === "TCP에 저장")[0];
  assert.ok(save);
  assert.equal(env.pending.length, 1);
  const saving = save.listeners.click();
  assert.equal(env.pending[1].url, `/api/posts/${ID}/comments`);
  assert.deepEqual(JSON.parse(env.pending[1].opts.body), { author: "AI", body: "Q: TCP란?\n\nA : 일반 설명" });
  env.pending[1].resolve(ok({ author: "AI", body: "일반 설명" }, 201));
  await saving;
  assert.match(general.textContent, /저장했습니다/);
});

test("note 길이 제한은 Q/A 형식으로 만든 전체 글자 수에 적용한다", async () => {
  const question = "TCP란?";
  const fits = "가".repeat(5000 - "Q: TCP란?\n\nA : ".length);
  for (const [answer, enabled] of [[fits, true], [fits + "가", false]]) {
    const env = await assistant();
    const { done } = await ask(env, question);
    env.pending[0].resolve(ok({ ...grounded, general_answer: answer }));
    await done;
    const save = all(env.root, n => n.tag === "button" && n.textContent === "TCP에 저장")[0];
    assert.equal(answer.length <= 5000, true); // 설명만으로는 제한 안이다
    assert.equal(Boolean(save.disabled), !enabled);
    assert.equal(/5000자/.test(byClass(env.root, "assistant-general")[0].textContent), !enabled);
  }
});
