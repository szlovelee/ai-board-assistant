// 홈 그래프 배치: 의존성 없는 작은 힘 기반 배치(Fruchterman–Reingold 방식). 무작위 없이 순서 기반 초기 위치와
// 고정 반복 횟수를 써서 같은 데이터면 항상 같은 위치가 나온다. 결과는 원점(0, 0) 중심의 px 좌표이고,
// 화면에서는 영역 가운데를 원점으로 (맞춤 배율 × 확대 배율)만큼 점 사이 거리만 늘리거나 줄인다.

// 기준 정사각형 한 변의 최소값(px): 이 안에서 점·레이블 상자가 겹치지 않게 배치한다.
const REF_SIZE = 320;
export const FIT_MAX = 2; // 공간이 넉넉해도 맞춤 배율은 2배까지만
export const ZOOM_MIN = 0.5;
export const ZOOM_MAX = 3;
// 피봇(원점을 그리는 화면 위치): 오른쪽 그래프 영역 가운데에서 뷰포트 크기의 이 비율만큼 위·왼쪽.
export const PIVOT_SHIFT = 0.1;
// 노드 하나가 차지하는 상자(px): 레이블 폭 6.5rem + 여백, 점 16px + 6px + 레이블 2줄(18px) + 여백. 점 중심은 위에서 8px.
export const NODE_BOX = { width: 112, height: 66, dotY: 8 };
const ITERATIONS = 300;

export function layoutGraph(ids, links, minScore) {
  const n = ids.length;
  const { width: bw, height: bh, dotY } = NODE_BOX;
  // 노드 수에 맞춰 상자 면적의 3배를 확보한 정사각형(가로 영역·세로 영역 어디에나 맞추기 쉽게).
  const W = Math.max(REF_SIZE, Math.ceil(Math.sqrt(n * bw * bh * 3))), H = W;
  const index = new Map(ids.map((id, i) => [id, i]));
  const edges = links.filter((l) => index.has(l.source) && index.has(l.target) && l.source !== l.target)
    // 당기는 힘: 밀어내기보다 충분히 세게(×6) 해야 연결된 점이 실제로 붙는다. 점수가 높을수록 최대 4배 더 세다.
    .map((l) => [index.get(l.source), index.get(l.target), 6 * (1 + 3 * Math.max(0, Math.min(1, (l.score - minScore) / (1 - minScore))))]);
  const minX = bw / 2, maxX = W - bw / 2, minY = dotY, maxY = H - (bh - dotY);
  const clamp = (p) => {
    p.x = Math.max(minX, Math.min(maxX, p.x));
    p.y = Math.max(minY, Math.min(maxY, p.y));
  };

  // 순서 기반 초기 위치: 가운데에서 황금각 나선으로 퍼진다.
  const cx = W / 2, cy = H / 2, step = Math.min(W, H) / (2 * Math.sqrt(n + 1));
  const pos = ids.map((_, i) => {
    const r = n === 1 ? 0 : step * Math.sqrt(i + 0.5), a = i * 2.399963;
    const p = { x: cx + r * Math.cos(a), y: cy + r * Math.sin(a) };
    clamp(p);
    return p;
  });

  const k = Math.sqrt((W * H) / Math.max(n, 1)); // 이상적인 간격
  const gravity = (1.5 * k) / W;
  for (let it = 0; it < ITERATIONS; it++) {
    const temp = (W / 8) * (1 - it / ITERATIONS) + 0.5;
    const disp = pos.map(() => ({ x: 0, y: 0 }));
    for (let i = 0; i < n; i++) {
      for (let j = i + 1; j < n; j++) { // 모든 점끼리 밀어낸다
        const dx = pos[i].x - pos[j].x, dy = pos[i].y - pos[j].y, d = Math.max(Math.hypot(dx, dy), 0.01);
        const f = (k * k) / d;
        disp[i].x += (dx / d) * f; disp[i].y += (dy / d) * f;
        disp[j].x -= (dx / d) * f; disp[j].y -= (dy / d) * f;
      }
    }
    for (const [i, j, w] of edges) { // 연결된 점끼리 당긴다: 점수가 높을수록 세게
      const dx = pos[i].x - pos[j].x, dy = pos[i].y - pos[j].y, d = Math.max(Math.hypot(dx, dy), 0.01);
      const f = (w * d * d) / k;
      disp[i].x -= (dx / d) * f; disp[i].y -= (dy / d) * f;
      disp[j].x += (dx / d) * f; disp[j].y += (dy / d) * f;
    }
    for (let i = 0; i < n; i++) {
      disp[i].x += (cx - pos[i].x) * gravity; // 가운데로 약하게 끌어 화면 밖으로 나가지 않게
      disp[i].y += (cy - pos[i].y) * gravity;
      const len = Math.hypot(disp[i].x, disp[i].y);
      if (len > 0) {
        pos[i].x += (disp[i].x / len) * Math.min(len, temp);
        pos[i].y += (disp[i].y / len) * Math.min(len, temp);
      }
      clamp(pos[i]);
    }
  }
  resolveOverlaps(pos, clamp);
  // 점 중심들의 경계 상자 가운데를 원점으로 옮긴다. 화면에서는 이 원점이 어떤 배율에서도 영역 가운데에 온다.
  const ox = n ? (Math.min(...pos.map((p) => p.x)) + Math.max(...pos.map((p) => p.x))) / 2 : 0;
  const oy = n ? (Math.min(...pos.map((p) => p.y)) + Math.max(...pos.map((p) => p.y))) / 2 : 0;
  return { positions: new Map(ids.map((id, i) => [id, { x: pos[i].x - ox, y: pos[i].y - oy }])) };
}

