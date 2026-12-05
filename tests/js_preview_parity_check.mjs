/** 只读代码窗必须与后端编译源码逐字一致：快照由 `scripts/gen_preview_fixture.py` 用真实编译器生成。 */
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { fileURLToPath, pathToFileURL } from "node:url";
import path from "node:path";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const fixture = JSON.parse(readFileSync(path.join(root, "tests/fixtures/preview_parity.json"), "utf8"));
const schema = JSON.parse(readFileSync(path.join(root, "schemas/blocks.v1.json"), "utf8"));
const { previewSource } = await import(pathToFileURL(path.join(root, "frontend/js/views/codePreview.js")).href);

const definitions = new Map(schema.blocks.map((block) => [block.kind, block]));

assert.equal(fixture.version, 1, "快照版本要与 scripts/gen_preview_fixture.py 一致");
assert.ok(Array.isArray(fixture.cases) && fixture.cases.length > 0, "快照里没有案例");

for (const item of fixture.cases) {
  const actual = previewSource(item.workspace, definitions);
  assert.equal(
    actual,
    item.source,
    `${item.name}：代码窗与真正执行的源码不一致。改 codePreview.js 后请重跑 python scripts/gen_preview_fixture.py`,
  );
}

function walk(node, found) {
  let current = node;
  let guard = 0;
  while (current && guard < 500) {
    guard += 1;
    if (typeof current.kind === "string") found.add(current.kind);
    for (const child of current.body || []) walk(child, found);
    for (const value of Object.values(current.inputs || {})) {
      if (value && typeof value === "object") walk(value, found);
    }
    current = current.next;
  }
}

const covered = new Set();
for (const item of fixture.cases) {
  const nodes = Array.isArray(item.workspace) ? item.workspace.map((stack) => stack.root) : [item.workspace];
  for (const node of nodes) walk(node, covered);
}
const runnable = schema.blocks.filter((block) => block.runnable);
const missing = runnable.map((block) => block.kind).filter((kind) => !covered.has(kind));
assert.deepEqual(missing, [], `这些可运行积木还没有对照案例，补进 scripts/gen_preview_fixture.py：${missing.join("、")}`);

console.log(`PREVIEW-PARITY CHECK PASSED（${fixture.cases.length} 例，覆盖 ${runnable.length} 种可运行积木）`);
