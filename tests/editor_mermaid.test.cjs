// 작성 화면 이미지 삽입과 상세 화면 Mermaid 변환 테스트: 실제 ES 모듈을 최소 DOM과 지연 fetch로 실행한다.
// 실행: node --experimental-vm-modules --test tests/editor_mermaid.test.cjs
const test = require("node:test");
const assert = require("node:assert/strict");
const { all, byName, byClass, newFormRoot, tick, ok, setup } = require("./helpers/fake-dom.cjs");

// --- 이미지 Markdown ---

test("파일명은 alt에서 Markdown 특수문자를 escape하고 URL은 encode한다", async () => {
  const { module } = await setup("#/new");
  const md = module("editor.js").markdownImage("a]b[c*_`!\\(x).png", "/uploads/한 글.png");
  assert.equal(md, "![a\\]b\\[c\\*\\_\\`\\!\\\\\\(x\\)\\.png](/uploads/%ED%95%9C%20%EA%B8%80.png)");
});

test("줄바꿈이 있는 파일명도 한 줄 alt가 된다", async () => {
  const { module } = await setup("#/new");
  assert.equal(module("editor.js").markdownImage("a\nb.png", "/u.png"), "![a b\\.png](/u.png)");
});

async function newForm() {
  const env = await setup("#/new");
  const body = byName(env.root, "body");
  const file = all(env.root, (n) => n.type === "file")[0];
  const submit = all(env.root, (n) => n.type === "submit")[0];
  const status = byClass(env.root, "upload-status")[0];
  return { ...env, body, file, submit, status };
}

test("이미지를 올리면 본문 커서 위치에 Markdown 이미지가 들어간다", async () => {
  const { body, file, pending, submit, status } = await newForm();
  assert.ok(file, "작성 화면에 이미지 파일 입력이 있어야 함");
  body.value = "앞 뒤";
  body.selectionStart = body.selectionEnd = 2;
  file.files = [{ name: "그림 1.png" }];
  file.listeners.change();
  assert.equal(submit.disabled, true, "업로드 중 저장 버튼 비활성");
  assert.equal(pending[0].url, "/api/uploads");
  assert.equal(pending[0].opts.method, "POST");
  assert.equal(pending[0].opts.headers?.["Content-Type"], undefined, "multipart 경계는 브라우저가 정함");
  assert.deepEqual([...pending[0].opts.body.entries()].map(([k]) => k), ["file"]);
  pending[0].resolve(ok({ url: "/uploads/" + "a".repeat(32) + ".png" }, 201));
  await tick();
  assert.equal(body.value, `앞 ![그림 1\\.png](/uploads/${"a".repeat(32)}.png)뒤`);
  assert.equal(submit.disabled, false);
  assert.equal(file.value, "");
  assert.match(status.textContent, /삽입/);
});

test("선택 영역이 있으면 그 부분을 이미지 Markdown으로 바꾼다", async () => {
  const { body, file, pending } = await newForm();
  body.value = "abcXYZdef";
  body.selectionStart = 3; body.selectionEnd = 6;
  file.files = [{ name: "p.gif" }];
  file.listeners.change();
  pending[0].resolve(ok({ url: "/uploads/b.gif" }, 201));
  await tick();
  assert.equal(body.value, "abc![p\\.gif](/uploads/b.gif)def");
});

test("업로드 중에는 다른 파일 선택과 저장을 막아 이미지 Markdown이 빠진 채 저장되지 않는다", async () => {
  const { body, file, pending, submit } = await newForm();
  body.value = "";
  body.selectionStart = body.selectionEnd = 0;
  file.files = [{ name: "a.png" }];
  file.listeners.change();
  assert.equal(file.disabled, true, "업로드 중 파일 선택 잠금");
  assert.equal(submit.disabled, true);
  // 잠금을 우회해 핸들러가 직접 호출돼도 두 번째 업로드·저장 요청을 보내지 않는다.
  file.files = [{ name: "b.png" }];
  file.listeners.change();
  all(newFormRoot(file), (n) => n.tag === "form")[0].listeners.submit({ preventDefault() {} });
  assert.equal(pending.length, 1);
  pending[0].resolve(ok({ url: "/uploads/a.png" }, 201));
  await tick();
  assert.equal(file.disabled, false);
  assert.equal(submit.disabled, false);
  assert.equal(pending.length, 1);
});

test("업로드 오류는 작성 화면에 표시하고 본문은 그대로 둔다", async () => {
  const { body, file, pending, submit, status } = await newForm();
  body.value = "원문";
  body.selectionStart = body.selectionEnd = 2;
  file.files = [{ name: "x.svg" }];
  file.listeners.change();
  pending[0].resolve(ok({ error: { message: "PNG, JPEG, GIF, WebP 이미지만 올릴 수 있습니다." } }, 415));
  await tick();
  assert.equal(body.value, "원문");
  assert.equal(submit.disabled, false);
  assert.match(status.textContent, /PNG, JPEG, GIF, WebP/);
  assert.match(status.className, /error/);
});