// 영역(width×height px) 가운데를 원점으로 할 때 모든 점·레이블 상자가 영역 안에 드는 가장 큰 배율(최대 FIT_MAX).
// 점·레이블 크기는 배율과 상관없이 그대로다.
export function fitScale(positions, width, height) {
  const { width: bw, height: bh, dotY } = NODE_BOX;
  let scale = FIT_MAX;
  for (const { x, y } of positions.values()) {
    if (x) scale = Math.min(scale, (width / 2 - bw / 2) / Math.abs(x));
    if (y < 0) scale = Math.min(scale, (height / 2 - dotY) / -y);
    if (y > 0) scale = Math.min(scale, (height / 2 - (bh - dotY)) / y);
  }
  return Math.max(scale, 0.05); // 영역이 상자보다 작아도 0이나 음수 배율은 쓰지 않는다
}

// area: 오른쪽 그래프 영역의 화면 사각형. 피봇이 화면 밖이나 헤더 아래(minTop 위)로 가지 않게 막는다.
export function pivotPoint(area, viewportWidth, viewportHeight, minTop) {
  const x = area.left + area.width / 2 - PIVOT_SHIFT * viewportWidth;
  const y = area.top + area.height / 2 - PIVOT_SHIFT * viewportHeight;
  return { x: Math.max(0, Math.min(viewportWidth, x)), y: Math.max(minTop, Math.min(viewportHeight, y)) };
}

export function toScreen(p, scale, width, height) {
  return { x: width / 2 + scale * p.x, y: height / 2 + scale * p.y };
}

// 휠 한 번의 확대 배율. 트랙패드 핀치(ctrlKey)는 deltaY가 작아 더 크게 반영한다.
export function zoomBy(zoom, deltaY, pinch = false) {
  return Math.max(ZOOM_MIN, Math.min(ZOOM_MAX, zoom * Math.exp(-deltaY * (pinch ? 0.01 : 0.0015))));
}

// 마지막으로 점·레이블 상자 겹침을 짧은 축 방향으로 밀어 푼다. 한쪽이 영역 끝에 막히면 다른 쪽이 더 움직이고,
// 그래도 안 되면 다른 축으로 민다. 겹침이 남으면 테스트가 잡는다(상자 면적의 3배를 확보해 세로 여유가 있다).
function resolveOverlaps(pos, clamp) {
  const { width: bw, height: bh } = NODE_BOX;
  const push = (a, b, axis, need, dir) => {
    let moved = 0;
    for (const [p, sign, share] of [[a, -1, need / 2], [b, 1, need], [a, -1, need]]) {
      const before = p[axis];
      p[axis] += sign * dir * Math.min(share, need - moved);
      clamp(p);
      moved += Math.abs(p[axis] - before);
      if (moved >= need - 1e-9) return true;
    }
    return false;
  };
  for (let pass = 0; pass < 1000; pass++) {
    let moved = false;
    for (let i = 0; i < pos.length; i++) {
      for (let j = i + 1; j < pos.length; j++) {
        const dx = pos[j].x - pos[i].x, dy = pos[j].y - pos[i].y;
        const ox = bw - Math.abs(dx), oy = bh - Math.abs(dy);
        if (ox <= 0 || oy <= 0) continue;
        moved = true;
        const axes = [["x", ox + 0.01, dx >= 0 ? 1 : -1], ["y", oy + 0.01, dy >= 0 ? 1 : -1]];
        // 처음에는 덜 겹친 축으로, 그래도 맴돌면(가로 2칸에 세 점 등) 여유가 큰 세로로만 민다.
        if (ox / bw >= oy / bh || pass >= 100) axes.reverse();
        if (!push(pos[i], pos[j], ...axes[0])) push(pos[i], pos[j], ...axes[1]);
      }
    }
    if (!moved) return;
  }
}
