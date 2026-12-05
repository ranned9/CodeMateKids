/** 刷新后接回上次运行：快照只认「同一题 + 同一内容版本 + 同一积木指纹」。 */
import assert from "node:assert/strict";
import { pathToFileURL } from "node:url";
import path from "node:path";
import { fileURLToPath } from "node:url";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const module_ = await import(pathToFileURL(path.join(root, "frontend/js/core/lastRun.js")).href);
const {
  LAST_RUN_KEY,
  LAST_RUN_VERSION,
  clearLastRun,
  createLastRunSnapshot,
  matchesLastRun,
  readLastRun,
  saveLastRun,
} = module_;

function memoryStorage() {
  const items = new Map();
  return {
    getItem: (key) => items.get(key) ?? null,
    setItem: (key, value) => items.set(key, String(value)),
    removeItem: (key) => items.delete(key),
    has: (key) => items.has(key),
  };
}

const result = {
  requestId: "run-abc123",
  status: "completed",
  success: true,
  objects: [{ id: "stage", x: 3, y: 2, heading: 90, moves: 5 }],
  learning: { replay: { actions: [{ blockId: "b-turn", kind: "motion.turn_left", degrees: 90 }], hasMore: false } },
};
const snapshot = createLastRunSnapshot({
  taskId: "branch-crossroad",
  contentVersion: "1.9.0",
  workspaceId: "ws-abc",
  requestId: "run-abc123",
  fingerprint: "[[1,2]]",
  result,
});

assert.equal(snapshot.version, LAST_RUN_VERSION);
assert.equal(snapshot.contentVersion, "1.9.0");
assert.equal(typeof snapshot.savedAt, "string");

const storage = memoryStorage();
assert.equal(saveLastRun(snapshot, storage), true);
assert.equal(storage.has(LAST_RUN_KEY), true);
assert.deepEqual(readLastRun(storage), snapshot);

// 三项归属全对上才接回。
assert.equal(matchesLastRun(snapshot, {
  taskId: "branch-crossroad", contentVersion: "1.9.0", fingerprint: "[[1,2]]",
}), true);
assert.equal(matchesLastRun(snapshot, {
  taskId: "main", contentVersion: "1.9.0", fingerprint: "[[1,2]]",
}), false, "换题就不接回");
assert.equal(matchesLastRun(snapshot, {
  taskId: "branch-crossroad", contentVersion: "2.0.0", fingerprint: "[[1,2]]",
}), false, "内容版本变了就不接回");
assert.equal(matchesLastRun(snapshot, {
  taskId: "branch-crossroad", contentVersion: "1.9.0", fingerprint: "[[1,3]]",
}), false, "积木改了就不接回");

// 畸形快照一律不接回。
assert.equal(matchesLastRun(null, { taskId: "a", contentVersion: null, fingerprint: "x" }), false);
assert.equal(matchesLastRun({ ...snapshot, version: 99 }, {
  taskId: "branch-crossroad", contentVersion: "1.9.0", fingerprint: "[[1,2]]",
}), false);
assert.equal(matchesLastRun({ ...snapshot, result: null }, {
  taskId: "branch-crossroad", contentVersion: "1.9.0", fingerprint: "[[1,2]]",
}), false);
assert.equal(matchesLastRun({ ...snapshot, result: { status: 3 } }, {
  taskId: "branch-crossroad", contentVersion: "1.9.0", fingerprint: "[[1,2]]",
}), false, "status 不是字符串就不接回");
assert.equal(matchesLastRun({ ...snapshot, requestId: "" }, {
  taskId: "branch-crossroad", contentVersion: "1.9.0", fingerprint: "[[1,2]]",
}), false, "没有运行标识就不接回");

const broken = memoryStorage();
broken.setItem(LAST_RUN_KEY, "{not json");
assert.equal(readLastRun(broken), null, "坏 JSON 当没有");

const wrongShape = memoryStorage();
wrongShape.setItem(LAST_RUN_KEY, JSON.stringify({ version: LAST_RUN_VERSION, taskId: "main" }));
assert.equal(readLastRun(wrongShape), null);

// 配额满或隐私模式：存不下就静默放弃，不抛错。
const full = memoryStorage();
full.setItem = () => { throw new Error("QuotaExceededError"); };
assert.equal(saveLastRun(snapshot, full), false);
assert.equal(readLastRun(full), null);

// 空快照不写。
assert.equal(saveLastRun(createLastRunSnapshot({ taskId: "", requestId: "", fingerprint: "", result: null }), storage), false);

assert.equal(clearLastRun(storage), true);
assert.equal(readLastRun(storage), null);
assert.equal(clearLastRun({ removeItem() { throw new Error("nope"); } }), false);

// 结果卡上的回放入口：接回来的运行要能直接分步看，不必先问一句海龟老师。
function fakeElement() {
  return {
    children: [],
    className: "",
    textContent: "",
    hidden: false,
    disabled: false,
    type: "",
    dataset: {},
    listeners: new Map(),
    get childElementCount() {
      return this.children.length;
    },
    appendChild(child) {
      this.children.push(child);
      return child;
    },
    addEventListener(name, handler) {
      this.listeners.set(name, handler);
    },
    click() {
      this.listeners.get("click")?.();
    },
    setAttribute() {},
    focus() {},
    remove() {},
  };
}

globalThis.document = {
  createElement: () => fakeElement(),
  activeElement: null,
};

const { renderResult } = await import(pathToFileURL(path.join(root, "frontend/js/views/result.js")).href);

function* walk(node) {
  yield node;
  for (const child of node.children || []) {
    yield* walk(child);
  }
}

const frames = [];
const container = fakeElement();
const details = fakeElement();
renderResult(container, { lastResult: result, lastResultOwnership: "current" }, {
  title: "路口转弯",
  teaching: { stageGoal: { route: [[0, 0], [3, 0], [3, 2]] } },
}, result, { details, onReplayFrame: (frame) => frames.push(frame) });

function findButton(label) {
  return [...walk(container)].find((node) => node.type === "button" && node.textContent === label) || null;
}

assert.ok(findButton("看看怎么走的"), "有可信轨迹的结果卡要给出回放入口");
const replayControl = [...walk(container)].find((node) => node.className === "tutor-replay");
const replaySteps = replayControl?.children.find((node) => node.className === "tutor-replay-steps");
assert.equal(replaySteps?.hidden, true, "回放控件默认收起");
findButton("看看怎么走的").click();
assert.equal(replaySteps.hidden, false);
assert.equal(frames.at(-1)?.index, 0, "打开回放先回到起点");
findButton("下一步").click();
assert.equal(frames.at(-1)?.index, 1);
assert.equal(frames.at(-1)?.action?.blockId, "b-turn");
findButton("结束回放").click();
assert.equal(frames.at(-1), null, "结束回放要把舞台交还给最终结果");

const plain = fakeElement();
renderResult(plain, { lastResult: { ...result, learning: {} }, lastResultOwnership: "current" }, {}, { ...result, learning: {} }, {
  details: fakeElement(),
  onReplayFrame: () => {
    throw new Error("没有轨迹时不该出现回放入口");
  },
});
assert.equal([...walk(plain)].some((node) => node.textContent === "看看怎么走的"), false);

console.log("JS-LAST-RUN CHECK PASSED");