// --- Mermaid ---

const post = (body_html) => ({
  id: "a".repeat(24), title: "T", author: "x", tags: [], created_at: "2026-12-11T00:00:00.000Z", body_html, comments: [],
});

async function detailWith(body_html, mermaid) {
  const env = await setup(`#/posts/${"a".repeat(24)}`, { mermaid });
  env.pending[0].resolve(ok(post(body_html)));
  await tick(); await tick();
  return env;
}

test("mermaid 코드블록을 strict 모드로 그려 SVG 이미지와 원문으로 바꾼다", async () => {
  const calls = [];
  const svg = '<svg viewBox="0 0 640.5 200"><g>A</g></svg>';
  const mermaid = {
    initialize: (cfg) => calls.push(["init", JSON.parse(JSON.stringify(cfg))]),
    render: async (id, source) => { calls.push(["render", id, source]); return { svg }; },
  };
  const { root } = await detailWith('<pre><code class="language-mermaid">flowchart LR\n  A[&quot;&lt;b&gt;x&lt;/b&gt;&quot;] --&gt; B</code></pre>', mermaid);
  assert.equal(calls[0][0], "init");
  assert.equal(calls[0][1].startOnLoad, false);
  assert.equal(calls[0][1].securityLevel, "strict"); // 테마 색 검사는 design_note.test.cjs
  assert.equal(calls[0][1].htmlLabels, false);
  assert.equal(calls[0][1].fontFamily, "sans-serif");
  assert.deepEqual(calls[0][1].flowchart, { padding: 12, diagramPadding: 16, wrappingWidth: 120 });
  assert.equal(calls[0][1].themeVariables.fontSize, "13px");
  assert.deepEqual(calls[1].slice(2), ['flowchart LR\n  A["<b>x</b>"] --> B']);
  const img = all(root, (n) => n.tag === "img")[0];
  assert.equal(img.className, "mermaid-diagram");
  assert.equal(img.src, `data:image/svg+xml;charset=utf-8,${encodeURIComponent("xml:" + svg)}`);
  assert.equal(img.style.width, "min(100%, 641px)");
  const [smaller, scale, larger, fit] = byClass(root, "mermaid-toolbar")[0].children;
  assert.equal(scale.textContent, "100%");
  larger.listeners.click();
  assert.equal(img.style.width, "min(125%, 801px)");
  assert.equal(scale.textContent, "125%");
  smaller.listeners.click();
  assert.equal(img.style.width, "min(100%, 641px)");
  fit.listeners.click();
  assert.equal(scale.textContent, "100%");
  assert.ok(all(root, (n) => n.tag === "code" && n.textContent === 'flowchart LR\n  A["<b>x</b>"] --> B').length === 1, "원문은 글자로 남김");
  assert.equal(all(root, (n) => n.className === "language-mermaid").length, 0);
});

test("mermaid 오류면 원문과 오류를 글자로 보여 준다", async () => {
  const mermaid = { initialize() {}, render: async () => { throw new Error("Parse error <img onerror>"); } };
  const { root } = await detailWith('<pre><code class="language-mermaid">not a diagram &lt;script&gt;</code></pre>', mermaid);
  const box = byClass(root, "mermaid-error")[0];
  assert.ok(box, "오류 상자");
  assert.match(box.textContent, /Parse error <img onerror>/);
  assert.match(box.textContent, /not a diagram <script>/);
  assert.equal(all(root, (n) => n.tag === "img").length, 0);
});

test("mermaid 스크립트를 못 불러오면 원문과 오류를 보여 준다", async () => {
  const env = await setup(`#/posts/${"a".repeat(24)}`);
  env.pending[0].resolve(ok(post('<pre><code class="language-mermaid">flowchart LR\nA-->B</code></pre>')));
  await tick(); await tick();
  env.head.children[0].listeners.error();
  await tick();
  assert.match(byClass(env.root, "mermaid-error")[0].textContent, /Mermaid 스크립트를 불러오지 못했습니다/);
});

test("mermaid가 없으면 로컬 스크립트를 한 번만 불러온다", async () => {
  const { head } = await detailWith('<pre><code class="language-mermaid">flowchart LR\nA-->B</code></pre>');
  const scripts = head.children.filter((n) => n.tag === "script");
  assert.equal(scripts.length, 1);
  assert.equal(scripts[0].src, "/static/vendor/mermaid.min.js");
});

test("mermaid 코드블록이 없으면 스크립트를 불러오지 않는다", async () => {
  const { head } = await detailWith("<p>plain</p>");
  assert.equal(head.children.length, 0);
});
