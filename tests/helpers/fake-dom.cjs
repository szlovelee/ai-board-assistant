// 작성·상세 화면 테스트용 최소 DOM과 지연 fetch. 실제 ES 모듈은 load-app.cjs로 불러온다.
const assert = require("node:assert/strict");
const { loadApp } = require("./load-app.cjs");

const tick = () => new Promise((r) => setImmediate(r));

class Element {
  constructor(tag) {
    this.tag = tag;
    this.children = [];
    this.parentElement = null;
    this._text = "";
    this.attrs = {};
    this.listeners = {};
    this.style = { setProperty() {} };
    this.dataset = {};
    this.className = "";
  }
  get textContent() { return this.children.length ? this.children.map((c) => c.textContent).join("") : this._text; }
  set textContent(v) { this.children = []; this._text = String(v); }
  append(...c) {
    for (const n of c) {
      const node = typeof n === "string" ? Object.assign(new Element("#text"), { textContent: n }) : n;
      node.parentElement = this;
      this.children.push(node);
    }
  }
  replaceChildren(...c) { this.children = []; this.append(...c); }
  replaceWith(n) {
    const p = this.parentElement;
    p.children[p.children.indexOf(this)] = n;
    n.parentElement = p;
  }
  addEventListener(type, fn) { this.listeners[type] = fn; }
  setAttribute(k, v) { this.attrs[k] = String(v); }
  getAttribute(k) { return this.attrs[k] ?? null; }
  removeAttribute(k) { delete this.attrs[k]; }
  focus() { this.focused = true; }
  setSelectionRange(start, end) { this.selectionStart = start; this.selectionEnd = end; }
  scrollIntoView() { this.scrolledIntoView = true; }
  set innerHTML(html) {
    // 서버가 렌더링한 Markdown 결과의 mermaid 코드블록 모양만 흉내 낸다.
    this.children = [];
    const math = String(html).match(/^<span class="math (inline|block)">([^<]*)<\/span>$/); // 수식 요소 하나
    if (math) {
      this.append(Object.assign(new Element(math[1] === "block" ? "div" : "span"), { className: `math ${math[1]}`, textContent: math[2] }));
      return;
    }
    const m = html.match(/^<pre><code class="language-mermaid">([\s\S]*)<\/code><\/pre>$/);
    if (!m) { this._text = html; return; }
    const pre = new Element("pre");
    const code = Object.assign(new Element("code"), { className: "language-mermaid" });
    code.textContent = m[1].replace(/&lt;/g, "<").replace(/&gt;/g, ">").replace(/&quot;/g, '"').replace(/&amp;/g, "&");
    pre.append(code);
    this.append(pre);
  }
  querySelectorAll(sel) {
    if (sel === ".math") return all(this, (n) => (n.className || "").split(" ").includes("math"));
    assert.equal(sel, "pre > code.language-mermaid");
    return all(this, (n) => n.tag === "code" && n.className === "language-mermaid" && n.parentElement?.tag === "pre");
  }
  // textarea.setRangeText(text, start, end, "end") 동작
  setRangeText(text, start, end, mode) {
    assert.equal(mode, "end");
    this.value = this.value.slice(0, start) + text + this.value.slice(end);
    this.selectionStart = this.selectionEnd = start + text.length;
  }
}

function all(node, pred, out = []) {
  if (pred(node)) out.push(node);
  node.children.forEach((c) => all(c, pred, out));
  return out;
}
const newFormRoot = (node) => { while (node.parentElement) node = node.parentElement; return node; };
const byName = (root, name) => all(root, (n) => n.name === name)[0];
const byClass = (root, cls) => all(root, (n) => (n.className || "").split(" ").includes(cls));

class FakeFormData {
  constructor(form) { this.entriesList = form ? all(form, (n) => n.name && n.tag !== "input-file").map((n) => [n.name, n.value ?? ""]) : []; }
  append(k, v) { this.entriesList.push([k, v]); }
  entries() { return this.entriesList[Symbol.iterator](); }
}

// 테스트용 CSS 변수 값(실제 값은 style.css :root 등록부).
const CSS_VARS = {
  "--color-void-black": "#000000", "--color-ghost-white": "#ffffff",
  "--color-ash-border": "#4d4d4d", "--color-fog": "#999999",
  "--color-pale-mist": "#c6c6c6", "--color-dusk-violet": "#343755",
  "--bg": "#000000", "--surface": "#000000", "--text": "#ffffff", "--muted": "#c6c6c6",
};

async function setup(hash, { mermaid, katex, confirm = () => true } = {}) {
  const root = new Element("main");
  const pending = [];
  const head = new Element("head");
  const confirms = [];
  const globals = {
    document: {
      getElementById: () => root,
      createElement: (t) => new Element(t),
      querySelectorAll: () => [],
      head,
    },
    location: { hash },
    window: { addEventListener() {} },
    requestAnimationFrame: (callback) => callback(),
    fetch: (url, opts = {}) => new Promise((resolve) => pending.push({ url, opts, resolve })),
    FormData: FakeFormData,
    DOMParser: class { parseFromString(text) { return { querySelector: () => ({ text }) }; } },
    XMLSerializer: class { serializeToString(node) { return "xml:" + node.text; } },
    confirm: (message) => { confirms.push(message); return confirm(message); },
    getComputedStyle: () => ({ getPropertyValue: (name) => ` ${CSS_VARS[name] ?? ""}` }),
    console, Date, encodeURIComponent, decodeURIComponent, encodeURI, Object,
  };
  if (mermaid) globals.mermaid = mermaid;
  if (katex) globals.katex = katex;
  const { module } = await loadApp(globals);
  return { root, pending, head, confirms, location: globals.location, window: globals.window, module, globals };
}
const ok = (data, status = 200) => ({ ok: status < 400, status, json: async () => data });

module.exports = { CSS_VARS, Element, all, byName, byClass, newFormRoot, tick, ok, setup };
