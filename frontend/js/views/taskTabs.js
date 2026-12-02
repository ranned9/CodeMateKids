/** 顶栏任务标签：当前任务高亮，点击其他任务触发统一切换流程。
 *  正在做的相似题占用来源题的标签位，因此标签数量始终等于正式任务数量。 */
import { clearNode } from "../util/dom.js";

const SHORT_TITLE = /^(?:让)?(?:角色|小海龟|海龟)?/;

export function shortTaskTitle(title = "") {
  const trimmed = String(title).replace(SHORT_TITLE, "");
  return trimmed || String(title);
}

/** 相似题占着哪一道正式题的标签位；没有相似题时返回 null。
 *  相似题会一直保留到「返回原题」，因此判据是它还在不在，而不是它是否是当前题目。 */
export function practiceSlot(state) {
  for (const [taskId, task] of state.tasks) {
    const sourceId = task.practice?.sourceTaskId;
    if (sourceId && state.tasks.has(sourceId)) return { sourceId, practiceId: taskId };
  }
  return null;
}

export function renderTaskTabs(container, state, { onSelectTask } = {}) {
  if (!container) return;
  clearNode(container);
  if (!state.course) return;
  const slot = practiceSlot(state);
  for (const [taskId, task] of state.tasks) {
    if (task.practice) continue;
    const replaced = slot?.sourceId === taskId;
    const shownId = replaced ? slot.practiceId : taskId;
    const shown = replaced ? state.tasks.get(shownId) : task;
    const isPractice = Boolean(replaced && shown?.practice);
    const button = document.createElement("button");
    button.type = "button";
    button.className = "task-tab";
    button.textContent = shortTaskTitle(shown.title);
    button.title = isPractice
      ? `相似题：${shown.title}（做完可以回原题）`
      : task.title;
    if (isPractice) button.dataset.practice = "true";
    const active = shownId === state.activeTaskId;
    if (active) button.setAttribute("aria-current", "step");
    if (!shown.enterable) {
      button.disabled = true;
      button.title = shown.blockedReason || "这个任务暂时不能运行";
    } else if (!active) {
      button.addEventListener("click", () => onSelectTask?.(shownId));
    }
    container.appendChild(button);
  }
}
