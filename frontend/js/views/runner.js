/** 运行控制：门禁、重入保护、SSE 归属、停止与离开运行上下文。 */
import { API } from "../api.js";
import { ensureTabId } from "../util/tabId.js";
import { buildProgram, cloneTree, detachedStacks, findBlock, programWorkspace } from "../editor/model.js";
import { evaluateRunGate } from "../core/runGate.js";
import {
  createRunSession,
  enterCancelling,
  isBusy,
  markAccepted,
  markDisposed,
  release,
  tryBegin,
} from "../core/runSession.js";
import { captureContext, isContextActive, isCurrentContext, nextPageVersion } from "../core/viewContext.js";
import { createLastRunSnapshot, matchesLastRun, readLastRun, saveLastRun, clearLastRun } from "../core/lastRun.js";
import { classifyResult, createRunViewContext, programFingerprint } from "../ux/runContext.js";
import { renderResult, resetObjectView, updateObjectView } from "./result.js";
import { readClassroomDraft } from "../workflows/classroom-drafts.js";
import { prepareWorkspaceChange } from "../workflows/workspace-change.js";
import { LOOP_OBSERVATION, repeatedMoveInLoop } from "../ux/loopEvidence.js";

import { buildLearningContext, workspaceLearningScope } from "../ux/learningContext.js";

const POLL_INTERVAL_MS = 200;
const POLL_ATTEMPTS = 25;

function sleep(ms) {
  return new Promise((resolve) => window.setTimeout(resolve, ms));
}

