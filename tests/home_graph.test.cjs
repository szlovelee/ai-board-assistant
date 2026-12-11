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
    this.rect = { left: 0, top: 0, width: 600, height: 400 }; // 그래프 영역 크기로도 쓴다
    this.listeners = {};
  }
  get firstElementChild() { return this.children.find((n) => n instanceof Element) ?? null; }
  getBoundingClientRect() { return this.rect; }
  append(...c) { this.children.push(...c); }
  prepend(...c) { this.children.unshift(...c); }
  replaceChildren(...c) { this.children = c; }
  addEventListener(type, fn, options) { this.listeners[type] = Object.assign(fn, { options }); }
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
      createElementNS: (ns, t) => Object.assign(new Element(t), { ns }),
      querySelectorAll: () => navLinks,
    },
    location,
    window: { addEventListener() {}, innerWidth: 1000, innerHeight: 800 },
    fetch: (url) => new Promise((resolve) => pending.push({ url, resolve })),
    FormData: class {}, // 브라우저 전역. api.js가 본문 종류를 구분할 때 쓴다.
    ResizeObserver: class {
      constructor(callback) { this.callback = callback; observers.push(this); }
      observe(target) { (this.targets ??= []).push(target); }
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

// 글 목록과 연결을 함께 요청하고, 둘 다 받은 뒤 한 번만 배치한다.
async function renderHome(posts, links = ok({ links: [], min_score: 0.8 })) {
  const env = await setup("#/");
  assert.equal(env.pending[0].url, "/api/posts");
  assert.equal(env.pending[1].url, "/api/graph/links");
  env.pending[0].resolve(ok({ posts }));
  env.pending[1].resolve(links);
  await tick(); await tick();
  return env;
}
const px = (v) => { assert.match(String(v), /^-?\d+(\.\d+)?(px)?$/); return Number(String(v).replace("px", "")); };
const place = (li) => [px(li.style.left), px(li.style.top)];
const SVG_NS = "http://www.w3.org/2000/svg";
const lines = (root) => all(root, (n) => n.tag === "line");
const itemOf = (root, id) => all(root, (n) => n.tag === "li" && n.children[0].href === `#/posts/${id}`)[0];
const ends = (line) => ["x1", "y1", "x2", "y2"].map((k) => px(line.attrs[k]));
const linksOk = (links) => ok({ min_score: 0.8, links });
// 가짜 그래프 영역(600×400, 왼쪽 위 0,0)의 가운데(300, 200)에서 뷰포트(1000×800)의 10%만큼 위·왼쪽.
const CENTER = [200, 120];
const offsets = (root) => all(root, (n) => n.tag === "li").map((li) => place(li).map((v, i) => v - CENTER[i]));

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
  assert.deepEqual(stage.children.map((n) => n.className), ["graph-canvas", "home-left", "home-visual"]);
  assert.equal(stage.children[2].children[0].className, "graph-meta");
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

test("글 여러 개: 목록 순서대로 모든 글이 점이 되고(Tab 순서 유지) 위치는 결정적이고 처음 크기는 오른쪽 영역에 맞는다", async () => {
  const posts = Array.from({ length: 30 }, (_, i) => post(i));
  const { root } = await renderHome(posts);
  const nodes = byClass(root, "node");
  assert.deepEqual(nodes.map((n) => n.href), posts.map((p) => `#/posts/${p.id}`));
  const places = all(root, (n) => n.tag === "li").map(place);
  const xs = places.map(([x]) => x), ys = places.map(([, y]) => y);
  assert.ok(Math.max(...xs) - Math.min(...xs) + 112 <= 600.1, "점·레이블 전체 폭이 오른쪽 영역 폭 이내");
  assert.ok(Math.max(...ys) - Math.min(...ys) + 66 <= 400.1, "점·레이블 전체 높이가 오른쪽 영역 높이 이내");
  const again = all((await renderHome(posts)).root, (n) => n.tag === "li").map(place);
  assert.deepEqual(again, places);
  assert.equal(new Set(places.map(String)).size, 30);
});

const glowMatchesScreen = (root, width = 600) => {
  for (const li of all(root, (n) => n.tag === "li")) {
    assert.equal(li.children[0].style.vars["--node-position"], `${Math.round(Math.max(0, Math.min(1, place(li)[0] / width)) * 100)}%`);
  }
};

test("원점(피봇)은 그래프 영역 가운데에서 뷰포트 10%만큼 위·왼쪽에 그린다", async () => {
  const { root } = await renderHome([post(1), post(2), post(3), post(4), post(5)]);
  const places = all(root, (n) => n.tag === "li").map(place);
  const xs = places.map(([x]) => x), ys = places.map(([, y]) => y);
  assert.ok(Math.abs((Math.min(...xs) + Math.max(...xs)) / 2 - CENTER[0]) < 0.2);
  assert.ok(Math.abs((Math.min(...ys) + Math.max(...ys)) / 2 - CENTER[1]) < 0.2);
  glowMatchesScreen(root, 1000);
});

test("그래프 층은 오른쪽 영역 밖 전체 화면에 놓이고, 왼쪽 콘텐츠·안내가 그 위에 온다", async () => {
  const { root } = await renderHome([post(1), post(2)]);
  const canvas = byClass(root, "graph-canvas")[0];
  const area = byClass(root, "graph")[0];
  assert.equal(byClass(area, "graph-canvas").length, 0, "그래프 층은 오른쪽 영역 안에 갇히지 않는다");
  assert.equal(byClass(area, "graph-fit").length, 1, "오른쪽 영역에는 맞춤 배율 기준 상자만 남는다");
  const stage = byClass(root, "home-stage")[0];
  assert.equal(stage.children[0], canvas, "그래프 층을 먼저 두어 왼쪽 콘텐츠·안내가 위에 그려진다");
  assert.deepEqual(stage.children.slice(1).map((n) => n.className), ["home-left", "home-visual"]);
});

test("휠은 페이지 대신 그래프를 원점 기준으로 확대·축소하고 0.5~3배에 갇힌다", async () => {
  const posts = [post(1), post(2), post(3), post(4)];
  const env = await renderHome(posts, linksOk([{ source: posts[0].id, target: posts[1].id, score: 0.9 }]));
  const wheel = byClass(env.root, "home-stage")[0].listeners.wheel; // 홈 화면 어디서 굴려도
  assert.equal(wheel.options?.passive, false, "기본 스크롤을 막으려면 passive가 아니어야 한다");
  const before = offsets(env.root);
  const ratio = (after) => after.flatMap((o, i) => o.map((v, k) => (before[i][k] ? v / before[i][k] : null))).filter((r) => r !== null);
  const send = (deltaY, ctrlKey = false) => { let prevented = false; wheel({ deltaY, ctrlKey, preventDefault() { prevented = true; } }); return prevented; };

  assert.equal(send(-200), true);
  const zoomed = ratio(offsets(env.root));
  assert.ok(zoomed[0] > 1 && zoomed.every((r) => Math.abs(r - zoomed[0]) < 0.02), `가운데 기준 같은 비율 ${zoomed}`);
  const [line] = all(env.root, (n) => n.tag === "line");
  const [a, b] = [itemOf(env.root, posts[0].id), itemOf(env.root, posts[1].id)].map(place);
  assert.deepEqual(["x1", "y1", "x2", "y2"].map((k) => px(line.attrs[k])), [...a, ...b], "선도 같은 변환을 따른다");
  glowMatchesScreen(env.root, 1000);

  for (let i = 0; i < 50; i++) send(-500);
  assert.ok(ratio(offsets(env.root)).every((r) => Math.abs(r - 3) < 0.02), "최대 3배");
  const outside = all(env.root, (n) => n.tag === "li").map(place).filter(([x, y]) => x < 0 || x > 600 || y < 0 || y > 400);
  assert.ok(outside.length > 0, "확대하면 원래 오른쪽 영역 밖 좌표에도 점을 그린다");
  for (let i = 0; i < 80; i++) send(500, true); // 트랙패드 핀치도 같은 경로
  assert.ok(ratio(offsets(env.root)).every((r) => Math.abs(r - 0.5) < 0.02), "최소 0.5배");
});

test("창 크기가 바뀌면 배치는 그대로 두고 맞춤 배율만 다시 계산한다", async () => {
  const env = await renderHome([post(1), post(2), post(3), post(4), post(5)]);
  const before = offsets(env.root);
  const area = byClass(env.root, "graph-fit")[0];
  assert.equal(env.observers.length, 1);
  assert.ok(env.observers[0].targets.includes(area), "맞춤 배율 기준인 오른쪽 영역 크기를 지켜본다");
  area.rect = { left: 0, top: 0, width: 300, height: 200 };
  env.observers[0].callback();
  const after = all(env.root, (n) => n.tag === "li").map((li) => place(li).map((v, i) => v - [50, 20][i]));
  const ratios = after.flatMap((o, i) => o.map((v, k) => (before[i][k] ? v / before[i][k] : null))).filter((r) => r !== null);
  assert.ok(ratios.every((r) => Math.abs(r - ratios[0]) < 0.02), `같은 배치를 같은 비율로 ${ratios}`);
  glowMatchesScreen(env.root, 1000);
  env.location.hash = "#/new";
  await env.route();
  env.observers[0].callback(); // 다른 화면으로 간 뒤에는 관찰을 멈춘다
  assert.equal(env.observers[0].disconnected, true);
});

test("제목의 HTML은 해석하지 않고 글자로 넣는다", async () => {
  const title = '<img src=x onerror="alert(1)">';
  const { root } = await renderHome([post(1, { title })]); // innerHTML을 쓰면 Element가 예외를 던짐
  assert.equal(byClass(root, "label")[0].textContent, title);
});

test("연결 응답 전에는 그리지 않고, 연결이 0개면 선과 안내 없이 점만 보여 준다", async () => {
  const env = await setup("#/");
  env.pending[0].resolve(ok({ posts: [post(1), post(2)] }));
  await tick(); await tick();
  assert.equal(byClass(env.root, "node").length, 0);
  const { root } = await renderHome([post(1), post(2)]);
  assert.equal(byClass(root, "node").length, 2);
  assert.equal(all(root, (n) => ["svg", "line", "path"].includes(n.tag)).length, 0);
  assert.equal(byClass(root, "graph-link-note").length, 0);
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

// --- AI 추천 연결(시험 적용) ---


test("연결된 점 중심끼리 같은 화면 좌표로 선을 그리고, 점수가 높을수록 밝다", async () => {
  const posts = [post(1), post(2), post(3), post(4)];
  const { root } = await renderHome(posts, linksOk([
    { source: posts[0].id, target: posts[1].id, score: 0.95 },
    { source: posts[2].id, target: posts[3].id, score: 0.8 }]));
  const canvas = byClass(root, "graph-canvas")[0];
  const svg = canvas.children[0];
  assert.equal(svg.tag, "svg");
  assert.equal(svg.ns, SVG_NS);
  assert.equal(svg.attrs.class, "graph-links");
  assert.equal(svg.attrs["aria-hidden"], "true");
  assert.equal(canvas.children[1].className, "graph-area"); // 점 목록이 선 위에 온다
  const [strong, weak] = lines(svg);
  assert.equal(lines(svg).length, 2);
  assert.deepEqual(ends(strong), [...place(itemOf(root, posts[0].id)), ...place(itemOf(root, posts[1].id))]);
  assert.deepEqual(ends(weak), [...place(itemOf(root, posts[2].id)), ...place(itemOf(root, posts[3].id))]);
  const [hi, lo] = [strong, weak].map((l) => Number(l.attrs["stroke-opacity"]));
  assert.ok(hi > lo && hi <= 0.6 && lo >= 0.3, `${hi} ${lo}`); // 기준값 바로 위 연결도 보이되 노드보다 약하게
  assert.equal(byClass(root, "node")[0].href, `#/posts/${posts[0].id}`);
  assert.equal(byClass(byClass(root, "graph-meta")[0], "graph-link-note")[0].textContent, "선: AI 추천 연결 (내용 유사도)");
});

test("연결된 점이 연결 안 된 점보다 가깝게 놓인다", async () => {
  const posts = [post(1), post(2), post(3), post(4)];
  const { root } = await renderHome(posts, linksOk([{ source: posts[0].id, target: posts[2].id, score: 0.83 }]));
  const at = (p) => place(itemOf(root, p.id));
  const d = (a, b) => Math.hypot(at(a)[0] - at(b)[0], at(a)[1] - at(b)[1]);
  const linked = d(posts[0], posts[2]);
  for (const [a, b] of [[0, 1], [0, 3], [1, 2], [1, 3], [2, 3]]) assert.ok(linked < d(posts[a], posts[b]), `${a}-${b}`);
});

test("연결 API가 실패하거나 형식이 틀려도 점은 겹치지 않게 펼쳐 보이고 선만 생략한다", async () => {
  const posts = [post(1), post(2), post(3)];
  for (const response of [{ ok: false, status: 503, json: async () => ({ error: { message: "꺼짐" } }) }, ok({}), ok({ links: null })]) {
    const { root } = await renderHome(posts, response);
    assert.equal(byClass(root, "node").length, 3);
    assert.equal(new Set(all(root, (n) => n.tag === "li").map((li) => String(place(li)))).size, 3);
    assert.equal(all(root, (n) => n.tag === "svg").length, 0);
    assert.equal(byClass(root, "graph-link-note").length, 0);
    assert.equal(byClass(root, "error").length, 0);
    assert.doesNotMatch(text(root), /꺼짐/);
  }
});

test("현재 점에 없는 글을 가리키는 연결은 그리지 않는다", async () => {
  const posts = [post(1), post(2)];
  const { root } = await renderHome(posts, linksOk([
    { source: posts[0].id, target: post(9).id, score: 0.9 }, { source: posts[0].id, target: posts[1].id, score: 0.85 }]));
  assert.equal(lines(root).length, 1);
});

test("응답이 늦게 오면 이후 화면에 그래프를 그리지 않는다", async () => {
  const posts = [post(1), post(2)];
  const env = await setup("#/");
  env.location.hash = "#/new";
  await env.route();
  env.pending[0].resolve(ok({ posts }));
  env.pending[1].resolve(linksOk([{ source: posts[0].id, target: posts[1].id, score: 0.9 }]));
  await tick(); await tick();
  assert.equal(all(env.root, (n) => n.tag === "svg").length, 0);
  assert.equal(byClass(env.root, "node").length, 0);
  assert.equal(env.root.children[0].textContent, "글 작성");
});
