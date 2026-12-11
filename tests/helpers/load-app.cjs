// 실제 board/static/js ES 모듈을 테스트용 가짜 브라우저 전역(globals)으로 매번 새로 불러온다.
// 모듈 상태(화면 번호, Mermaid 로드 여부)가 테스트끼리 섞이지 않는다. node --experimental-vm-modules 필요.
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const JS_DIR = path.join(__dirname, "../../board/static/js");

async function loadApp(globals) {
  const context = vm.createContext(globals);
  const modules = new Map();
  const load = (file) => {
    if (!modules.has(file)) {
      modules.set(file, new vm.SourceTextModule(fs.readFileSync(file, "utf8"), { context, identifier: file }));
    }
    return modules.get(file);
  };
  const main = load(path.join(JS_DIR, "main.js"));
  await main.link((specifier, referrer) => load(path.resolve(path.dirname(referrer.identifier), specifier)));
  await main.evaluate(); // 첫 route() 실행
  return { context, module: (name) => modules.get(path.join(JS_DIR, name)).namespace };
}

module.exports = { loadApp };
