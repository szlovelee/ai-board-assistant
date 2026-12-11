// 서버의 dollarmath 요소만 KaTeX로 조판한다. 코드블록과 일반 텍스트는 건드리지 않는다.
import { el } from "./dom.js";

let katexPromise;

function loadKatex() {
  if (globalThis.katex) return Promise.resolve(globalThis.katex);
  if (!katexPromise) {
    katexPromise = new Promise((resolve, reject) => {
      const script = el("script", { src: "/static/vendor/katex/katex.min.js" });
      script.addEventListener("load", () => {
        if (globalThis.katex) resolve(globalThis.katex);
        else reject(new Error("KaTeX를 불러오지 못했습니다."));
      });
      script.addEventListener("error", () => reject(new Error("KaTeX를 불러오지 못했습니다.")));
      document.head.append(script);
    }).catch((error) => {
      katexPromise = null;
      throw error;
    });
  }
  return katexPromise;
}

export async function renderMath(root) {
  const elements = [...root.querySelectorAll(".math")];
  if (!elements.length) return;
  try {
    const katex = await loadKatex();
    for (const node of elements) {
      katex.render(node.textContent.trim(), node, {
        displayMode: node.tagName === "DIV" || node.tag === "div",
        throwOnError: false,
        trust: false,
      });
    }
  } catch (error) {
    for (const node of elements) {
      node.replaceChildren(el("span", { className: "error", textContent: "수식 표시 오류: " }),
        el("code", { textContent: node.textContent }));
    }
  }
}
