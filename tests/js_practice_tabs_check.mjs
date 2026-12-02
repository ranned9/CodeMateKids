/** 相似题顶替标签位：标签数量不变，切到别的题仍保留，返回原题后恢复。 */
import assert from "node:assert/strict";
import path from "node:path";
import { pathToFileURL } from "node:url";
import { fileURLToPath } from "node:url";

class FakeElement {
  constructor(tagName = "button") {
    this.tagName = tagName;
    this.children = [];
    this.className = "";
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
}

globalThis.document = { createElement: (tagName) => new FakeElement(tagName) };
const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const asUrl = (relative) => pathToFileURL(path.join(root, relative)).href;
const { renderTaskTabs, practiceSlot } = await import(asUrl("frontend/js/views/taskTabs.js"));

const courseTask = (taskId, title) => ({ taskId, title, type: "variant", enterable: true, teaching: {} });
const practiceTask = {
  taskId: "practice-1",
  title: "走 3 步再转弯",
  type: "variant",
  enterable: true,
  teaching: { badge: "相似题" },
  practice: { sourceTaskId: "branch", difficulty: 2 },
};
const state = {
  course: { tasks: [] },
  tasks: new Map([
    ["main", courseTask("main", "让角色走四步")],
    ["square", courseTask("square", "让海龟画正方形")],
    ["branch", courseTask("branch", "走到路口再转弯")],
  ]),
  activeTaskId: "branch",
};

const render = () => {
  const container = new FakeElement("div");
  renderTaskTabs(container, state, { onSelectTask: () => {} });
  return container;
};

let tabs = render();
assert.equal(tabs.children.length, 3, "正式任务三个标签");
assert.equal(tabs.children[2].textContent, "走到路口再转弯");
assert.equal(tabs.children[2].dataset.practice, undefined);

state.tasks.set("practice-1", practiceTask);
state.activeTaskId = "practice-1";
assert.deepEqual(practiceSlot(state), { sourceId: "branch", practiceId: "practice-1" }, "相似题占用来源题的标签位");
tabs = render();
assert.equal(tabs.children.length, 3, "相似题不新增标签");
assert.equal(tabs.children[2].textContent, "走 3 步再转弯");
assert.equal(tabs.children[2].dataset.practice, "true");
assert.equal(tabs.children[2].attributes["aria-current"], "step", "相似题标签保持高亮");
assert.match(tabs.children[2].title, /相似题/);

// 切到别的题：相似题仍然占着标签位，只是不高亮
state.activeTaskId = "main";
tabs = render();
assert.equal(tabs.children.length, 3);
assert.equal(tabs.children[2].textContent, "走 3 步再转弯", "切到别的题后相似题仍然保留");
assert.equal(tabs.children[2].dataset.practice, "true");
assert.equal(tabs.children[2].attributes["aria-current"], undefined, "不在相似题上时不高亮");
assert.equal(tabs.children[0].attributes["aria-current"], "step");

// 返回原题：标签位恢复
state.tasks.delete("practice-1");
state.activeTaskId = "branch";
tabs = render();
assert.equal(tabs.children.length, 3);
assert.equal(tabs.children[2].textContent, "走到路口再转弯", "返回原题后标签位恢复");
assert.equal(tabs.children[2].dataset.practice, undefined);
assert.equal(practiceSlot(state), null);

console.log("JS-PRACTICE-TABS-CHECK PASSED");
