/** 通过应用入口验证保存、课程更新和重复次数编辑。 */
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { setImmediate } from "node:timers/promises";
import { API } from "../frontend/js/api.js";
import { createBlock } from "../frontend/js/editor/model.js";
import { readClassroomDraft } from "../frontend/js/workflows/classroom-drafts.js";
import { createLastRunSnapshot, saveLastRun } from "../frontend/js/core/lastRun.js";
import { programFingerprint } from "../frontend/js/ux/runContext.js";

const noOp = () => {};
const canvasContext = new Proxy({ measureText: (text) => ({ width: text.length * 10 }) }, {
  get: (target, key) => target[key] ?? noOp,
});

class ElementStub {
  constructor() {
    this.children = [];
    this.listeners = new Map();
    this.dataset = {};
    this.style = { setProperty(name, value) { this[name] = value; } };
    this.disabled = false;
    this._textContent = "";
  }
  set textContent(value) {
    this._textContent = String(value ?? "");
    if (value === "") this.children.length = 0;
  }
  get textContent() {
    return this._textContent;
  }
  get firstChild() {
    return this.children[0];
  }
  get childElementCount() {
    return this.children.length;
  }
  set innerHTML(value) {
    if (value === "") this.children.length = 0;
  }
  appendChild(child) {
    this.children.push(child);
    return child;
  }
  removeChild(child) {
    this.children.splice(this.children.indexOf(child), 1);
  }
  addEventListener(name, handler) {
    this.listeners.set(name, handler);
  }
  removeEventListener(name) {
    this.listeners.delete(name);
  }
  click() {
    return (this.onclick ?? this.listeners.get("click"))?.();
  }
  contains(node) {
    return this === node || this.children.some((child) => child.contains(node));
  }
  querySelector(selector) {
    const blockId = /^\[data-block-id="(.+)"\]$/.exec(selector)?.[1];
    if (!blockId) return null;
    if (this.dataset.blockId === blockId) return this;
    return this.children.map((child) => child.querySelector(selector)).find(Boolean) || null;
  }
  focus() {
    document.activeElement = this;
    this.listeners.get("focus")?.();
  }
  showModal() {
    assert.equal(Boolean(this.open), false);
    this.open = true;
  }
  closeWith(value) {
    assert.equal(this.open, true);
    this.open = false;
    this.returnValue = value;
    this.listeners.get("close")();
  }
  setAttribute() {}
  remove() {}
  closest() { return null; }
  getContext() {
    return canvasContext;
  }
  getBoundingClientRect() {
    return { left: 0, top: 0, width: 720, height: 460 };
  }
}

const elements = new Map();
function element(id) {
  if (!elements.has(id)) {
    elements.set(id, new ElementStub());
  }
  return elements.get(id);
}
element("block-canvas").parentElement = new ElementStub();
globalThis.document = {
  getElementById: element,
  createElement: () => new ElementStub(),
  querySelectorAll: () => [],
  body: new ElementStub(),
  addEventListener: noOp,
};
globalThis.window = {
  setTimeout: noOp,
  clearTimeout: noOp,
  addEventListener: noOp,
  removeEventListener: noOp,
};

const schema = JSON.parse(readFileSync(new URL("../schemas/blocks.v1.json", import.meta.url), "utf8"));
const fixture = JSON.parse(readFileSync(new URL("../content/demo-loop/course.json", import.meta.url), "utf8"));
const initialVersion = fixture.contentVersion;
const newVersion = `${initialVersion.split(".").slice(0, 2).join(".")}.${Number(initialVersion.split(".")[2]) + 1}`;
let course = {
  course: { title: fixture.title, learningObjectives: fixture.learningObjectives },
  contentVersion: initialVersion,
  tasks: fixture.tasks.map((task) => ({ ...task, enterable: true })),
};
let startup = { status: "degraded", tutorMode: "mock", contentVersion: initialVersion };
let courseRequests = 0;
let courseUnavailable = false;
const saves = [];
API.schema = async () => schema;
API.startup = API.startupRefresh = async () => startup;
API.course = async () => {
  courseRequests += 1;
  if (courseUnavailable) {
    throw new Error("course unavailable");
  }
  return course;
};
API.saveProject = (program) => new Promise((resolve) => {
  saves.push({ program, resolve: () => resolve({ fileText: JSON.stringify(program) }) });
});

