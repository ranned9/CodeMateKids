/** RG-UX-07/08/11/15：目标派生、结果两句话、舞台刻度与课堂状态。 */
import assert from "node:assert/strict";
import { pathToFileURL } from "node:url";
import path from "node:path";
import { fileURLToPath } from "node:url";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const asUrl = (relative) => pathToFileURL(path.join(root, relative)).href;

const summaryModule = await import(asUrl("frontend/js/ux/resultSummary.js"));
const { updateObjectView } = await import(asUrl("frontend/js/views/result.js"));
const classroomModule = await import(asUrl("frontend/js/ux/classroomState.js"));
const summarySections = await import(asUrl("frontend/js/ux/summarySections.js"));
const { repeatedMoveInLoop } = await import(asUrl("frontend/js/ux/loopEvidence.js"));

const sections = summarySections.buildSummarySections({ completedTasks: ["主任务"] }, {});
assert.equal(sections[0].key, "done");
assert.match(sections[0].text, /主任务/);
assert.equal(sections.some((section) => section.key === "observation"), false, "无证据时省略观察段");
const withObservation = summarySections.buildSummarySections({ completedTasks: ["主任务"] }, { observation: "你把重复次数从 4 改成了 3。" });
assert.equal(withObservation.length, 3);
assert.match(withObservation[1].text, /4 改成了 3/);
assert.equal(summarySections.hasEvaluationLabel(withObservation), false);
assert.equal(summarySections.hasEvaluationLabel([{ text: "你是最棒的" }]), false);

const mainTask = {
  taskId: "main",
  type: "main",
  teaching: { stageGoal: { scene: "beach", route: [[0, 0], [4, 0]] } },
  successCriteria: [
    { code: "stage_reached_four", description: "走到右边第 4 格", check: { object: "stage", field: "x", op: "eq", value: 4 } },
  ],
};
const variantTask = {
  taskId: "variant",
  type: "variant",
  teaching: { stageGoal: { scene: "beach", route: [[0, 0], [6, 0]] } },
  successCriteria: [
    { code: "stage_reached_six", description: "走到右边第 6 格", check: { object: "stage", field: "x", op: "eq", value: 6 } },
  ],
};

assert.equal(summaryModule.deriveTargetMoves(mainTask), 4);
assert.equal(summaryModule.deriveTargetMoves(variantTask), 6);
assert.equal(summaryModule.deriveTargetMoves(null), null);
assert.equal(
  summaryModule.deriveTargetMoves({ successCriteria: [{ check: { object: "stage", field: "moves", op: "ge", value: 4 } }] }),
  null,
  "非 eq 不得派生出唯一目标",
);
assert.equal(
  summaryModule.deriveTargetMoves({
    successCriteria: [
      { check: { object: "stage", field: "moves", op: "eq", value: 4 } },
      { check: { object: "stage", field: "moves", op: "eq", value: 6 } },
    ],
  }),
  null,
  "多值不得派出唯一目标",
);

const data = {
  status: "completed",
  success: false,
  stdout: "",
  objects: [{ id: "stage", moves: 3, blocked: 0, heading: 0 }],
};
const summary = summaryModule.buildResultSummary({
  data,
  task: mainTask,
  ownership: "current",
});
assert.equal(summary.moves, 3);
assert.equal(summary.actualMoves, 3);
assert.equal(summary.targetMoves, 4);
assert.equal(summary.gap, 1);
assert.equal(summary.compareLine, "这次角色动了 3 次。");
assert.match(summary.goalLine, /还差 1 次/);
assert.equal(summary.reasonLine, "再看看目标：路线和动作都按要求做了吗？", "没有判题细节时给一句通用提示");

const explained = summaryModule.buildResultSummary({
  data: {
    status: "completed",
    success: false,
    failures: ["让「如果」里面的左转在石头前面执行。"],
    objects: [{ id: "stage", moves: 5, blocked: 0 }],
  },
  task: mainTask,
  ownership: "current",
});
assert.equal(explained.reasonLine, "没做到：让「如果」里面的左转在石头前面执行。", "判不过时要直接说清哪条没做到");
assert.equal(explained.reached, false);

