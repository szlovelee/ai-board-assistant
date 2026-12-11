// 홈 그래프 배치(graph_layout.js): 의존성 없는 결정적 힘 기반 배치, 원점 중심 좌표, 맞춤 배율과 휠 확대·축소.
// 의존 모듈이 없어 단독으로 불러온다. 실행: node --experimental-vm-modules --test tests/graph_layout.test.cjs
const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

async function layoutModule() {
  const file = path.join(__dirname, "../board/static/js/graph_layout.js");
  const mod = new vm.SourceTextModule(fs.readFileSync(file, "utf8"), { context: vm.createContext({ Math, Map, Number }) });
  await mod.link(() => { throw new Error("graph_layout.js는 다른 모듈을 가져오지 않는다"); });
  await mod.evaluate();
  return mod.namespace;
}

const ids = (n) => Array.from({ length: n }, (_, i) => `p${i}`);
const link = (source, target, score) => ({ source, target, score });
const dist = (a, b) => Math.hypot(a.x - b.x, a.y - b.y);
const same = (a, b) => JSON.stringify([...a]) === JSON.stringify([...b]); // vm 컨텍스트가 달라도 값으로 비교

// 노드 상자(점+레이블)를 배율 s로 화면 영역(width×height) 위에 놓았을 때의 사각형.
function boxes(m, positions, s = 1, width = 0, height = 0) {
  const { width: bw, height: bh, dotY } = m.NODE_BOX;
  return [...positions.values()].map((p) => {
    const c = m.toScreen(p, s, width, height);
    return { l: c.x - bw / 2, r: c.x + bw / 2, t: c.y - dotY, b: c.y - dotY + bh };
  });
}
function assertNoOverlap(list) {
  for (let i = 0; i < list.length; i++) {
    for (let j = i + 1; j < list.length; j++) {
      const A = list[i], B = list[j];
      assert.ok(A.r <= B.l + 1e-6 || B.r <= A.l + 1e-6 || A.b <= B.t + 1e-6 || B.b <= A.t + 1e-6, `상자 겹침 ${i},${j}`);
    }
  }
}

test("같은 데이터면 항상 같은 위치가 나온다", async () => {
  const links = [link("p0", "p1", 0.83), link("p2", "p3", 0.9)];
  const a = (await layoutModule()).layoutGraph(ids(6), links, 0.8);
  const b = (await layoutModule()).layoutGraph(ids(6), links, 0.8);
  assert.ok(same(a.positions, b.positions));
  assert.deepEqual([...a.positions.keys()], ids(6));
});

test("좌표는 원점 중심이다: 점 중심들의 경계 상자 가운데가 (0, 0)", async () => {
  const m = await layoutModule();
  for (const n of [1, 2, 5, 12]) {
    const pts = [...m.layoutGraph(ids(n), [link("p0", "p1", 0.9)], 0.8).positions.values()];
    const cx = (Math.min(...pts.map((p) => p.x)) + Math.max(...pts.map((p) => p.x))) / 2;
    const cy = (Math.min(...pts.map((p) => p.y)) + Math.max(...pts.map((p) => p.y))) / 2;
    assert.ok(Math.abs(cx) < 1e-6 && Math.abs(cy) < 1e-6, `n=${n} 중심 ${cx}, ${cy}`);
  }
});

test("연결된 점은 연결 안 된 어떤 두 점보다 가깝고, 연결 없는 점은 무리에서 떨어진다", async () => {
  const m = await layoutModule();
  const all = ids(5);
  const p = m.layoutGraph(all, [link("p0", "p1", 0.83)], 0.8).positions;
  const linked = dist(p.get("p0"), p.get("p1"));
  for (let i = 0; i < all.length; i++) {
    for (let j = i + 1; j < all.length; j++) {
      if (i === 0 && j === 1) continue;
      assert.ok(linked < dist(p.get(all[i]), p.get(all[j])), `${all[i]}-${all[j]}`);
    }
  }
});

test("점수가 높은 연결일수록 더 가깝다", async () => {
  const m = await layoutModule();
  const p = m.layoutGraph(ids(5), [link("p0", "p1", 0.98), link("p2", "p3", 0.81)], 0.8).positions;
  assert.ok(dist(p.get("p0"), p.get("p1")) < dist(p.get("p2"), p.get("p3")));
});

test("배치 자체(배율 1)에서 점·레이블 상자가 겹치지 않는다, 연결이 0개여도", async () => {
  const m = await layoutModule();
  for (const n of [1, 2, 3, 5, 8, 12, 20]) {
    const all = ids(n);
    assertNoOverlap(boxes(m, m.layoutGraph(all, all.slice(1).map((id, i) => link(all[i % 3], id, 0.8 + (i % 5) / 25)), 0.8).positions));
    assertNoOverlap(boxes(m, m.layoutGraph(all, [], 0.8).positions));
  }
  const star = ids(40); // 한 점에 모두 연결되어 가운데로 몰리는 경우
  assertNoOverlap(boxes(m, m.layoutGraph(star, star.slice(1).map((id) => link("p0", id, 0.85)), 0.8).positions));
});