await import("../frontend/js/main.js");
await setImmediate();
const { __cmkState: state, __cmkEditor: editor } = window;
assert.equal(state.contentVersion, initialVersion);
assert.equal(state.root, null);
assert.equal(element("canvas-empty").hidden, false);
const toolbox = element("toolbox-list");
const categories = toolbox.children.find((item) => item.className === "toolbox-categories");
assert.deepEqual(categories.children.map((item) => item.dataset.category),
  ["全部", "开始", "动作", "循环", "判断", "分支", "暂不可用"]);
// 「全部」的饼图按每类积木种数分块：开始 1 / 动作 4 / 循环 1 / 判断 2 / 分支 2。
// 「全部」的饼图按每类积木种数分块：开始 1 / 动作 4 / 循环 2 / 判断 4 / 分支 2，共 13 块。
const allChip = categories.children[0];
assert.match(allChip.style["--dot"], /^conic-gradient\(/);
assert.match(allChip.style["--dot"], /#2f7f78 0\.00% 7\.69%/);
assert.match(allChip.style["--dot"], /#496dbe 7\.69% 38\.46%/);
assert.match(allChip.style["--dot"], /#c4782b 38\.46% 53\.85%/);
assert.match(allChip.style["--dot"], /#4f9a5f 53\.85% 84\.62%/, "判断（4 块）占三分之一");
assert.match(allChip.style["--dot"], /#7257a8 84\.62% 100\.00%/);
const judgeChip = categories.children.find((item) => item.dataset.category === "判断");
assert.equal(judgeChip.style["--dot"], "#4f9a5f", "判断有自己的颜色，不再和「暂不可用」同色");
const toolboxItems = toolbox.children.find((item) => item.className === "toolbox-items");
assert.equal(toolbox.children.length, 3);
categories.children.find((item) => item.dataset.category === "暂不可用").click();
assert.deepEqual(toolboxItems.children.map((item) => item.dataset.kind), ["python.class", "python.import"]);
assert.ok(toolboxItems.children.every((item) => !item.listeners.has("pointerdown")));
toolboxItems.children[0].click();
assert.match(element("toast").textContent, /演示课不使用类/);
categories.children.find((item) => item.dataset.category === "全部").click();
assert.deepEqual(toolboxItems.children.map((item) => item.dataset.kind).sort(),
  ["event.start", "control.repeat", "control.repeat_until", "control.if", "control.else", "motion.move", "motion.turn_left", "motion.turn_right", "motion.face", "sense.front_obstacle", "sense.front_clear", "sense.at_label", "sense.not_at_label"].sort());
categories.children.find((item) => item.dataset.category === "动作").click();
assert.deepEqual(toolboxItems.children.map((item) => item.dataset.kind),
  ["motion.move", "motion.turn_left", "motion.turn_right", "motion.face"]);
categories.children.find((item) => item.dataset.category === "全部").click();
const startItem = toolboxItems.children.find((item) => item.dataset.kind === "event.start");
startItem.listeners.get("pointerdown")({
  button: 0, pointerId: 1, clientX: 360, clientY: 230, preventDefault: noOp,
});
assert.deepEqual(editor.dnd.session.grabRatio, { x: 0.5, y: 0.5 });
assert.equal(editor.dnd.session.offset.x, editor.dnd.session.overlayLogical.w / 2);
editor.dnd.onCancel({ pointerId: 1 });
assert.equal(state.root, null);

assert.equal(editor.insertFromToolbox("event.start"), true);
assert.equal(editor.insertFromToolbox("control.repeat"), true);
assert.equal(editor.insertFromToolbox("motion.move"), true);
assert.equal(element("canvas-empty").hidden, true);

const repeatId = state.root.next.blockId;
const edit = (value) => editor.commitFieldValue(repeatId, "times", value);
const times = (root) => root.next.inputs.times;
const save = () => element("save-project").click();

edit("2");
const revision = state.programRevision;
edit("2.5");
assert.equal(times(state.root), 2);
assert.equal(state.programRevision, revision);
assert.match(element("toast").textContent, /整数/);
edit("1");
assert.equal(times(state.root), 1);
edit("100");
assert.equal(times(state.root), 100);
edit("101");
assert.equal(times(state.root), 100);

edit("3");
const firstSave = save();
edit("4");
saves[0].resolve();
assert.equal(await firstSave, false);
assert.equal(times(saves[0].program.root), 3);
assert.equal(times(state.root), 4);
assert.equal(state.dirty, true);

const olderSave = save();
edit("5");
const newerSave = save();
saves[2].resolve();
assert.equal(await newerSave, true);
saves[1].resolve();
await olderSave;
assert.equal(state.dirty, false);

edit("6");
const retry = element("startup-retry");
const dialog = element("confirm-dialog");
startup = { ...startup, status: "ready", contentVersion: newVersion };
course = { ...course, contentVersion: newVersion, course: { title: "更新后的课程" } };
courseUnavailable = true;
await retry.click();
assert.equal(state.contentVersion, initialVersion);
assert.equal(times(state.root), 6);
assert.equal(state.dirty, true);
assert.equal(retry.hidden, false);
assert.equal(retry.disabled, false);

courseUnavailable = false;
const cancelledRefresh = retry.click();
await setImmediate();
assert.equal(dialog.open, true);
const requestsWhilePrompting = courseRequests;
await retry.click();
assert.equal(courseRequests, requestsWhilePrompting);
dialog.closeWith("cancel");
await cancelledRefresh;
assert.equal(state.contentVersion, initialVersion);
assert.equal(times(state.root), 6);
assert.equal(retry.hidden, false);

const refreshAfterSave = retry.click();
await setImmediate();
dialog.closeWith("save");
await setImmediate();
edit("7");
saves[3].resolve();
await refreshAfterSave;
assert.equal(state.contentVersion, initialVersion);
assert.equal(times(state.root), 7);
assert.equal(state.dirty, true);

const successfulRefresh = retry.click();
await setImmediate();
dialog.closeWith("discard");
await successfulRefresh;
assert.equal(state.contentVersion, newVersion);
assert.equal(state.course.course.title, "更新后的课程");
assert.equal(state.dirty, false);
assert.equal(state.root, null);
assert.equal(retry.hidden, true);
assert.equal(retry.disabled, false);

const makeBlock = (kind, id) => createBlock(state.blocksByKind.get(kind), id);
const savedRoot = makeBlock("event.start", "saved-start");
savedRoot.next = makeBlock("control.repeat", "saved-repeat");
savedRoot.next.body = [makeBlock("motion.move", "saved-move")];
savedRoot.next.next = makeBlock("look.say", "saved-say");
const openedProgram = { ...fixture.tasks[1].initialProgram, root: savedRoot };
API.loadProject = async (fileText) => ({ program: JSON.parse(fileText), runnable: true });
const fileInput = element("project-file");
fileInput.value = "transfer-square.json";
fileInput.files = [{ text: async () => JSON.stringify(openedProgram) }];
fileInput.listeners.get("change")();
await setImmediate();
assert.equal(state.activeTaskId, "transfer-square");
assert.deepEqual(state.root, openedProgram.root);
assert.equal(state.dirty, false);
assert.equal(fileInput.value, "");

editor.selectBlock(null);
assert.equal(editor.insertFromToolbox("text.print"), true);
const printId = state.selectedBlockId;
assert.equal(editor.insertFromToolbox("value.calc"), true);
const outerCalcId = state.selectedBlockId;
assert.equal(editor.insertFromToolbox("value.number"), true);
editor.commitFieldValue(state.selectedBlockId, "value", "2");
editor.selectBlock(outerCalcId);
assert.equal(editor.insertFromToolbox("value.calc"), true);
const innerCalcId = state.selectedBlockId;
assert.equal(editor.insertFromToolbox("value.number"), true);
editor.commitFieldValue(state.selectedBlockId, "value", "3");
editor.selectBlock(innerCalcId);
assert.equal(editor.insertFromToolbox("value.number"), true);
const finalNumberId = state.selectedBlockId;
editor.commitFieldValue(finalNumberId, "value", "4");

const outer = state.root.next.next.next.inputs.value;
assert.equal(outer.blockId, outerCalcId);
assert.equal(outer.inputs.left.inputs.value, 2);
assert.equal(outer.inputs.right.inputs.right.inputs.value, 4);
assert.ok(editor.layout.targets.some((target) => target.id === `expr:${printId}.value`));
const finalNode = editor.layout.nodes.find((node) => node.blockId === finalNumberId);
assert.equal(finalNode.parentBlockId, innerCalcId);
assert.match(element("code-preview-text").textContent, /print\(\(2 \+ \(3 \+ 4\)\)\)/);
assert.equal(editor.history.undo(), true);
assert.match(element("code-preview-text").textContent, /print\(\(2 \+ \(3 \+ 1\)\)\)/);
assert.equal(editor.history.redo(), true);
assert.match(element("code-preview-text").textContent, /print\(\(2 \+ \(3 \+ 4\)\)\)/);

const beforeDelete = JSON.stringify(state.root);
const loopId = state.root.next.blockId;
assert.equal(editor.deleteBlock(loopId), true);
assert.equal(state.root.next.kind, "look.say");
assert.equal(state.root.next.next.blockId, printId);
assert.equal(editor.history.undo(), true);
assert.equal(JSON.stringify(state.root), beforeDelete);

const setControl = (control, value) => {
  control.input.value = String(value);
  control.input.listeners.get("change")();
};
const stepControl = (control, key) => control.input.listeners.get("keydown")({ key, preventDefault: noOp });
const repeatControl = editor.fieldControls.get(loopId, "times");
const beforeIncrement = state.root.next.inputs.times;
assert.equal(repeatControl.element.children.length, 1);
stepControl(repeatControl, "ArrowUp");
assert.equal(state.root.next.inputs.times, beforeIncrement + 1);
stepControl(repeatControl, "ArrowDown");
assert.equal(state.root.next.inputs.times, beforeIncrement);

const timesTarget = editor.layout.targets.find((target) => target.id === `expr:${loopId}.times`);
const targetPoint = { x: timesTarget.rect.x + timesTarget.rect.w / 2, y: timesTarget.rect.y + timesTarget.rect.h / 2 };
const numberPreview = editor.dnd.buildPreview(targetPoint, {
  kind: "value.number",
  definition: state.blocksByKind.get("value.number"),
});
assert.equal(numberPreview.target.id, timesTarget.id);
const calculatorPreview = editor.dnd.buildPreview(targetPoint, {
  kind: "value.calc",
  definition: state.blocksByKind.get("value.calc"),
});
assert.equal(calculatorPreview.valid, false);
assert.equal(editor.commitDrop(null, "value.number", numberPreview), true);
const countId = state.selectedBlockId;
assert.equal(state.root.next.inputs.times.blockId, countId);
assert.equal(editor.layout.nodes.find((node) => node.blockId === countId).parentBlockId, loopId);
const countControl = editor.fieldControls.get(countId, "value");
assert.equal(editor.fieldControls.get(loopId, "times"), undefined);
assert.equal(countControl.input.step, "1");
stepControl(countControl, "ArrowUp");
assert.equal(state.root.next.inputs.times.inputs.value, 2);
setControl(countControl, 3);
setControl(countControl, 3.5);
setControl(countControl, 101);
assert.equal(countControl.input.value, "3");
assert.equal(state.root.next.inputs.times.inputs.value, 3);
assert.match(element("code-preview-text").textContent, /range\(3\)/);
assert.equal(editor.commitDrop(countId, "value.number", { valid: true, freePosition: { x: 400, y: 40 } }), true);
assert.equal(state.root[0].root.next.inputs.times, 4);
assert.equal(state.root[1].root.inputs.value, 3);
assert.equal(editor.history.undo(), true);
assert.equal(state.root.next.inputs.times.blockId, countId);
assert.equal(editor.deleteBlock(countId), true);
assert.equal(state.root.next.inputs.times, 4);

const moveId = state.root.next.body[0].blockId;
assert.equal(editor.fieldControls.get(moveId, "steps"), undefined);
assert.equal(editor.layout.targets.some((target) => target.id === `expr:${moveId}.steps`), false);
assert.deepEqual(state.root.next.body[0].inputs, {});
assert.match(element("code-preview-text").textContent, /stage\.move\(1\)/);

editor.selectBlock(moveId);
assert.equal(editor.insertFromToolbox("motion.turn_left"), true);
const turnId = state.selectedBlockId;
const angleControl = editor.fieldControls.get(turnId, "degrees");
assert.equal(angleControl.input.type, "number");
assert.deepEqual(angleControl.preset.children.slice(1).map((option) => Number(option.value)),
  [30, 45, 60, 90, 120, 135, 150, 180]);
assert.match(element("code-preview-text").textContent, /stage\.turn_left\(90\)/);
setControl(angleControl, 181);
assert.equal(angleControl.input.value, "90");
assert.match(element("toast").textContent, /不能大于 180/);
setControl({ input: angleControl.preset }, 45);
assert.equal(angleControl.input.value, "45");
assert.match(element("code-preview-text").textContent, /stage\.turn_left\(45\)/);
setControl(angleControl, -32.5);
assert.equal(angleControl.input.value, "45");
assert.match(element("toast").textContent, /不能小于 0/);
setControl(angleControl, "Infinity");
assert.equal(angleControl.input.value, "45");
setControl(angleControl, 180);
assert.match(element("code-preview-text").textContent, /stage\.turn_left\(180\)/);
setControl(angleControl, 90);
const angleTarget = editor.layout.targets.find((target) => target.id === `expr:${turnId}.degrees`);
const anglePoint = { x: angleTarget.rect.x + angleTarget.rect.w / 2, y: angleTarget.rect.y + angleTarget.rect.h / 2 };
const anglePreview = editor.dnd.buildPreview(anglePoint, {
  kind: "value.number",
  definition: state.blocksByKind.get("value.number"),
});
assert.equal(anglePreview.valid, true);
assert.equal(editor.commitDrop(null, "value.number", anglePreview), true);
const angleId = state.selectedBlockId;
assert.match(element("code-preview-text").textContent, /stage\.turn_left\(1\)/);
editor.commitFieldValue(angleId, "value", "91.5");
assert.match(element("code-preview-text").textContent, /stage\.turn_left\(91\.5\)/);
setControl(editor.fieldControls.get(angleId, "value"), 270);
assert.equal(editor.fieldControls.get(angleId, "value").input.value, "91.5");
assert.match(element("toast").textContent, /不能大于 180/);
assert.equal(editor.deleteBlock(angleId), true);
assert.match(element("code-preview-text").textContent, /stage\.turn_left\(90\)/);

editor.selectBlock(turnId);
assert.equal(editor.insertFromToolbox("motion.face"), true);
const faceId = state.selectedBlockId;
const faceControl = editor.fieldControls.get(faceId, "degrees");
assert.match(element("code-preview-text").textContent, /stage\.face\(0\)/);
assert.deepEqual(faceControl.preset.children.slice(1).map((option) => Number(option.value)),
  [0, 90, 180, 270]);
setControl(faceControl, 361);
assert.equal(faceControl.input.value, "0");
assert.match(element("toast").textContent, /不能大于 360/);
setControl(faceControl, -1);
assert.equal(faceControl.input.value, "0");
assert.match(element("toast").textContent, /不能小于 0/);
setControl({ input: faceControl.preset }, 180);
assert.equal(faceControl.input.value, "180");
assert.match(element("code-preview-text").textContent, /stage\.face\(180\)/);
setControl(faceControl, 360);
assert.match(element("code-preview-text").textContent, /stage\.face\(360\)/);
assert.equal(editor.deleteBlock(faceId), true);
assert.equal(element("code-preview-text").textContent.includes("stage.face"), false);

editor.selectBlock(loopId);
// 判断积木是标准工具，主任务的积木箱里也有。
assert.equal(state.tasks.get("main").allowedBlockKinds.includes("control.if"), true);
assert.equal(state.tasks.get("main").allowedBlockKinds.includes("sense.at_label"), true);

let acceptReset = false;
window.confirm = () => acceptReset;
const rootBeforeReset = state.root;
await element("reset-button").click();
assert.equal(state.root, rootBeforeReset);
acceptReset = true;
await element("reset-button").click();
assert.equal(state.root, null);
assert.equal(element("canvas-empty").hidden, false);

const branchTab = element("task-tabs").children.find((button) => button.title === "路口转弯");
assert.equal(await branchTab.click(), true);
assert.equal(element("stage-path").hidden, false);
element("a11y-mirror").querySelector('[data-block-id="crossroad-move"]').focus();
assert.equal(editor.insertFromToolbox("control.if"), true);
const crossroadIf = state.selectedBlockId;
assert.equal(document.activeElement.dataset.blockId, crossroadIf);
assert.equal(editor.insertFromToolbox("sense.at_label"), true);
const labelCondition = state.selectedBlockId;
assert.equal(editor.insertFromToolbox("motion.turn_left"), true);
assert.match(element("code-preview-text").textContent, /if stage\.at_label\("路口"\):\n        stage\.turn_left\(90\)/);
let crossroadNode = null;
const walkCrossroad = (node) => {
  while (node) {
    if (node.blockId === crossroadIf) crossroadNode = node;
    for (const child of node.body || []) walkCrossroad(child);
    node = node.next;
  }
};
walkCrossroad(state.root);
assert.equal(crossroadNode.inputs.condition.kind, "sense.at_label");
assert.equal(crossroadNode.inputs.condition.inputs.label, "路口");
assert.equal(editor.deleteBlock(labelCondition), true);
assert.match(element("code-preview-text").textContent, /if True/);
await element("reset-button").click();

// 「重复执行直到」是「绕过石头」的核心写法，只读预览必须把它翻成 while，不能当注释吞掉。
assert.equal(editor.insertFromToolbox("event.start"), true);
assert.equal(editor.insertFromToolbox("control.repeat_until"), true);
assert.equal(editor.insertFromToolbox("sense.front_obstacle"), true);
assert.equal(editor.insertFromToolbox("motion.move"), true);
assert.match(element("code-preview-text").textContent,
  /while not stage\.front_obstacle\(\):\n    stage\.move\(1\)/);
assert.equal(element("code-preview-text").textContent.includes("# 重复执行直到"), false);
await element("reset-button").click();
// 条件自带「不」时，预览折回肯定式，不出 while not not ...
assert.equal(editor.insertFromToolbox("event.start"), true);
assert.equal(editor.insertFromToolbox("control.repeat_until"), true);
assert.equal(editor.insertFromToolbox("sense.front_clear"), true);
assert.equal(editor.insertFromToolbox("motion.move"), true);
assert.match(element("code-preview-text").textContent, /while stage\.front_obstacle\(\):/);
assert.equal(element("code-preview-text").textContent.includes("not not"), false);
await element("reset-button").click();

function memoryStorage() {
  const items = new Map();
  return {
    getItem: (key) => items.get(key) ?? null,
    setItem: (key, value) => items.set(key, value),
    removeItem: (key) => items.delete(key),
  };
}

window.localStorage = memoryStorage();
globalThis.sessionStorage = memoryStorage();
state.activeTaskId = "main";
await import("../frontend/js/main.js?classroom-drafts");
await setImmediate();
assert.equal(state.studentId, null, "工作台只服务一个学生，不再有档案身份");

const selectTask = (taskId) => element("task-tabs").children
  .find((button) => button.title === state.tasks.get(taskId).title)?.click();
let currentEditor = window.__cmkEditor;
assert.equal(currentEditor.insertFromToolbox("event.start"), true);
assert.equal(currentEditor.insertFromToolbox("motion.move"), true);
const mainDraft = structuredClone(state.root);
assert.equal(await selectTask("transfer-square"), true);
assert.equal(state.root, null);
assert.equal(await selectTask("main"), true);
assert.deepEqual(state.root, mainDraft, "切回题目时恢复草稿");

assert.equal(await selectTask("transfer-square"), true);
assert.equal(currentEditor.commitDrop(null, "event.start", { valid: true, freePosition: { x: 120, y: 70 } }), true);
assert.equal(currentEditor.insertFromToolbox("motion.move"), true);
const squareDraft = structuredClone(state.root);

globalThis.sessionStorage = memoryStorage();
window.sessionStorage = globalThis.sessionStorage;
const restoredRun = {
  requestId: "run-restored",
  status: "completed",
  success: true,
  stdout: "",
  stderr: "",
  truncated: false,
  durationMs: 120,
  events: [],
  objects: [{ id: "stage", x: 4, y: 0, heading: 0, steps: 4, moves: 4, said: "", blocked: 0 }],
  failures: [],
  teachingNotes: [],
  learning: {
    replay: {
      actions: [{ blockId: "move", kind: "motion.move", steps: 1, x: 1, y: 0, moves: 1, round: 1 }],
      hasMore: false,
      rounds: 1,
    },
  },
};
assert.equal(saveLastRun(createLastRunSnapshot({
  taskId: "transfer-square",
  contentVersion: state.contentVersion,
  workspaceId: "ws-restored",
  requestId: "run-restored",
  fingerprint: programFingerprint(squareDraft),
  result: restoredRun,
}), window.sessionStorage), true);
state.activeTaskId = "main";
state.root = null;
await import("../frontend/js/main.js?classroom-reopened");
await setImmediate();
assert.equal(state.activeTaskId, "transfer-square", "重新打开时回到上次的题目");
assert.deepEqual(state.root, squareDraft, "草稿在重新打开后仍然在");
assert.equal(state.dirty, false);
assert.equal(state.lastResult?.requestId, "run-restored", "刷新后接回上次运行的结果卡");
assert.equal(state.lastResultOwnership, "current");
assert.equal(state.phase, "result");
assert.equal(state.workspaceId, "ws-restored", "续用同一个学习工作区，海龟老师才接得上");
assert.equal(state.learningRunRequestId, "run-restored");
assert.ok(
  [...(function* walk(node) {
    yield node;
    for (const child of node.children || []) yield* walk(child);
  })(element("result-content"))].some((node) => node.textContent === "看看怎么走的"),
  "结果卡上要能直接回放这次运行",
);
currentEditor = window.__cmkEditor;

// 积木改过就不接回：快照的指纹必须与当前画布一致。
window.sessionStorage = memoryStorage();
globalThis.sessionStorage = window.sessionStorage;
saveLastRun(createLastRunSnapshot({
  taskId: "transfer-square",
  contentVersion: state.contentVersion,
  workspaceId: "ws-restored",
  requestId: "run-restored",
  fingerprint: "[[9,9]]",
  result: restoredRun,
}), window.sessionStorage);
state.activeTaskId = "main";
state.root = null;
await import("../frontend/js/main.js?classroom-run-mismatch");
await setImmediate();
assert.equal(state.lastResult, null, "积木变了就不接回上次结果");
assert.equal(state.lastResultOwnership, null);
assert.equal(state.phase, "editing");
currentEditor = window.__cmkEditor;

acceptReset = false;
await element("reset-button").click();
assert.deepEqual(state.root, squareDraft);
acceptReset = true;
await element("reset-button").click();
assert.equal(state.root, null);
assert.equal(readClassroomDraft(null, state.tasks.get("transfer-square")), null);
assert.deepEqual(readClassroomDraft(null, state.tasks.get("main")).root, mainDraft);

const writeDraft = window.localStorage.setItem;
window.localStorage.setItem = () => { throw new Error("storage unavailable"); };
assert.equal(currentEditor.insertFromToolbox("event.start"), true);
assert.equal(state.draftSaveFailed, true, "草稿写不进去时要在状态里体现");
window.localStorage.setItem = writeDraft;

await element("reset-button").click();
assert.equal(await selectTask("branch-crossroad"), true);
assert.equal(currentEditor.insertFromToolbox("event.start"), true);
assert.equal(currentEditor.insertFromToolbox("control.else"), false);
assert.equal(currentEditor.insertFromToolbox("control.if"), true);
const conditionId = state.selectedBlockId;
assert.equal(currentEditor.insertFromToolbox("sense.at_label"), true);
assert.equal(currentEditor.insertFromToolbox("motion.move"), true);
currentEditor.selectBlock(conditionId);
assert.equal(currentEditor.insertFromToolbox("control.else"), true);
assert.equal(currentEditor.insertFromToolbox("motion.turn_right"), true);
const newStacks = Array.isArray(state.root) ? state.root : [{ root: state.root }];
const condition = newStacks.at(-1).root.next;
assert.equal(condition.kind, "control.if");
assert.equal(condition.inputs.condition.kind, "sense.at_label");
assert.equal(condition.inputs.condition.inputs.label, "路口");
assert.equal(condition.body[0].kind, "motion.move");
assert.equal(condition.next.kind, "control.else");
assert.equal(condition.next.body[0].kind, "motion.turn_right");
// 「否则」的 pass 是单步入口，编译器会真的生成它，代码窗必须照抄，不能只显示好看的那一版。
assert.match(element("code-preview-text").textContent,
  /if stage\.at_label\("路口"\):\n    stage\.move\(1\)\nelse:\n    pass\n    stage\.turn_right\(90\)/);
currentEditor.selectBlock(conditionId);
assert.equal(currentEditor.insertFromToolbox("control.else"), false);

const altEntry = {
  ...fixture.tasks[0],
  taskId: "begin",
  enterable: true,
  initialProgram: { ...fixture.tasks[0].initialProgram, courseRef: { courseId: "my-course", version: 1, taskId: "begin" } },
};
startup = { ...startup, courseId: "my-course" };
course = { ...course, course: { courseId: "my-course" }, entryTaskId: "begin", tasks: [course.tasks[1], altEntry] };
await retry.click();
assert.equal(state.course.course.courseId, "my-course");
assert.equal(state.activeTaskId, "begin");

console.log("JS-PROJECT-COURSE-CHECK PASSED");
