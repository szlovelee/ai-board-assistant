// 홈 그래프 화면 테스트: 실제 app.js를 최소 DOM과 지연 fetch로 실행한다.
// 실행: node --experimental-vm-modules --test tests/home_graph.test.cjs
const test = require("node:test");
const assert = require("node:assert/strict");
const { loadApp } = require("./helpers/load-app.cjs");

class Element {
  constructor(tag) {
    this.tag = tag;
    this.children = [];
    this.textContent = "";
    this.attrs = {};
    const vars = {};
    this.style = { setProperty: (k, v) => { vars[k] = v; }, vars };
    this.dataset = {};
    this.rect = { left: 0, width: 100 };
  }
  get firstElementChild() { return this.children.find((n) => n instanceof Element) ?? null; }
  getBoundingClientRect() { return this.rect; }
  append(...c) { this.children.push(...c); }
  replaceChildren(...c) { this.children = c; }
  addEventListener() {}
  setAttribute(k, v) { this.attrs[k] = String(v); }
  getAttribute(k) { return k === "href" && this.href !== undefined ? this.href : this.attrs[k] ?? null; }
  removeAttribute(k) { delete this.attrs[k]; }
  // 사용자 데이터를 HTML로 해석하는 경로가 생기면 바로 드러나게 한다.
  set innerHTML(_) { throw new Error("innerHTML used"); }
}

function all(node, pred, out = []) {
  if (!(node instanceof Element)) return out;
  if (pred(node)) out.push(node);
  node.children.forEach((c) => all(c, pred, out));
  return out;
}
const byClass = (root, cls) => all(root, (n) => (n.className || "").split(" ").includes(cls));
const text = (root) => all(root, () => true).map((n) => n.textContent).join(" ");
const tick = () => new Promise((r) => setImmediate(r));

async function setup(hash = "#/") {
  const root = new Element("main");
  const navLinks = ["#/", "#/list", "#/new", "#/assistant"].map((href) => Object.assign(new Element("a"), { href }));
  const pending = [];
  const observers = [];
  const location = { hash };
  const { module } = await loadApp({
    document: {
      getElementById: () => root,
      createElement: (t) => new Element(t),
      querySelectorAll: () => navLinks,
    },
    location,
    window: { addEventListener() {} },
    fetch: (url) => new Promise((resolve) => pending.push({ url, resolve })),
    FormData: class {}, // 브라우저 전역. api.js가 본문 종류를 구분할 때 쓴다.
    ResizeObserver: class {
      constructor(callback) { this.callback = callback; observers.push(this); }
      observe(target) { this.target = target; }
      disconnect() { this.disconnected = true; }
    },
    console, Date, encodeURIComponent, decodeURIComponent,
  });
  return { root, navLinks, pending, observers, location, route: module("main.js").route };
}
const ok = (data) => ({ ok: true, status: 200, json: async () => data });
const post = (i, extra = {}) => ({
  id: String(i).padStart(24, "0"), title: `노트 ${i}`, author: "a", tags: [], comment_count: 0,
  created_at: "2026-12-11T00:00:00.000Z", ...extra,
});

async function renderHome(posts) {
  const env = await setup("#/");
  assert.equal(env.pending[0].url, "/api/posts");
  env.pending[0].resolve(ok({ posts }));
  await tick();
  return env;
}

test("글 0개: 점 없이 빈 상태와 작성 링크를 보여 준다", async () => {
  const { root } = await renderHome([]);
  assert.equal(byClass(root, "node").length, 0);
  assert.equal(byClass(root, "home-title")[0].textContent, "Note it. Own it.");
  assert.equal(byClass(root, "home-note")[0].textContent, "임시 화면입니다.");
  assert.equal(byClass(root, "graph-meta")[0].className, "graph-meta");
  assert.equal(byClass(root, "graph-count")[0].textContent, "노트 0개");
  assert.match(text(root), /아직 노트가 없습니다/);
  assert.ok(all(root, (n) => n.href === "#/new").length === 1);
});

test("글 1개: 점 하나가 상세 링크이고 레이블이 제목이다", async () => {
  const { root } = await renderHome([post(1)]);
  const stage = byClass(root, "home-stage")[0];
  assert.equal(stage.children[0].className, "home-left");
  assert.equal(stage.children[1].className, "home-visual");
  assert.equal(stage.children[1].children[0].className, "graph-meta");
  assert.equal(byClass(root, "home-create")[0].href, "#/new");
  const nodes = byClass(root, "node");
  assert.equal(nodes.length, 1);
  assert.equal(nodes[0].tag, "a");
  assert.equal(nodes[0].href, `#/posts/${post(1).id}`);
  assert.equal(byClass(nodes[0], "label")[0].textContent, "노트 1");
  assert.equal(all(root, (n) => n.attrs["aria-label"] === "노트 1개").length, 1);
  assert.equal(byClass(root, "graph-count")[0].textContent, "노트 1개");
  assert.match(byClass(root, "graph-help")[0].textContent, /Tab → Enter/);
});