test("맞춤 배율에서 모든 점·레이블이 영역 안에 있고, 공간이 넉넉하면 최대 배율에서 멈춘다", async () => {
  const m = await layoutModule();
  for (const [w, h] of [[334, 360], [780, 600], [1200, 300], [200, 150]]) {
    for (const n of [1, 2, 5, 12]) {
      const { positions } = m.layoutGraph(ids(n), [link("p0", "p1", 0.9)], 0.8);
      const s = m.fitScale(positions, w, h);
      assert.ok(s > 0 && s <= m.FIT_MAX, `${w}x${h} n=${n} s=${s}`);
      if (w >= m.NODE_BOX.width && h >= m.NODE_BOX.height) {
        for (const b of boxes(m, positions, s, w, h)) {
          assert.ok(b.l >= -1e-6 && b.r <= w + 1e-6 && b.t >= -1e-6 && b.b <= h + 1e-6, `${w}x${h} n=${n} 영역 밖`);
        }
      }
    }
  }
  assert.equal(m.fitScale(m.layoutGraph(["p0"], [], 0.8).positions, 780, 600), m.FIT_MAX);
  // 맞춤 배율이 1 이상이면 점 사이 거리만 늘어나므로 겹치지 않는다(1 미만이면 겹칠 수 있어 확대해서 본다).
  const five = m.layoutGraph(ids(5), [link("p0", "p1", 0.83)], 0.8).positions;
  assert.ok(m.fitScale(five, 712, 638) >= 1);
  assertNoOverlap(boxes(m, five, m.fitScale(five, 712, 638), 712, 638));
});

test("원점은 어떤 배율에서도 영역 가운데에 그려지고, 다른 점은 배율만큼 가운데에서 멀어진다", async () => {
  const m = await layoutModule();
  for (const s of [0.5, 1, 2.75]) {
    const o = m.toScreen({ x: 0, y: 0 }, s, 600, 400);
    assert.equal(o.x, 300);
    assert.equal(o.y, 200);
  }
  const a = m.toScreen({ x: 10, y: -20 }, 1, 600, 400), b = m.toScreen({ x: 10, y: -20 }, 3, 600, 400);
  assert.deepEqual([a.x - 300, a.y - 200].map((v) => v * 3), [b.x - 300, b.y - 200]);
});

test("피봇은 그래프 영역 중앙에서 뷰포트 10%만큼 위·왼쪽이고, 화면 밖이나 헤더 아래로 가지 않는다", async () => {
  const m = await layoutModule();
  assert.equal(m.PIVOT_SHIFT, 0.1);
  const area = { left: 680, top: 140, width: 712, height: 638 };
  const p = m.pivotPoint(area, 1440, 900, 68);
  assert.ok(Math.abs(p.x - (680 + 356 - 144)) < 1e-9 && Math.abs(p.y - (140 + 319 - 90)) < 1e-9, JSON.stringify(p));
  const clamped = m.pivotPoint({ left: -500, top: 0, width: 100, height: 40 }, 390, 844, 102);
  assert.equal(clamped.x, 0);
  assert.equal(clamped.y, 102, "헤더 아래(가려지는 곳)로 가지 않는다");
  const low = m.pivotPoint({ left: 2000, top: 2000, width: 100, height: 100 }, 390, 844, 102);
  assert.deepEqual([low.x, low.y], [390, 844]);
});

test("휠로 확대·축소하고 배율은 0.5~3배에 갇힌다, 트랙패드 핀치의 작은 값도 반영한다", async () => {
  const m = await layoutModule();
  assert.equal(m.ZOOM_MIN, 0.5);
  assert.equal(m.ZOOM_MAX, 3);
  assert.ok(m.zoomBy(1, -100) > 1, "위로 굴리면 확대");
  assert.ok(m.zoomBy(1, 100) < 1, "아래로 굴리면 축소");
  assert.ok(m.zoomBy(1, -3, true) > m.zoomBy(1, -3), "핀치(ctrlKey)는 작은 값도 크게 반영");
  let z = 1;
  for (let i = 0; i < 100; i++) z = m.zoomBy(z, -500);
  assert.equal(z, 3);
  for (let i = 0; i < 100; i++) z = m.zoomBy(z, 500);
  assert.equal(z, 0.5);
  assert.equal(m.zoomBy(1, 0), 1);
});

test("목록에 없는 글을 가리키는 연결은 무시한다", async () => {
  const m = await layoutModule();
  assert.ok(same(m.layoutGraph(ids(3), [link("p0", "ghost", 0.95)], 0.8).positions, m.layoutGraph(ids(3), [], 0.8).positions));
});
