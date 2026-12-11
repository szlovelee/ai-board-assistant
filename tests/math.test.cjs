const test = require("node:test");
const assert = require("node:assert/strict");
const { Element, setup } = require("./helpers/fake-dom.cjs");

test("인라인과 블록 수식을 KaTeX에 각각 맞는 표시 모드로 전달한다", async () => {
  const calls = [];
  const env = await setup("#/new", { katex: { render: (...args) => calls.push(args) } });
  const root = new Element("div");
  const inline = Object.assign(new Element("span"), { className: "math inline", textContent: "x_i^2" });
  const block = Object.assign(new Element("div"), { className: "math block", textContent: "E=mc^2" });
  root.append(inline, block);
  await env.module("math.js").renderMath(root);
  assert.equal(calls.length, 2);
  assert.equal(calls[0][0], "x_i^2");
  assert.equal(calls[0][2].displayMode, false);
  assert.equal(calls[1][0], "E=mc^2");
  assert.equal(calls[1][2].displayMode, true);
  assert.equal(calls[0][2].trust, false);
});

test("수식이 없는 화면은 KaTeX 파일을 불러오지 않는다", async () => {
  const env = await setup("#/new");
  await env.module("math.js").renderMath(new Element("div"));
  assert.equal(env.head.children.length, 0);
});

test("수식이 있으면 로컬 KaTeX를 불러온 뒤 조판한다", async () => {
  const env = await setup("#/new");
  const root = new Element("div");
  root.append(Object.assign(new Element("span"), { className: "math inline", textContent: "a+b" }));
  const done = env.module("math.js").renderMath(root);
  assert.equal(env.head.children[0].src, "/static/vendor/katex/katex.min.js");
  const rendered = [];
  env.globals.katex = { render: (...args) => rendered.push(args) };
  env.head.children[0].listeners.load();
  await done;
  assert.equal(rendered[0][0], "a+b");
});
