// 작성자 입력 제거, 댓글→note 화면 용어, 화면별 레이아웃 표시, Mermaid 테마 테스트.
// 실행: node --experimental-vm-modules --test tests/design_note.test.cjs
const test = require("node:test");
const assert = require("node:assert/strict");
const { CSS_VARS, all, byName, tick, ok, setup } = require("./helpers/fake-dom.cjs");

const ID = "a".repeat(24);
const post = (extra = {}) => ({
  id: ID, title: "T", author: "unknown", tags: [], created_at: "2026-12-11T00:00:00.000Z", updated_at: null,
  body: "b", body_html: "<p>b</p>", comments: [{ author: "unknown", body: "기록", body_html: "<p>기록</p>\n", created_at: "2026-12-11T00:00:00.000Z" }],
  ...extra,
});
// 화면에 보이는 글자(텍스트, 레이블, 버튼, placeholder, title 속성)를 모두 모은다.
const visible = (root) => all(root, () => true)
  .flatMap((n) => [n._text, n.placeholder, n.title, n.attrs?.["aria-label"]]).filter(Boolean).join("\n");

test("새 글 작성 화면에 작성자 입력이 없고 저장 요청에도 author를 보내지 않는다", async () => {
  const env = await setup("#/new");
  assert.equal(byName(env.root, "author"), undefined);
  assert.doesNotMatch(visible(env.root), /작성자/);
  byName(env.root, "title").value = "t";
  byName(env.root, "body").value = "b";
  byName(env.root, "tags").value = "";
  all(env.root, (n) => n.tag === "form")[0].listeners.submit({ preventDefault() {} });
  assert.deepEqual(Object.keys(JSON.parse(env.pending[0].opts.body)).sort(), ["body", "tags", "title"]);
});

test("수정 화면에도 작성자 입력이 없고 PUT에 author를 보내지 않는다", async () => {
  const env = await setup(`#/posts/${ID}/edit`);
  env.pending[0].resolve(ok(post({ author: "원래작성자" })));
  await tick();
  assert.equal(byName(env.root, "author"), undefined);
  all(env.root, (n) => n.tag === "form")[0].listeners.submit({ preventDefault() {} });
  assert.equal("author" in JSON.parse(env.pending[1].opts.body), false);
});

test("상세 화면은 댓글 대신 note라고 부르고, note 작성에 작성자 입력이 없다", async () => {
  const env = await setup(`#/posts/${ID}`);
  env.pending[0].resolve(ok(post()));
  await tick(); await tick();
  const text = visible(env.root);
  assert.doesNotMatch(text, /댓글/);
  assert.match(text, /note 1개/);
  assert.match(text, /기록/); // 기존 comments 데이터가 note로 보인다
  const form = all(env.root, (n) => n.tag === "form")[0];
  assert.equal(form.children.find((n) => n.name === "author"), undefined);
  form.children.find((n) => n.name === "body").value = "새 기록";
  form.listeners.submit({ preventDefault() {} });
  assert.equal(env.pending[1].url, `/api/posts/${ID}/comments`); // API 경로는 그대로
  assert.deepEqual(JSON.parse(env.pending[1].opts.body), { body: "새 기록" });
});

test("삭제 확인 문구와 목록도 댓글 대신 note를 쓴다", async () => {
  const env = await setup(`#/posts/${ID}`, { confirm: () => false });
  env.pending[0].resolve(ok(post()));
  await tick(); await tick();
  all(env.root, (n) => n.tag === "button" && n.textContent === "삭제")[0].listeners.click();
  assert.match(env.confirms[0], /note/);
  assert.doesNotMatch(env.confirms[0], /댓글/);

  const list = await setup("#/list");
  list.pending[0].resolve(ok({ posts: [{ id: ID, title: "T", author: "unknown", tags: [], created_at: post().created_at, comment_count: 2 }] }));
  await tick();
  assert.match(visible(list.root), /note 2/);
  assert.doesNotMatch(visible(list.root), /댓글/);
});

test("라우터가 화면 종류를 main의 data-view로 표시한다(상세만 좁은 읽기 폭)", async () => {
  const cases = { "#/": "graph", "#/list": "list", "#/new": "new", "#/assistant": "assistant", [`#/posts/${ID}`]: "detail", [`#/posts/${ID}/edit`]: "edit" };
  for (const [hash, viewName] of Object.entries(cases)) {
    const env = await setup(hash);
    assert.equal(env.root.dataset.view, viewName, hash);
  }
});

test("Mermaid는 strict를 유지하고 테마 색을 CSS 등록부에서 가져온다", async () => {
  let config;
  const mermaid = { initialize: (c) => { config = JSON.parse(JSON.stringify(c)); }, render: async () => ({ svg: "<svg></svg>" }) };
  const env = await setup(`#/posts/${ID}`, { mermaid });
  env.pending[0].resolve(ok(post({ body_html: '<pre><code class="language-mermaid">flowchart LR\nA-->B</code></pre>' })));
  await tick(); await tick();
  assert.equal(config.securityLevel, "strict");
  assert.equal(config.startOnLoad, false);
  assert.equal(config.theme, "base");
  const v = config.themeVariables;
  assert.equal(v.fontFamily, "sans-serif");
  assert.equal(v.fontSize, "13px");
  assert.equal(v.primaryColor, CSS_VARS["--color-dusk-violet"]);
  assert.equal(v.primaryBorderColor, CSS_VARS["--color-fog"]);
  assert.equal(v.lineColor, CSS_VARS["--color-pale-mist"]);
  assert.equal(v.primaryTextColor, CSS_VARS["--text"]);
  assert.equal(v.noteBkgColor, CSS_VARS["--color-void-black"]);
  assert.equal(v.noteTextColor, CSS_VARS["--color-ghost-white"]);
  const colors = Object.entries(v).filter(([k]) => /Color$|^background$/.test(k)).map(([, c]) => c);
  assert.ok(colors.every((c) => Object.values(CSS_VARS).includes(c)), `팔레트·중립색 밖 색: ${colors}`);
});

test("Mermaid 초기화가 실패해도 본문·note는 남고 다이어그램 자리에 오류와 원문을 보여 준다", async () => {
  const mermaid = { initialize: () => { throw new Error('Unsupported color format: ""'); }, render: async () => ({ svg: "<svg></svg>" }) };
  const env = await setup(`#/posts/${ID}`, { mermaid });
  env.pending[0].resolve(ok(post({ body_html: '<pre><code class="language-mermaid">flowchart LR\nA--&gt;B</code></pre>' })));
  await tick(); await tick();
  const text = visible(env.root);
  assert.ok(all(env.root, (n) => n.tag === "article").length === 1, "상세 본문 유지");
  assert.match(text, /note 1개/);
  assert.match(text, /다이어그램을 그리지 못했습니다: Unsupported color format/);
  assert.match(text, /flowchart LR\nA-->B/);
});
