// 상세 본문의 ```mermaid 코드블록을 다이어그램 이미지로 바꾼다.
import { el } from "./dom.js";

let mermaidReady = null;

// 다이어그램도 style.css의 검정·회색·보라 토큰을 사용한다.
function themeVariables() {
  const css = getComputedStyle(document.documentElement);
  const v = (name) => css.getPropertyValue(name).trim();
  return {
    darkMode: true,
    background: v("--surface"),
    // SVG를 <img>로 다시 열 때도 같은 글꼴로 그려지도록 내장 글꼴을 사용한다.
    fontFamily: "sans-serif",
    fontSize: "13px",
    primaryColor: v("--color-dusk-violet"),
    primaryTextColor: v("--text"),
    primaryBorderColor: v("--color-fog"),
    secondaryColor: v("--color-void-black"),
    secondaryTextColor: v("--text"),
    secondaryBorderColor: v("--color-fog"),
    tertiaryColor: v("--surface"),
    tertiaryTextColor: v("--text"),
    tertiaryBorderColor: v("--color-fog"),
    lineColor: v("--color-pale-mist"),
    textColor: v("--text"),
    mainBkg: v("--color-dusk-violet"),
    nodeBorder: v("--color-fog"),
    clusterBkg: v("--color-void-black"),
    clusterBorder: v("--color-fog"),
    edgeLabelBackground: v("--color-void-black"),
    titleColor: v("--text"),
    actorBkg: v("--color-dusk-violet"),
    actorBorder: v("--color-fog"),
    actorTextColor: v("--text"),
    actorLineColor: v("--muted"),
    signalColor: v("--text"),
    signalTextColor: v("--text"),
    labelBoxBkgColor: v("--color-void-black"),
    labelBoxBorderColor: v("--color-fog"),
    labelTextColor: v("--text"),
    loopTextColor: v("--text"),
    activationBkgColor: v("--color-dusk-violet"),
    activationBorderColor: v("--color-fog"),
    sequenceNumberColor: v("--color-ghost-white"),
    noteBkgColor: v("--color-void-black"),
    noteTextColor: v("--color-ghost-white"),
    noteBorderColor: v("--color-fog"),
  };
}
let mermaidInitialized = false;
let mermaidSeq = 0;

// Mermaid는 용량이 커서 mermaid 코드블록이 있는 글에서만 로컬 파일을 불러온다.
function loadMermaid() {
  if (globalThis.mermaid) return Promise.resolve(globalThis.mermaid);
  mermaidReady ??= new Promise((resolve, reject) => {
    const script = el("script", { src: "/static/vendor/mermaid.min.js" });
    script.addEventListener("load", () => resolve(globalThis.mermaid));
    script.addEventListener("error", () => {
      mermaidReady = null;
      reject(new Error("Mermaid 스크립트를 불러오지 못했습니다."));
    });
    document.head.append(script);
  });
  return mermaidReady;
}

// 그린 SVG를 <img>로 넣는다: 페이지 CSP(style/script 'self')를 완화하지 않아도 SVG 안의 스타일이 적용되고,
// 이미지로 열린 SVG는 스크립트·이벤트 핸들러·외부 자원을 실행하지 않는다.
function svgImage(svg) {
  // 라벨 속 <br> 같은 HTML 문법을 이미지가 읽을 수 있는 올바른 XML로 다시 직렬화한다.
  const node = new DOMParser().parseFromString(svg, "text/html").querySelector("svg");
  const xml = new XMLSerializer().serializeToString(node);
  const img = el("img", { className: "mermaid-diagram", alt: "Mermaid 다이어그램", src: `data:image/svg+xml;charset=utf-8,${encodeURIComponent(xml)}` });
  const width = Number(svg.match(/viewBox="[-\d.]+ [-\d.]+ ([\d.]+)/)?.[1]);
  return { img, width };
}

function diagramFigure(svg, source) {
  const { img, width } = svgImage(svg);
  const smaller = el("button", { type: "button", textContent: "−" });
  const larger = el("button", { type: "button", textContent: "+" });
  const fit = el("button", { type: "button", textContent: "맞춤" });
  const scale = el("span", { className: "mermaid-scale", textContent: "100%" });
  smaller.setAttribute("aria-label", "다이어그램 축소");
  larger.setAttribute("aria-label", "다이어그램 확대");
  fit.setAttribute("aria-label", "다이어그램 화면에 맞춤");
  let zoom = 1;
  const updateZoom = () => {
    const percent = Math.round(zoom * 100);
    img.style.width = width ? `min(${percent}%, ${Math.ceil(width * zoom)}px)` : `${percent}%`;
    scale.textContent = `${percent}%`;
    smaller.disabled = zoom <= 0.5;
    larger.disabled = zoom >= 2.5;
  };
  smaller.addEventListener("click", () => { zoom = Math.max(0.5, zoom - 0.25); updateZoom(); });
  larger.addEventListener("click", () => { zoom = Math.min(2.5, zoom + 0.25); updateZoom(); });
  fit.addEventListener("click", () => { zoom = 1; updateZoom(); });
  updateZoom();
  return el("figure", { className: "mermaid" },
    el("div", { className: "mermaid-toolbar" }, smaller, scale, larger, fit),
    el("div", { className: "mermaid-viewport" }, img),
    el("details", {}, el("summary", { textContent: "다이어그램 원문" }), el("pre", {}, el("code", { textContent: source }))));
}

function initialize(mermaid) {
  if (mermaidInitialized) return;
  // strict: 다이어그램 글자 속 HTML은 글자로 처리하고 클릭 스크립트를 막는다(기본값을 명시).
  // 글 원문의 %%{init}%%·style·classDef 지시는 이 테마보다 우선할 수 있다(README 한계 참고).
  mermaid.initialize({
    startOnLoad: false,
    securityLevel: "strict",
    theme: "base",
    htmlLabels: false,
    fontFamily: "sans-serif",
    flowchart: { padding: 12, diagramPadding: 16, wrappingWidth: 120 },
    themeVariables: themeVariables(),
  });
  mermaidInitialized = true; // 실패하면 다음 상세 화면에서 다시 시도한다
}

export async function renderMermaid(container) {
  const blocks = [...container.querySelectorAll("pre > code.language-mermaid")];
  if (blocks.length === 0) return;
  const showError = (pre, source, err) => pre.replaceWith(el("div", { className: "mermaid-error" },
    el("p", { className: "error", textContent: `다이어그램을 그리지 못했습니다: ${err.message}` }),
    el("pre", {}, el("code", { textContent: source }))));
  let mermaid;
  try {
    mermaid = await loadMermaid();
  } catch (err) {
    blocks.forEach((code) => showError(code.parentElement, code.textContent, err));
    return;
  }
  try {
    initialize(mermaid);
  } catch (err) {
    // 테마 값이 비거나 잘못돼도 본문은 그대로 두고 다이어그램 자리만 오류와 원문으로 바꾼다.
    blocks.forEach((code) => showError(code.parentElement, code.textContent, err));
    return;
  }
  for (const code of blocks) {
    const source = code.textContent;
    const pre = code.parentElement;
    try {
      const { svg } = await mermaid.render(`mermaid-${++mermaidSeq}`, source);
      pre.replaceWith(diagramFigure(svg, source));
    } catch (err) {
      showError(pre, source, err);
    }
  }
}
