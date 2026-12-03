/** 相似题：做完当前题后换一道结构相同、数字不同的问题，直接顶替当前题目位。
 *  相似题会一直留在那个题目位，只有按「返回原题」才会被丢弃。
 *  出题只看「这道题做完了吗」和「新题跟之前都不一样吗」；画布另走草稿保留，不参与出题。 */
import { cloneTree } from "../editor/model.js";
import { forgetPractice, readPractice, rememberPractice, saveClassroomDraft } from "./classroom-drafts.js";

export function createPracticeWorkflow({
  state,
  api,
  applyTask,
  switchTask,
  renderAll = () => {},
  toast = () => {},
  button = null,
  composer = null,
  document: doc = globalThis.document,
}) {
  let busy = false;
  const solved = new Set();
  const bar = buildBar();

  function buildBar() {
    if (!doc || !composer) return null;
    const element = doc.createElement("div");
    element.className = "muted practice-bar";
    element.hidden = true;
    const text = doc.createElement("span");
    const back = doc.createElement("button");
    back.type = "button";
    back.className = "ghost-button";
    back.textContent = "返回原题";
    back.addEventListener("click", () => close(currentPractice()?.taskId));
    element.appendChild(text);
    element.appendChild(back);
    composer.parentElement?.insertBefore(element, composer);
    return { element, text };
  }

  function activeTask() {
    return state.tasks.get(state.activeTaskId) || null;
  }

  /** 当前保留的那道相似题；同一时刻只有一道。 */
  function currentPractice() {
    for (const [taskId, task] of state.tasks) {
      if (task.practice) return { taskId, task };
    }
    return null;
  }

  function noteSolved() {
    if (state.lastResult?.success !== true || state.lastResultOwnership !== "current") return;
    // 结果做到了但写法没达标时，先让孩子把结构补上，再换题。
    if (state.lastResult?.learning?.structureMet === false) return;
    if (state.activeTaskId) solved.add(state.activeTaskId);
  }

  function syncButton() {
    if (!button) return;
    const task = activeTask();
    const ready = Boolean(task) && solved.has(task.taskId);
    button.disabled = busy || !ready;
    button.textContent = busy ? "正在出题…" : "出一道相似题";
    button.title = busy
      ? "正在准备一道相似题"
      : ready
        ? "换一道结构相同、数字不同的相似题"
        : "先做完这道题，就能出一道相似的。";
  }

  function syncBar() {
    if (!bar) return;
    const found = currentPractice();
    bar.element.hidden = !found;
    if (!found) return;
    const active = state.activeTaskId === found.taskId;
    bar.text.textContent = active ? `相似题：${found.task.title}` : `相似题还留着：${found.task.title}`;
  }

  function sync() {
    noteSolved();
    syncBar();
    syncButton();
  }

  /** 直接打开了某道正式题：等同于选择「返回原题」，丢掉占着它的相似题。 */
  function releaseFor(taskId) {
    for (const [id, task] of state.tasks) {
      if (task.practice?.sourceTaskId === taskId) {
        state.tasks.delete(id);
        if (readPractice(state.studentId)?.practiceId === id) forgetPractice(state.studentId);
      }
    }
  }

  /** 刷新页面后把上一步留着的相似题接回来；打不开（过期或换过课）就当作没有了。 */
  async function restore() {
    const saved = readPractice(state.studentId);
    if (!saved) return null;
    if (state.tasks.has(saved.practiceId)) return saved.practiceId;
    try {
      const data = await api.openPractice(saved.practiceId);
      const task = { ...data.task, taskId: saved.practiceId, enterable: true };
      task.practice = { ...(data.task.practice || {}), sourceTaskId: data.sourceTaskId };
      state.tasks.set(saved.practiceId, task);
      sync();
      return saved.practiceId;
    } catch {
      forgetPractice(state.studentId);
      return null;
    }
  }

  async function create() {
    if (busy) return false;
    const current = activeTask();
    if (!current) {
      toast("先打开一道题，再出相似题。", true);
      return false;
    }
    if (!solved.has(current.taskId)) {
      toast("先做完这道题，就能出一道相似的。", true);
      return false;
    }
    busy = true;
    syncButton();
    try {
      const data = await api.createPractice({
        taskId: current.taskId,
        difficulty: current.practice?.difficulty ?? null,
      });
      return await open(data.practiceId);
    } catch (error) {
      toast(error.messageForChild || "相似题还没准备好，可以稍后再试。", true);
      return false;
    } finally {
      busy = false;
      syncButton();
    }
  }

  async function open(practiceId) {
    try {
      const data = await api.openPractice(practiceId);
      const task = { ...data.task, taskId: practiceId, enterable: true };
      task.practice = { ...(data.task.practice || {}), sourceTaskId: data.sourceTaskId };
      const stale = [...state.tasks]
        .filter(([taskId, item]) => item.practice && taskId !== practiceId)
        .map(([taskId]) => taskId);
      state.tasks.set(practiceId, task);
      for (const taskId of stale) state.tasks.delete(taskId);
      // 画布不参与出题：把当前积木原样存成这道题的草稿，装载时自然恢复。
      if (state.root) saveClassroomDraft(state.studentId, task, cloneTree(state.root));
      if (!applyTask(practiceId)) {
        state.tasks.delete(practiceId);
        return false;
      }
      rememberPractice(state.studentId, practiceId, data.sourceTaskId || null);
      sync();
      toast(`换了一道相似题：${task.title}`);
      return true;
    } catch (error) {
      toast(error.messageForChild || "这道相似题打不开了，可以再试一次。", true);
      return false;
    }
  }

  /** 返回原题：切回来源题并丢掉相似题；已经在原题上时只丢掉它。 */
  async function close(practiceId) {
    const task = state.tasks.get(practiceId);
    if (!task?.practice) return false;
    const sourceTaskId = task.practice.sourceTaskId;
    if (state.activeTaskId !== sourceTaskId) {
      // 成功切换时 applyTask 会顺带丢掉占着原题的相似题；取消则保持现状。
      const moved = await switchTask(sourceTaskId);
      if (!moved) return false;
    }
    state.tasks.delete(practiceId);
    forgetPractice(state.studentId);
    sync();
    renderAll("practice");
    return true;
  }

  function bind() {
    button?.addEventListener("click", () => create());
    sync();
  }

  return {
    create, open, close, sync, releaseFor, restore,
    isPractice: (id) => Boolean(state.tasks.get(id)?.practice),
    bind,
  };
}
