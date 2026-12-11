// 홈 노트 그래프: 저장된 글을 점으로 보여 주고 점에서 상세로 이동한다.
import { api } from "./api.js";
import { app, el } from "./dom.js";
import { isCurrent } from "./view.js";

let colorObserver = null;

export function stopGraphObservation() {
  colorObserver?.disconnect();
  colorObserver = null;
}

function positionColors(list, nodes) {
  const area = list.getBoundingClientRect();
  if (!area.width) return;
  for (const item of nodes) {
    const link = item.firstElementChild;
    const bounds = link.getBoundingClientRect();
    const center = bounds.left + bounds.width / 2;
    const position = Math.max(0, Math.min(1, (center - area.left) / area.width));
    link.style.setProperty("--node-position", `${Math.round(position * 100)}%`);
  }
}

// 점은 CSS grid 칸 안에서 칸 여백보다 작게 흔든다: 화면 폭에 맞게 다시 흐르고 레이블이 겹치지 않는다.
// 값은 -1~1이며 같은 순서면 항상 같은 위치가 된다.
function nodeOffset(i) {
  return { x: ((i * 0.618034) % 1) * 2 - 1, y: ((i * 0.381966 + 0.5) % 1) * 2 - 1 };
}

export async function renderGraph(token) {
  stopGraphObservation();
  const { posts } = await api("/api/posts");
  if (!isCurrent(token)) return;
  const intro = el("div", { className: "graph-intro" },
    el("h1", { className: "home-title", textContent: "Note it. Own it." }),
    el("p", { className: "home-note", textContent: "임시 화면입니다." }));
  const graphMeta = el("div", { className: "graph-meta" },
    el("p", { className: "graph-count", textContent: `노트 ${posts.length}개` }),
    el("p", { className: "graph-help", textContent: posts.length
      ? "점을 클릭해 글을 엽니다. 키보드는 Tab → Enter."
      : "아직 노트가 없습니다. 첫 노트를 작성해 보세요." }));
  const left = el("div", { className: "home-left" }, intro,
    el("a", { className: "home-create", href: "#/new" },
      el("span", { className: "home-create-icon" }),
      el("span", { textContent: posts.length ? "새 노트 작성" : "첫 노트 작성" })));
  const nodes = posts.map((p, i) => {
    const offset = nodeOffset(i);
    const link = el("a", { className: "node", href: `#/posts/${encodeURIComponent(p.id)}`, title: `${p.title} — ${p.author}` },
      el("span", { className: "dot" }),
      el("span", { className: "label", textContent: p.title }));
    const item = el("li", {}, link);
    item.style.setProperty("--dx", offset.x.toFixed(3));
    item.style.setProperty("--dy", offset.y.toFixed(3));
    return item;
  });
  const list = el("ul", { className: "graph-area" }, ...nodes);
  list.setAttribute("aria-label", `노트 ${posts.length}개`);
  const graph = el("div", { className: "graph" }, list);
  const stage = el("section", { className: "home-stage" }, left,
    el("div", { className: "home-visual" }, graphMeta, graph));
  stage.setAttribute("aria-label", "노트 홈");
  app.replaceChildren(stage);
  if (posts.length === 0) return;
  const updateColors = () => { if (isCurrent(token)) positionColors(list, nodes); };
  updateColors();
  if (typeof ResizeObserver !== "undefined") {
    colorObserver = new ResizeObserver(updateColors);
    colorObserver.observe(list);
  }
}
