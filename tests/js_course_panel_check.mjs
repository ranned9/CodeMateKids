/** 课程区：学习目标默认直显、顺序一致，空态与非法条目不渲染空区块。 */
import assert from "node:assert/strict";
import path from "node:path";
import { pathToFileURL } from "node:url";
import { fileURLToPath } from "node:url";

class FakeElement {
  constructor(tagName = "div") {
    this.tagName = tagName;
    this.children = [];
    this.className = "";
    this.attributes = {};
    this._textContent = "";
  }
  set textContent(value) {
    this._textContent = String(value ?? "");
    if (value === "") this.children.length = 0;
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
}

globalThis.document = { createElement: (tagName) => new FakeElement(tagName) };
const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const asUrl = (relative) => pathToFileURL(path.join(root, relative)).href;
const { renderCourse } = await import(asUrl("frontend/js/views/course.js"));

const task = {
  taskId: "main",
  type: "main",
  title: "让角色走四步",
  objective: "让角色累计走 4 步。",
  teaching: {},
  successCriteria: [{ description: "角色累计走 4 步" }],
  enterable: true,
};
const makeState = (learningObjectives) => ({
  course: { course: { learningObjectives } },
  tasks: new Map([["main", task]]),
  activeTaskId: "main",
  mainCompletedHint: false,
});
const render = (state) => {
  const container = new FakeElement();
  renderCourse(container, state, {});
  return container;
};
const objectiveBlock = (container) => container.children.find((child) => child.className === "learning-objectives") || null;

const full = render(makeState(["识别重复规律", "用循环表达重复动作"]));
assert.equal(full.children[0].className, "task-card active", "当前任务卡必须保留");
assert.equal(full.children[0].children[0].children[0].textContent, "让角色走四步");
assert.equal(full.children[0].children[0].children[0].children[0].textContent, "初始任务", "入口任务的标签叫「初始任务」");
const fullBlock = objectiveBlock(full);
assert.ok(fullBlock, "学习目标必须默认直显");
assert.equal(full.children[1], fullBlock, "学习目标应紧跟在当前任务卡之后");
assert.equal(fullBlock.children[0].tagName, "h4");
assert.equal(fullBlock.children[0].textContent, "学习目标");
assert.equal(fullBlock.children[1].className, "objective-list");
assert.deepEqual(fullBlock.children[1].children.map((item) => item.textContent), ["识别重复规律", "用循环表达重复动作"]);

assert.equal(objectiveBlock(render(makeState([]))), null, "空学习目标不得渲染空标题与空列表");
assert.equal(objectiveBlock(render({ course: { course: {} }, tasks: new Map([["main", task]]), activeTaskId: "main", mainCompletedHint: false })), null);

// 完成标准全部摊开写：四条就直接列四条，不折叠成「还有别的完成标准」。
const flatText = (node) => [node.textContent, ...(node.children || []).map(flatText)].join(" ");
const manyCriteria = {
  ...task,
  successCriteria: [
    { description: "海龟向右走到第 4 格" },
    { description: "海龟在上边第 1 格" },
    { description: "海龟最后朝右" },
    { description: "海龟一共向前走了 5 次" },
  ],
};
const manyCard = render({
  course: { course: { learningObjectives: [] } },
  tasks: new Map([["many", { ...manyCriteria, taskId: "many" }]]),
  activeTaskId: "many",
  mainCompletedHint: false,
}).children[0];
const criteriaBlock = manyCard.children.find((child) => child.className === "task-criterion");
assert.ok(criteriaBlock, "完成标准区块必须在");
assert.equal(criteriaBlock.children[0].textContent, "完成标准：");
assert.deepEqual(
  criteriaBlock.children[1].children.map((item) => item.textContent),
  ["海龟向右走到第 4 格", "海龟在上边第 1 格", "海龟最后朝右", "海龟一共向前走了 5 次"],
);
assert.doesNotMatch(flatText(manyCard), /还有别的完成标准/);

const invalid = render(makeState(["有效目标", "", 42, null, "  ", "第二条目标"]));
assert.deepEqual(objectiveBlock(invalid).children[1].children.map((item) => item.textContent), ["有效目标", "第二条目标"]);

// 相似题是做对之后才出的，不能再提示「初始任务还没完成」
const cardText = (node) => [node.textContent, ...(node.children || []).map(cardText)].join(" ");
const practiceTask = {
  ...task,
  taskId: "practice-1",
  type: "variant",
  title: "走 3 步再转弯",
  teaching: { badge: "相似题" },
  practice: { sourceTaskId: "main", difficulty: 2 },
};
const practiceCard = render({
  course: { course: { learningObjectives: [] } },
  tasks: new Map([["practice-1", practiceTask]]),
  activeTaskId: "practice-1",
  mainCompletedHint: false,
}).children[0];
assert.doesNotMatch(cardText(practiceCard), /初始任务还没完成/);
assert.equal(practiceCard.children[0].children[0].textContent, "走 3 步再转弯");

const variantCard = render({
  course: { course: { learningObjectives: [] } },
  tasks: new Map([["variant", { ...task, taskId: "variant", type: "variant" }]]),
  activeTaskId: "variant",
  mainCompletedHint: false,
}).children[0];
assert.match(cardText(variantCard), /初始任务还没完成/, "正式变式任务仍保留该提示");

console.log("JS-COURSE-PANEL-CHECK PASSED");