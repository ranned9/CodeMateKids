/** 相似题交互：做完才可点、画布走草稿保留、每次换一处、切走保留、返回原题恢复。 */
import assert from "node:assert/strict";
import path from "node:path";
import { pathToFileURL } from "node:url";
import { fileURLToPath } from "node:url";

class FakeElement {
  constructor(tagName = "button") {
    this.tagName = tagName;
    this.children = [];
    this.attributes = {};
    this.dataset = {};
    this.listeners = new Map();
    this.disabled = false;
    this._textContent = "";
  }
  set textContent(value) {
    this._textContent = String(value ?? "");
  }
  get textContent() {
    return this._textContent;
  }
  appendChild(child) {
    this.children.push(child);
    return child;
  }
  setAttribute(name, value) {
    this.attributes[name] = String(value);
  }
  addEventListener(name, handler) {
    this.listeners.set(name, handler);
  }
  click() {
    return this.listeners.get("click")?.();
  }
}

const storage = new Map();
globalThis.window = {
  localStorage: {
    getItem: (key) => (storage.has(key) ? storage.get(key) : null),
    setItem: (key, value) => storage.set(key, String(value)),
    removeItem: (key) => storage.delete(key),
  },
};
globalThis.document = { createElement: (tagName) => new FakeElement(tagName) };
const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const asUrl = (relative) => pathToFileURL(path.join(root, relative)).href;
const { createPracticeWorkflow } = await import(asUrl("frontend/js/workflows/practice.js"));
const { renderTaskTabs } = await import(asUrl("frontend/js/views/taskTabs.js"));

const courseTask = (taskId, title) => ({ taskId, title, type: "variant", enterable: true, teaching: {} });
const state = {
  course: { tasks: [] },
  tasks: new Map([
    ["main", courseTask("main", "让角色走四步")],
    ["square", courseTask("square", "让海龟画正方形")],
    ["branch", courseTask("branch", "走到路口再转弯")],
  ]),
  activeTaskId: "branch",
  studentId: null,
  root: null,
  lastResult: null,
  lastResultOwnership: null,
};

const calls = [];
let serial = 0;
const api = {
  createPractice: async (payload) => {
    calls.push(payload);
    return { practiceId: `practice-${++serial}` };
  },
  openPractice: async (practiceId) => ({
    practiceId,
    sourceTaskId: "branch",
    task: {
      taskId: practiceId,
      title: "走 3 步再转弯",
      objective: "先直走 3 步到路口，再用「如果」判断。",
      type: "variant",
      enterable: true,
      initialProgram: { courseRef: { courseId: "demo-loop", version: 1, taskId: practiceId } },
      teaching: { badge: "相似题" },
      practice: { sourceTaskId: "branch", difficulty: 2, family: "crossroad_turn" },
    },
  }),
};

const applied = [];
let practice = null;
// 与 main.js 的 applyTask 一致：打开某道正式题时，占着它的相似题作废。
const applyTask = (taskId) => {
  practice?.releaseFor(taskId);
  state.activeTaskId = taskId;
  applied.push(taskId);
  return true;
};
const switchTask = async (taskId) => {
  if (taskId === state.activeTaskId) return false;
  applyTask(taskId);
  return true;
};

const toasts = [];
const button = new FakeElement("button");
button.disabled = true;

practice = createPracticeWorkflow({
  state,
  api,
  applyTask,
  switchTask,
  renderAll: () => {},
  toast: (message) => toasts.push(message),
  button,
  composer: null,
  document: globalThis.document,
});
practice.bind();

const renderTabs = () => {
  const container = new FakeElement("div");
  renderTaskTabs(container, state, { onSelectTask: (taskId) => switchTask(taskId) });
  return container;
};
const markSolved = () => {
  state.lastResult = { status: "completed", success: true };
  state.lastResultOwnership = "current";
  practice.sync();
};
const draftKey = (taskId) => `cmk.classroom.v1:${JSON.stringify(["guest", "demo-loop", 1, taskId])}`;

assert.equal(button.disabled, true, "还没做完时按钮不可点");
assert.equal(button.textContent, "出一道相似题");
assert.match(button.title, /做完/);

markSolved();
assert.equal(button.disabled, false, "做完后按钮可点");
assert.match(button.title, /相似/);