export function createRunner({
  elements, state, editor, toast, refresh, resetToTask, getResultActions = () => ({}),
  api = API, onPhaseChange = () => {},
}) {
  let streamText = "";
  let source = null;
  let lastStdoutSeq = 0;
  let recoveringRequestId = null;
  let terminalRequest = null;
  let currentRun = null;
  const session = createRunSession();

  function setPhase(phase) {
    state.phase = phase;
    onPhaseChange();
  }

  function gateReason() {
    return evaluateRunGate({ state }).reason;
  }

  function phaseLabel() {
    return {
      validating: "正在提交",
      running: "运行中",
      cancelling: "正在停止",
      abandoned: "正在离开",
      result: "运行完成",
      error: "需要修改",
    }[state.phase] || "准备中";
  }

  function updateControls() {
    const busy = isBusy(session);
    const reason = state.runRecovery || gateReason();
    elements.run.disabled = busy || Boolean(reason);
    if (elements.debug) elements.debug.disabled = elements.run.disabled;
    const canStop = isBusy(session) && !(
      session.phase === "validating" && session.cancelOnAccept
    );
    elements.stop.disabled = !canStop || (recoveringRequestId !== null && recoveringRequestId === session.requestId);
    elements.hint.textContent = state.runRecovery || reason || "准备好了，点运行试试。";
    elements.hint.className = reason ? "hint-text bad" : "hint-text ok";
    elements.stateChip.textContent = phaseLabel();
    elements.stateChip.className = `status-chip${
      busy ? " warn" : state.phase === "result" ? " ok" : state.phase === "error" ? " bad" : ""
    }`;
    updateDebugControls();
  }

  function updateDebugControls() {
    if (!elements.debugPanel) return;
    const debug = isBusy(session) && !session.disposed ? currentRun?.debug : null;
    elements.debugPanel.hidden = !debug;
    if (!debug) return;

    const running = session.phase === "running";
    const { pending, lastName, completedSteps, playing } = debug;
    elements.debugStep.setAttribute("aria-disabled", String(!running || !pending || pending.sent || playing));
    elements.debugPlay.disabled = !running;
    elements.debugPlay.textContent = playing ? "暂停" : "连续执行";
    let label;
    if (session.phase === "validating") {
      label = "正在准备调试。";
    } else if (!running) {
      label = "正在停止调试。";
    } else if (pending?.sent) {
      label = `第 ${completedSteps + 1} 步 · 正在执行「${pending.name}」。`;
    } else {
      const last = lastName ? `第 ${completedSteps} 步 · 已执行「${lastName}」。` : "";
      label = last + (pending ? `下一步是「${pending.name}」。` : "") || "正在等待第一个积木。";
    }
    if (elements.debugStatus.textContent !== label) elements.debugStatus.textContent = label;
  }

  function highlightBlock(blockId, reveal = false) {
    state.runningBlockId = blockId;
    editor.state.runningBlockId = blockId;
    if (!reveal || !editor.revealBlock?.(blockId, { select: false })) editor.render();
  }

  function clearStepTimer() {
    const debug = currentRun?.debug;
    if (debug?.timer != null) {
      window.clearTimeout(debug.timer);
      debug.timer = null;
    }
  }

  function scheduleStep() {
    clearStepTimer();
    const debug = currentRun?.debug;
    if (session.phase !== "running" || !debug?.playing || !debug.pending || debug.pending.sent) return;
    debug.timer = window.setTimeout(() => advanceStep(), Number(elements.debugSpeed.value));
  }

  async function advanceStep() {
    clearStepTimer();
    const debug = currentRun?.debug;
    const pending = debug?.pending;
    if (session.phase !== "running" || session.disposed || !pending || pending.sent) return;

    pending.sent = true;
    highlightBlock(pending.blockId, true);
    updateDebugControls();
    try {
      await api.stepRun(session.requestId, session.cancelToken, pending.seq, currentRun.studentId);
    } catch (error) {
      if (currentRun?.debug !== debug || debug.pending !== pending || session.phase !== "running" || session.disposed) return;
      pending.sent = false;
      debug.playing = false;
      updateDebugControls();
      toast(error.messageForChild || "这一步没有收到回复，可以再试一次。", true);
    }
  }

  function handleDebugEvent(debug, data, block, task) {
    if (data.seq <= debug.lastSeq) return;
    debug.lastSeq = data.seq;
    const name = state.blocksByKind.get(block.kind)?.displayName || "积木";
    if (data.kind === "block_enter") {
      debug.pending = { seq: data.seq, blockId: data.blockId, name, sent: false };
      if (block.kind === "event.start") {
        void advanceStep();
        return;
      }
      if (debug.completedSteps === 0) highlightBlock(data.blockId, true);
      scheduleStep();
    } else if (data.kind === "block_exit") {
      debug.completedSteps += 1;
      debug.lastName = name;
      debug.pending = null;
      if (elements.objectView && data.stage) {
        const previous = debug.path.at(-1);
        if (!previous || previous.x !== data.stage.x || previous.y !== data.stage.y || previous.heading !== data.stage.heading) {
          debug.path.push(data.stage);
        }
        debug.stage = data.stage;
        updateObjectView(elements.objectView, [data.stage], task, null, null, debug.path);
      }
    }
    updateDebugControls();
  }

  async function run({ debug = false } = {}) {
    if (!tryBegin(session)) {
      toast("正在运行，先等这一轮结束。");
      return;
    }
    const ctx = captureContext(state, state.activeTaskId);
    const reason = gateReason();
    if (reason) {
      release(session);
      toast(reason);
      updateControls();
      return;
    }
    const task = state.tasks.get(ctx.taskId);
    const studentId = state.studentId ?? null;
    const requestId = `run-${crypto.randomUUID().slice(0, 12)}`;
    const cancelToken = crypto.randomUUID().replaceAll("-", "");
    const acceptedInfo = { requestId, cancelToken, taskId: ctx.taskId, pageVersion: ctx.pageVersion };
    const streamContext = { ...ctx, requestId, studentId };
    const root = cloneTree(state.root);
    const program = buildProgram(root, task);
    const learningScope = workspaceLearningScope(state, task.taskId);
    const learningContext = learningScope ? buildLearningContext({
      scope: learningScope,

      seenHintIds: state.seenHintIds || [],
      workspaceSource: state.artifactSource,
    }) : undefined;
    const runContext = createRunViewContext({
      requestId,
      taskId: ctx.taskId,
      pageVersion: ctx.pageVersion,
      programRevision: state.programRevision,

      fingerprint: programFingerprint(root),
    });
    currentRun = {
      context: runContext, task, studentId,
      debug: debug ? { playing: false, pending: null, lastSeq: 0, completedSteps: 0, lastName: "", path: [], stage: null, timer: null } : null,
    };
    state.learningRunRequestId = requestId;

    state.runIssue = "";
    state.errorBlockId = null;
    state.runningBlockId = null;
    state.runRecovery = null;
    editor.state.errorBlockId = null;
    editor.state.runningBlockId = null;
    editor.cancelDrag?.("running");
    setPhase("validating");
    updateControls();
    streamText = "";
    lastStdoutSeq = 0;

    try {
      await api.submitRun({
        protocolVersion: 1,
        requestId,
        cancelToken,
        target: { language: "python", version: "3.12" },
        program,
        courseRef: program.courseRef,
        taskId: task.taskId,
        mode: "demo",
        ...(debug ? { debug: true } : {}),
        ...(learningContext ? { learningContext } : {}),
      }, studentId);
    } catch (error) {
      if (session.disposed || !isContextActive(state, ctx)) {
        finishAbandonedRun();
        updateControls();
        return;
      }
      const rejection = {
        status: "failed",
        success: false,
        error: {
          code: error.code,
          category: error.category,
          messageForChild: error.messageForChild,
          blockId: error.blockId,
          recoverable: error.recoverable,
        },
        stdout: "",
        objects: [],
        truncated: false,
      };
      release(session);
      state.runIssue = error.messageForChild || "运行没有开始，可以再试一次。";
      state.errorBlockId = error.blockId ?? null;
      editor.state.errorBlockId = state.errorBlockId;
      setPhase("error");
      if (!state.lastResult) {
        showResult(task, rejection, runContext);
      }
      toast(state.runIssue);
      updateControls();
      refresh();
      return;
    }

    markAccepted(session, acceptedInfo);

    if (session.disposed || session.phase === "abandoned" || ctx.pageVersion !== (state.pageVersion || 0)) {
      const snapshot = await cancelAndWait(requestId, cancelToken);
      if (session.requestId !== requestId) return;
      if (snapshot) {
        finishAbandonedRun();
      } else {
        state.runRecovery = "上一次还没停下来，可以再点停止。";
        session.phase = "cancelling";
      }
      updateControls();
      return;
    }

    if (elements.liveOutput) {
      elements.liveOutput.hidden = true;
      elements.liveOutput.textContent = "";
    }
    if (debug && elements.objectView) updateObjectView(elements.objectView, [], task, null, null, []);
    setPhase("running");
    updateControls();
    openStream(streamContext, task, requestId, cancelToken, runContext, root);
    if (session.cancelOnAccept) {
      await stop();
    }
  }

  function showResult(task, data, runContext, debug = null) {
    // 没接在「当开始」下面的语句段这次不会运行：把这件事写进结果，孩子才知道为什么半路停了。
    const detached = data.status ? detachedStacks(state.root) : [];
    if (detached.length) {
      data = { ...data, detachedStacks: detached.length, detachedBlockId: detached[0].root?.blockId ?? null };
    }
    state.lastResult = data;
    state.lastRunContext = runContext;
    state.lastResultOwnership = classifyResult({ state, record: runContext });
    if (elements.objectView) {
      const objects = data.objects?.length ? data.objects : debug?.stage ? [debug.stage] : [];
      // 舞台的"回到起点"徽标以判题结论为准：闭合不等于做对。
      updateObjectView(elements.objectView, objects, task, data.learning, null, debug?.path, data.success === true);
    }
    renderResult(elements.result, state, task, data, getResultActions());
  }

  function noteLesson(task, data) {
    const stage = data.objects?.find((item) => item.id === "stage");
    if (data.loopBlockId) {
      state.lessonObservation = `${task.title} · ${LOOP_OBSERVATION}`;
    } else if (data.status === "completed" && Number.isFinite(stage?.moves)) {
      state.lessonObservation = `${task.title} · 这次角色动了 ${stage.moves} 次。`;
    }
  }

  function rememberRun(task, data, runContext) {
    // 停止与崩溃不是教学结果：别让它们覆盖上一次真正跑完的那轮。
    if (!["completed", "failed", "timeout", "resource_exceeded"].includes(String(data.status))) {
      return;
    }
    saveLastRun(createLastRunSnapshot({
      taskId: task.taskId,
      contentVersion: state.contentVersion,
      workspaceId: state.workspaceId,
      requestId: runContext.requestId,
      fingerprint: runContext.fingerprint,
      result: data,
    }));
  }

  /**
   * 刷新页面后把这次运行接回来：题、内容版本、积木指纹都对得上才恢复。
   * 快照只在当前标签页里，判题仍以服务端这次会话的结果为准；重新运行会覆盖它。
   */
  function restoreLastRun() {
    const task = state.tasks.get(state.activeTaskId);
    if (!task || !task.enterable || state.readonly) {
      return false;
    }
    const fingerprint = programFingerprint(state.root);
    const snapshot = readLastRun();
    if (!matchesLastRun(snapshot, {
      taskId: state.activeTaskId,
      contentVersion: state.contentVersion,
      fingerprint,
    })) {
      return false;
    }
    const result = snapshot.result;
    try {
      const context = createRunViewContext({
        requestId: snapshot.requestId,
        taskId: state.activeTaskId,
        pageVersion: state.pageVersion || 0,
        programRevision: state.programRevision,
        fingerprint,
      });
      // 续用同一个学习工作区：服务端这次会话还留着这轮运行，海龟老师仍能引用它。
      if (snapshot.workspaceId) {
        state.workspaceId = snapshot.workspaceId;
      }
      state.learningRunRequestId = snapshot.requestId;
      state.errorBlockId = result.error?.blockId || null;
      editor.state.errorBlockId = state.errorBlockId;
      state.runningBlockId = null;
      state.runRecovery = null;
      noteLesson(task, result);
      showResult(task, result, context);
      setPhase(result.status === "completed" ? "result" : "error");
      updateControls();
      refresh();
      return true;
    } catch {
      // 坏快照不能拦住课堂：丢掉它，按“这次还没跑过”继续。
      clearLastRun();
      return false;
    }
  }

  function openStream(ctx, task, requestId, cancelToken, runContext, root) {
    closeStream();
    // EventSource 带不了自定义头，标签页归属只能拼在查询串上。
    const params = new URLSearchParams();
    if (ctx.studentId) {
      params.set("studentId", ctx.studentId);
    }
    const tabId = ensureTabId();
    if (tabId) {
      params.set("tab", tabId);
    }
    const eventSource = new EventSource(`/api/v1/runs/${requestId}/events?${params}`);
    source = eventSource;

    const active = () => {
      if (source !== eventSource || !isContextActive(state, ctx, session)) {
        return false;
      }
      return session.requestId === requestId;
    };

    eventSource.addEventListener("started", () => {
      if (!active()) {
        return;
      }
      toast("开始运行啦。");
    });

    eventSource.addEventListener("event", (message) => {
      if (!active()) {
        return;
      }
      const data = parse(message.data);
      if (!data || !data.blockId) {
        return;
      }
      const block = findBlock(root, data.blockId);
      if (!block) return;
      if (currentRun?.debug) {
        handleDebugEvent(currentRun.debug, data, block, task);
      } else {
        highlightBlock(data.kind === "block_exit" ? null : data.blockId);
      }
    });

    eventSource.addEventListener("stdout", (message) => {
      if (!active()) {
        return;
      }
      const data = parse(message.data);
      if (!data || Number(data.seq) <= lastStdoutSeq) {
        return;
      }
      lastStdoutSeq = Number(data.seq);
      streamText += data.text || "";
      elements.liveOutput.hidden = false;
      elements.liveOutput.textContent = streamText;
    });

    eventSource.addEventListener("result", (message) => {
      if (!active()) {
        return;
      }
      const data = parse(message.data);
      if (!data || data.requestId !== requestId) {
        return;
      }
      closeStream();
      release(session);
      state.runningBlockId = null;
      editor.state.runningBlockId = null;
      state.errorBlockId = data.error?.blockId || null;
      state.runRecovery = null;
      const loopBlockId = repeatedMoveInLoop(root, data);
      const enriched = { ...data, loopBlockId };
      noteLesson(task, enriched);
      showResult(task, enriched, runContext, currentRun?.debug);
      rememberRun(task, enriched, runContext);
      editor.state.errorBlockId = state.errorBlockId;
      setPhase(data.status !== "completed" ? "error" : "result");
      if (data.success) {
        if (task.type === "main") {
          state.mainCompletedHint = true;
        }
        toast("这次做到了！");
      } else if (data.status === "completed") {
        toast("运行完成，和目标比一比。");
      } else {
        toast("程序没有跑完，看看结果区的建议。");
      }
      updateControls();
      refresh();
    });

    eventSource.onerror = async () => {
      if (!active()) {
        return;
      }
      closeStream();
      toast("运行连接中断了，正在检查运行状态。");
      await recoverDisconnectedRun(requestId, cancelToken);
    };
  }

  async function recoverDisconnectedRun(requestId, cancelToken) {
    if (recoveringRequestId === requestId) {
      return;
    }
    const ctx = captureContext(state);
    recoveringRequestId = requestId;
    session.phase = "cancelling";
    updateControls();
    try {
      const snapshot = await cancelAndWait(requestId, cancelToken, 10, 100);
      if (session.requestId !== requestId || !isCurrentContext(state, ctx)) {
        return;
      }
      if (snapshot) {
        if (session.disposed) {
          finishAbandonedRun();
          toast("上一次运行已结束，可以继续。");
          return;
        }
        state.runRecovery = null;
        state.runningBlockId = null;
        editor.state.runningBlockId = null;
        release(session);
        if (currentRun?.context.requestId === requestId) {
          showResult(currentRun.task, {
            status: snapshot.status,
            error: { messageForChild: "连接中断了，这轮没有收到完整结果。" },
          }, currentRun.context, currentRun.debug);
        }
        setPhase("error");
        toast("运行连接中断了，可以再试一次。");
      } else {
        state.runRecovery = "上一次还没停下来，可以再点停止。";
        toast(state.runRecovery);
      }
    } finally {
      if (recoveringRequestId === requestId) {
        recoveringRequestId = null;
      }
      updateControls();
    }
  }

  function closeStream() {
    clearStepTimer();
    if (source) {
      source.close();
      source = null;
    }
  }

  async function cancelAccepted(requestId, cancelToken) {
    try {
      await api.cancelRun(requestId, cancelToken, currentRun?.studentId);
    } catch {
      // 停止响应可能丢失，是否结束以随后查询的运行摘要为准。
    }
  }

  async function waitForTerminal(requestId, attempts = POLL_ATTEMPTS, interval = POLL_INTERVAL_MS) {
    for (let index = 0; index < attempts; index += 1) {
      try {
        const snapshot = await api.getRun(requestId, currentRun?.studentId);
        if (snapshot.finished) {
          return snapshot;
        }
      } catch (error) {
        if (error.code === "RUN_NOT_FOUND") {
          return { finished: true, status: "crashed" };
        }
      }
      await sleep(interval);
    }
    return null;
  }

  function cancelAndWait(requestId, cancelToken, attempts, interval) {
    if (terminalRequest?.requestId === requestId) return terminalRequest.promise;
    const request = { requestId };
    request.promise = cancelAccepted(requestId, cancelToken)
      .then(() => waitForTerminal(requestId, attempts, interval))
      .finally(() => {
        if (terminalRequest === request) terminalRequest = null;
      });
    terminalRequest = request;
    return request.promise;
  }

  function finishAbandonedRun() {
    release(session);
    state.runRecovery = null;
    state.runningBlockId = null;
    editor.state.runningBlockId = null;
    setPhase("editing");
  }

  async function stop() {
    if (!session.requestId) {
      if (session.phase === "validating") {
        enterCancelling(session);
        toast("正在提交，马上停止。");
        updateControls();
      }
      return;
    }
    const { requestId, cancelToken } = session;
    const eventSource = source;
    if (!eventSource) {
      await recoverDisconnectedRun(requestId, cancelToken);
      return;
    }
    enterCancelling(session);
    clearStepTimer();
    updateControls();
    try {
      await api.cancelRun(requestId, cancelToken, currentRun?.studentId);
      if (session.requestId === requestId && source === eventSource) {
        state.runRecovery = null;
        toast("正在停止…");
      }
    } catch (error) {
      if (session.requestId === requestId && source === eventSource) {
        state.runRecovery = "上一次还没停下来，可以再点停止。";
        toast(error.messageForChild || "停止没有成功。");
      }
    } finally {
      updateControls();
    }
  }

  async function leaveRunContext({ reason = "leave" } = {}) {
    nextPageVersion(state);
    if (!isBusy(session)) {
      closeStream();
      return { stopped: true, reason };
    }
    markDisposed(session);
    closeStream();
    updateDebugControls();

    if (session.phase === "validating") {
      const deadline = Date.now() + 1500;
      while (session.phase === "validating" && Date.now() < deadline) {
        await sleep(50);
      }
    }

    const requestId = session.requestId;
    if (requestId) {
      const snapshot = await cancelAndWait(requestId, session.cancelToken);
      if (session.requestId === requestId) {
        if (snapshot) {
          finishAbandonedRun();
        } else {
          state.runRecovery = "上一次还没停下来，可以再点停止。";
          session.phase = "cancelling";
        }
      }
    } else if (session.phase === "validating" || session.phase === "abandoned") {
      state.runRecovery = "正在等待提交结果，稍后再试。";
      session.phase = "abandoned";
    }
    updateControls();
    return { stopped: !isBusy(session), reason };
  }

  async function reset() {
    const task = state.tasks.get(state.activeTaskId);
    if (!task) {
      return;
    }
    const outcome = await prepareWorkspaceChange({
      state,
      reason: "reset",
      confirm: () => {
        const hasWork = state.dirty || state.artifactSource === "project" || state.draftSavedRevision != null ||
          readClassroomDraft(state.studentId, task);
        return !hasWork || window.confirm("重置本题画布，并删除这道题的自动草稿？");
      },
      leaveRunContext: (reason) => leaveRunContext({ reason }),
    });
    if (outcome === "run-pending") {
      toast("上一次运行还没有停下来，稍后再试。");
    }
    if (outcome !== "ready") return;
    if (resetToTask) {
      if (resetToTask(task.taskId) === false) return;
    } else {
      editor.setProgram(programWorkspace(task.initialProgram));
      resetObjectView(elements.objectView, task);
      setPhase("editing");
    }
    updateControls();
    refresh();
  }

  elements.run.addEventListener("click", () => run());
  elements.stop.addEventListener("click", stop);
  elements.reset.addEventListener("click", reset);
  elements.debug?.addEventListener("click", () => run({ debug: true }));
  elements.debugStep?.addEventListener("click", () => {
    if (!currentRun?.debug?.playing) advanceStep();
  });
  elements.debugPlay?.addEventListener("click", () => {
    const debug = currentRun?.debug;
    if (!debug || session.phase !== "running" || session.disposed) return;
    debug.playing = !debug.playing;
    scheduleStep();
    updateDebugControls();
  });
  elements.debugSpeed?.addEventListener("change", scheduleStep);

  return {
    run,
    stop,
    reset,
    restoreLastRun,
    updateControls,
    leaveRunContext,
    closeStream,
    isBusy: () => isBusy(session),
    getSession: () => ({ ...session }),
  };
}

function parse(raw) {
  try {
    return JSON.parse(raw);
  } catch (error) {
    return null;
  }
}
