const test = require("node:test");
const assert = require("node:assert/strict");
const { setup, byName, byClass, all, ok, tick } = require("./helpers/fake-dom.cjs");

const button = (root, label) => all(root, n => n.tag === "button" && n.textContent === label)[0];

async function page(hash = "#/new") {
  const env = await setup(hash);
  if (hash.includes("/edit")) {
    env.pending[0].resolve(ok({ id: "a".repeat(24), title: "원제", body: "기존 본문", tags: ["C,C++"] }));
    await tick();
  }
  return env;
}

const suggestion = { title: "TCP 연결", tags: ["네트워크", "새태그"], existing_tags: ["네트워크", "C,C++"],
  issues: [{ excerpt: "기존 본문", reason: "용어를 확인하세요", suggestion: "수정 권고" }] };

test("AI 요청은 현재 초안을 보내고, 제안은 확인 전에는 입력을 바꾸지 않는다", async () => {
  const env = await page("#/posts/" + "a".repeat(24) + "/edit");
  const title = byName(env.root, "title"), body = byName(env.root, "body");
  const done = button(env.root, "AI 제안 받기").listeners.click();
  assert.equal(env.pending[1].url, "/api/editor/suggest");
  assert.deepEqual(JSON.parse(env.pending[1].opts.body), { title: "원제", body: "기존 본문", post_id: "a".repeat(24) });
  env.pending[1].resolve(ok(suggestion));
  await done;
  assert.equal(title.value, "원제");
  assert.equal(body.value, "기존 본문");
  assert.equal(byName(env.root, "tags").value, "C,C++");
  assert.ok(button(env.root, "제목 적용"));
  const panel = byClass(env.root, "editor-suggestions")[0];
  assert.match(panel.textContent, /현재 제목: 원제/);
  assert.match(panel.textContent, /제안 제목: TCP 연결/);
  assert.match(panel.textContent, /현재 태그: C,C\+\+/);
  assert.match(panel.textContent, /용어를 확인하세요/);
  assert.match(panel.textContent, /새 태그/);
});

test("추천 태그 선택 목록에는 AI가 추천한 태그만 보인다", async () => {
  const env = await page("#/posts/" + "a".repeat(24) + "/edit");
  const done = button(env.root, "AI 제안 받기").listeners.click();
  env.pending[1].resolve(ok({ ...suggestion, existing_tags: ["네트워크", "C,C++", "Python"] }));
  await done;
  const panel = byClass(env.root, "editor-suggestions")[0];
  assert.deepEqual(byClass(panel, "suggested-tag").map(n => n.textContent), ["네트워크", "새태그"]);
  assert.match(panel.textContent, /현재 태그: C,C\+\+/);
  assert.doesNotMatch(panel.textContent, /Python/);
  assert.match(panel.textContent, /기존 태그/);
  assert.match(panel.textContent, /새 태그/);
});

test("글 작성 화면에 태그 최대 3개를 안내한다", async () => {
  const env = await page();
  assert.ok(all(env.root, n => n.tag === "label" && n.htmlFor === "p-tags"
    && /최대 3개/.test(n.textContent)).length === 1);
  const rail = byClass(env.root, "editor-rail")[0];
  assert.ok(rail);
  assert.equal(rail.children[0], byClass(rail, "side-rail-scroll")[0]);
  assert.ok(button(rail, "AI 제안 받기"));
  assert.ok(byClass(rail, "editor-suggestions")[0]);
  assert.equal(byClass(all(env.root, n => n.tag === "form")[0], "editor-suggestions").length, 0);
});

test("제목만 적용하거나 태그를 선택할 수 있고 원문은 사람이 수정한다", async () => {
  const env = await page("#/posts/" + "a".repeat(24) + "/edit");
  const done = button(env.root, "AI 제안 받기").listeners.click();
  env.pending[1].resolve(ok(suggestion)); await done;
  button(env.root, "제목 적용").listeners.click();
  const tags = byClass(env.root, "suggested-tag");
  assert.equal(tags.length, 2);
  tags[0].listeners.click();
  tags[1].listeners.click();
  tags[1].listeners.click(); // 선택 취소 가능
  byName(env.root, "body").value = "내가 고친 본문";
  const form = all(env.root, n => n.tag === "form")[0];
  form.listeners.submit({ preventDefault() {} });
  assert.deepEqual(JSON.parse(env.pending[2].opts.body),
    { title: "TCP 연결", body: "내가 고친 본문", tags: ["C,C++", "네트워크"] });
});

test("AI 실패와 요청 중 초안 변경은 기존 작성 내용을 보존한다", async () => {
  const env = await page();
  byName(env.root, "body").value = "첫 본문";
  const ai = button(env.root, "AI 제안 받기");
  const first = ai.listeners.click();
  assert.equal(ai.disabled, true);
  env.pending[0].resolve(ok({ error: { message: "AI 일시 실패" } }, 503));
  await first;
  assert.equal(ai.disabled, false);
  assert.match(byClass(env.root, "editor-ai-status")[0].textContent, /AI 일시 실패/);
  const second = ai.listeners.click();
  byName(env.root, "body").value = "바뀐 본문";
  env.pending[1].resolve(ok({ ...suggestion, issues: [] }));
  await second;
  assert.equal(byClass(env.root, "editor-suggestions")[0].children.length, 0);
  assert.equal(byName(env.root, "body").value, "바뀐 본문");
});

test("수정 추천은 기존 note 참고 수를 알리되 본문을 자동 변경하지 않는다", async () => {
  const env = await page("#/posts/" + "a".repeat(24) + "/edit");
  const done = button(env.root, "AI 제안 받기").listeners.click();
  env.pending[1].resolve(ok({ ...suggestion, comment_count: 2 }));
  await done;
  assert.match(byClass(env.root, "editor-suggestions")[0].textContent, /note 2개를 참고/);
  assert.equal(byName(env.root, "body").value, "기존 본문");
});