const authored = summaryModule.buildResultSummary({
  data: {
    status: "completed",
    success: true,
    failures: [],
    teachingNotes: ["把「向前走」放进重复积木里。"],
    learning: { routeMet: true, structureMet: false },
    objects: [{ id: "stage", moves: 5, blocked: 0 }],
  },
  task: { ...mainTask, teaching: { ...mainTask.teaching, feedback: { structureMissed: "路线走对了，再把「如果」放进去。" } } },
  ownership: "current",
});
assert.equal(authored.reached, true, "完成时 reached 为真");
assert.equal(authored.teachingLine, "把「向前走」放进重复积木里。", "写法建议单独成一句，不再重复前缀");
assert.equal(authored.reasonLine, "", "写法没达标不算没做到");
assert.match(authored.goalLine, /目标做到了/, "完成与写法分开说");

const detached = summaryModule.buildResultSummary({
  data: { status: "completed", success: false, detachedStacks: 1, objects: [{ id: "stage", moves: 3, blocked: 0 }] },
  task: mainTask,
  ownership: "current",
});
assert.equal(detached.detachedLine, "有 1 段积木没接在「当开始」下面，这次没有运行。");
assert.equal(summary.detachedLine, "", "没有游离积木就不显示这句");
assert.equal(summary.nextAction, "hint");
assert.equal("consistent" in summary, false, "结果摘要不得再输出预测一致性格");
assert.equal("predictionSource" in summary, false, "结果摘要不得再输出预测来源");

const missingMoves = summaryModule.buildResultSummary({
  data: { status: "completed", success: false, objects: [{ id: "stage", x: 4 }] },
  task: mainTask,
  ownership: "current",
});
assert.equal(missingMoves.moves, null, "缺 moves 不得补零");
assert.doesNotMatch(missingMoves.compareLine, /4 次/);

const stale = summaryModule.buildResultSummary({
  data,
  task: mainTask,
  ownership: "stale",
});
assert.equal(stale.staleLabel, "上次运行 · 积木已修改");
assert.equal(stale.nextAction, "rerun");
assert.equal(stale.compareLine, "这次角色动了 3 次。");

// 颜色只表达结论：绿=做到且方法达标，黄=做到但方法没达标，灰=上次运行，红=没做到
const doneCurrent = { status: "completed", success: true, learning: { structureMet: true } };
const doneLoose = { status: "completed", success: true, learning: { structureMet: false } };
assert.equal(summaryModule.resultTone({ data: doneCurrent }), "ok");
assert.equal(summaryModule.resultTone({ data: doneLoose }), "warn");
assert.equal(summaryModule.resultTone({ data: doneLoose, ownership: "stale" }), "muted", "过期优先于结论");
assert.equal(summaryModule.resultTone({ data: { status: "completed", success: false } }), "bad");
assert.equal(summaryModule.resultTone({ data: { status: "failed" } }), "bad");
assert.equal(classroomModule.stateHintTone("result-stale"), "", "上次运行不再借用黄色语气");

const improve = summaryModule.buildResultSummary({ data: doneLoose, task: variantTask, ownership: "current" });
assert.equal(improve.nextAction, "improve", "黄态先改一改，不去下一题");
assert.equal(improve.teachingLine, "", "没有 teachingNotes 时不出建议句");
assert.equal(
  summaryModule.buildResultSummary({ data: doneCurrent, task: { ...variantTask, nextTaskId: "branch-crossroad" } }).nextAction,
  "nextTask",
  "方法达标后照常去下一题",
);

const variantDone = summaryModule.buildResultSummary({
  data: { status: "completed", success: true, objects: [{ id: "stage", moves: 6, blocked: 0 }] },
  task: variantTask,
  ownership: "current",
});
assert.equal(variantDone.nextAction, "summary");
assert.equal(variantDone.reached, true);
assert.match(variantDone.goalLine, /正好到达目标/);

const overflow = summaryModule.buildResultSummary({
  data: { status: "completed", success: true, objects: [{ id: "stage", moves: 8, blocked: 0 }] },
  task: variantTask,
  ownership: "current",
});
assert.equal(overflow.gap, 2);
assert.match(overflow.goalLine, /超出了 2 次/);