test("글 여러 개: API 순서대로 모든 글이 점이 되고 위치 값은 결정적이고 범위 안이다", async () => {
  const posts = Array.from({ length: 30 }, (_, i) => post(i));
  const { root } = await renderHome(posts);
  const nodes = byClass(root, "node");
  assert.deepEqual(nodes.map((n) => n.href), posts.map((p) => `#/posts/${p.id}`));
  const items = all(root, (n) => n.tag === "li");
  const offsets = items.map((li) => [Number(li.style.vars["--dx"]), Number(li.style.vars["--dy"])]);
  for (const v of offsets.flat()) assert.ok(v >= -1 && v <= 1, `offset ${v}`);
  const again = all((await renderHome(posts)).root, (n) => n.tag === "li")
    .map((li) => [Number(li.style.vars["--dx"]), Number(li.style.vars["--dy"])]);
  assert.deepEqual(again, offsets);
  assert.ok(new Set(offsets.map(String)).size > 1);
});

test("노드 색은 화면의 가로 위치와 폭 변경에 따라 갱신된다", async () => {
  const env = await renderHome([post(1), post(2)]);
  const area = byClass(env.root, "graph-area")[0];
  const nodes = byClass(env.root, "node");
  area.rect = { left: 0, width: 1000 };
  nodes[0].rect = { left: 0, width: 100 };
  nodes[1].rect = { left: 900, width: 100 };
  env.observers[0].callback();
  assert.deepEqual(nodes.map((n) => n.style.vars["--node-position"]), ["5%", "95%"]);
  area.rect = { left: 0, width: 500 };
  nodes[1].rect = { left: 200, width: 100 };
  env.observers[0].callback();
  assert.equal(nodes[1].style.vars["--node-position"], "50%");
  env.location.hash = "#/new";
  await env.route();
  assert.equal(env.observers[0].disconnected, true);
});

test("제목의 HTML은 해석하지 않고 글자로 넣는다", async () => {
  const title = '<img src=x onerror="alert(1)">';
  const { root } = await renderHome([post(1, { title })]); // innerHTML을 쓰면 Element가 예외를 던짐
  assert.equal(byClass(root, "label")[0].textContent, title);
});

test("홈 그래프는 별도 그래프 제목과 연결선 안내 없이 점만 보여 준다", async () => {
  const { root } = await renderHome([post(1), post(2)]);
  assert.equal(all(root, (n) => ["svg", "line", "path"].includes(n.tag)).length, 0);
  assert.equal(all(root, (n) => n.tag === "h1")[0].textContent, "Note it. Own it.");
  assert.doesNotMatch(text(root), /선이 없습니다/);
  assert.equal(byClass(root, "graph").length, 1);
});

test("목록 항목 전체가 상세 링크이고 작성자·날짜·note 수를 나누어 보여 준다", async () => {
  const { root, navLinks, pending } = await setup("#/list");
  pending[0].resolve(ok({ posts: [post(1)] }));
  await tick();
  assert.match(text(root), /게시글 목록/);
  assert.equal(byClass(root, "node").length, 0);
  const row = byClass(root, "post-row")[0];
  assert.equal(byClass(root, "card")[0].firstElementChild, row);
  assert.equal(row.href, `#/posts/${post(1).id}`);
  assert.equal(byClass(row, "post-title")[0].textContent, "노트 1");
  const details = byClass(row, "post-row-meta")[0].children;
  assert.equal(details.length, 3);
  assert.deepEqual(details.map((item) => item.tag), ["span", "time", "span"]);
  assert.equal(details[0].textContent, "a");
  assert.equal(details[2].textContent, "note 0");
  assert.deepEqual(navLinks.map((a) => a.attrs["aria-current"] ?? null), [null, "page", null, null]);
});

test("늦게 도착한 홈 그래프 응답이 이후 화면을 덮어쓰지 않는다", async () => {
  const env = await setup("#/");
  const { root, pending, navLinks } = env;
  env.location.hash = "#/new";
  await env.route();
  pending[0].resolve(ok({ posts: [post(1)] }));
  await tick();
  assert.equal(root.children[0].textContent, "글 작성");
  assert.equal(byClass(root, "node").length, 0);
  assert.equal(navLinks[2].attrs["aria-current"], "page");
});