// 出题请求只带来源题与难度：画布不参与出题
state.root = { blockId: "b-start", kind: "event.start", inputs: {}, next: null };
await practice.create();
assert.deepEqual(calls.at(-1), { taskId: "branch", difficulty: null }, "出题只传来源题");
assert.equal(storage.get(draftKey("practice-1")), JSON.stringify(state.root), "画布存成新题的草稿");
assert.equal(applied.at(-1), "practice-1");
assert.equal(state.tasks.size, 4, "相似题占用原题目位");
let tabs = renderTabs();
assert.equal(tabs.children.length, 3, "标签数量不变");
assert.equal(tabs.children[2].textContent, "走 3 步再转弯");

// 在相似题上继续出题：服务端按来源题记住整条链，新题与每一道都不同
markSolved();
await practice.create();
assert.deepEqual(calls.at(-1), { taskId: "practice-1", difficulty: 2 }, "从相似题继续出题用它的难度");
assert.equal(state.tasks.has("practice-2"), true);
assert.equal(state.tasks.has("practice-1"), false, "新题替换上一道，不累积");
assert.equal(state.tasks.size, 4);

// 切到别的题：相似题保留，标签位仍被它占着
await switchTask("main");
state.lastResult = null;
state.lastResultOwnership = null;
practice.sync();
assert.equal(state.tasks.has("practice-2"), true, "切到别的题不丢相似题");
tabs = renderTabs();
assert.equal(tabs.children.length, 3);
assert.equal(tabs.children[2].textContent, "走 3 步再转弯", "切走后相似题仍占标签位");
assert.equal(tabs.children[0].attributes["aria-current"], "step");

// 点回相似题：回到同一个工作区
await switchTask("practice-2");
assert.equal(state.activeTaskId, "practice-2");

// 返回原题：相似题消失，标签位恢复
await practice.close("practice-2");
assert.equal(state.activeTaskId, "branch");
assert.equal(state.tasks.has("practice-2"), false);
tabs = renderTabs();
assert.equal(tabs.children.length, 3);
assert.equal(tabs.children[2].textContent, "走到路口再转弯");

// 同一道题做对过就保持可点
state.lastResult = null;
state.lastResultOwnership = null;
practice.sync();
assert.equal(button.disabled, false, "同一道题做对过就保持可点");

// 再出一道，然后直接打开原题：相似题同样作废
await practice.create();
assert.equal(state.tasks.has("practice-3"), true);
assert.equal(JSON.parse(storage.get("cmk.practice.v1:guest")).practiceId, "practice-3");
await switchTask("branch");
assert.equal(state.tasks.has("practice-3"), false, "直接打开原题等同于结束相似题");
assert.equal(storage.has("cmk.practice.v1:guest"), false, "直接打开原题后不再记着相似题");

// 刷新页面：留着的相似题要自动接回来，直到按下「返回原题」
const apiOpen = api.openPractice;
api.openPractice = async (practiceId) => {
  if (practiceId === "practice-expired") throw new Error("expired");
  return apiOpen(practiceId);
};
await practice.create();
assert.equal(state.tasks.has("practice-4"), true);
assert.equal(JSON.parse(storage.get("cmk.practice.v1:guest")).practiceId, "practice-4");
state.tasks.delete("practice-4"); // 模拟刷新：内存里的题目没了，localStorage 里还留着
assert.equal(await practice.restore(), "practice-4", "刷新后把相似题接回来");
assert.equal(state.tasks.get("practice-4").practice.sourceTaskId, "branch");

// 服务端已经过期：安静地当作没有，并把记录清掉
state.tasks.delete("practice-4");
storage.set("cmk.practice.v1:guest", JSON.stringify({ practiceId: "practice-expired", sourceTaskId: "branch" }));
assert.equal(await practice.restore(), null);
assert.equal(storage.has("cmk.practice.v1:guest"), false, "打不开的相似题不再记着");

// 返回原题：记录清空，再刷新也不会回来
await switchTask("branch");
await practice.create();
assert.equal(state.tasks.has("practice-5"), true);
await practice.close("practice-5");
assert.equal(storage.has("cmk.practice.v1:guest"), false);
assert.equal(await practice.restore(), null);

console.log("JS-PRACTICE-FLOW-CHECK PASSED");