// 二维舞台：画布接收绘制，说明文字给出步数、超出目标和位置。
const drawCalls = [];
const stageCanvas = {
  width: 720, hidden: true,
  getContext: () => new Proxy({ measureText: (text) => ({ width: text.length * 10 }) }, {
    get: (target, key) => target[key] ?? ((...args) => drawCalls.push(key)),
    set: () => true,
  }),
};
const stageElements = { path: stageCanvas, meta: {} };
const stageObjects = [{ id: "stage", x: 12, y: 0, moves: 8, blocked: 0, heading: 0 }];
updateObjectView(stageElements, stageObjects, variantTask);
assert.equal(stageCanvas.hidden, false);
assert.ok(drawCalls.length > 0);
assert.match(stageElements.meta.textContent, /动了 8 次（超出目标 2 次）/);
assert.match(stageElements.meta.textContent, /当前位置（12，0）/);
updateObjectView(stageElements, [], variantTask);
assert.match(stageElements.meta.textContent, /目标动 6 次。角色在起点。/);
// 掉头回到起点：说明文字按实际位置写，不会说成还在 24。
updateObjectView(stageElements, [{ id: "stage", x: 0, y: 0, moves: 24, blocked: 0, heading: 180 }], variantTask);
assert.match(stageElements.meta.textContent, /当前位置（0，0），朝向 180°/);

const moveId = "b-move";
const mainRoot = {
  blockId: "b-start", kind: "event.start",
  next: { blockId: "b-repeat", kind: "control.repeat", body: [{ blockId: moveId, kind: "motion.move" }] },
};
const events = ["block_enter", "block_exit", "block_enter", "block_exit"]
  .map((kind, index) => ({ kind, seq: index + 1, blockId: moveId }));
const result = { status: "completed", events };
assert.equal(repeatedMoveInLoop(mainRoot, result), moveId);
assert.equal(repeatedMoveInLoop(mainRoot, { ...result, status: "cancelled" }), null);
assert.equal(repeatedMoveInLoop(mainRoot, { ...result, events: events.slice(0, 3) }), null);
assert.equal(repeatedMoveInLoop(mainRoot, { ...result, events: [...events.slice(0, 2), ...events.slice(0, 2)] }), null);
assert.equal(repeatedMoveInLoop({ ...mainRoot, next: { ...mainRoot.next.body[0] } }, result), null);
assert.equal(repeatedMoveInLoop([
  { root: { ...mainRoot, next: null }, x: 0, y: 0 },
  { root: mainRoot.next, x: 0, y: 0 },
], result), null);

assert.equal(
  classroomModule.deriveClassroomState({ startup: null }).state,
  "startup-pending",
);
assert.equal(
  classroomModule.deriveClassroomState({ startup: { status: "fatal" } }).state,
  "environment-blocked",
);
assert.equal(
  classroomModule.deriveClassroomState({ startup: { status: "ready" }, task: { enterable: false } }).state,
  "task-blocked",
);
assert.equal(
  classroomModule.deriveClassroomState({ startup: { status: "ready" }, task: { enterable: true }, readonly: true }).state,
  "readonly",
);
assert.equal(
  classroomModule.deriveClassroomState({ startup: { status: "ready" }, task: { enterable: true }, phase: "running" }).state,
  "running",
);
assert.equal(
  classroomModule.deriveClassroomState({ startup: { status: "ready" }, task: { enterable: true }, phase: "editing" }).state,
  "ready",
);
assert.equal(
  classroomModule.deriveClassroomState({
    startup: { status: "ready" },
    task: { enterable: true },
    phase: "editing",
    gate: { allowed: false, reason: "先把积木接好。", blockId: "b-9" },
  }).state,
  "needs-fix",
);
const needsFix = classroomModule.deriveClassroomState({
  startup: { status: "ready" },
  task: { enterable: true },
  phase: "editing",
  gate: { allowed: false, reason: "先把积木接好。", blockId: "b-9" },
});
assert.equal(needsFix.state, "needs-fix");
assert.equal(needsFix.blockId, "b-9");
assert.equal(needsFix.primary.controlId, "run-locate");
assert.equal(classroomModule.stateHintTone("needs-fix"), "bad");

console.log("JS-UX-RESULT-SUMMARY-CHECK PASSED");
