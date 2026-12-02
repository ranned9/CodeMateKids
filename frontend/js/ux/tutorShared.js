/** 辅导聊天区的可复用零件：动作中文名、按钮构造与回放控件。
 *  只放与具体渲染流程无关的东西，不持有状态。 */
import { appendDiv, appendParagraph } from "../util/dom.js";

export const ACTION_LABEL = {
  ask_question: "提问",
  hint: "轻提示",
  point_to_block: "指向积木",
  show_execution: "看看执行过程",
  analogy: "换个说法",
  break_down: "拆成小步骤",
  explain: "讲解",
  offer_variant: "换一个练习",
  stop_guidance: "自己试试",
  edit_block: "修改一处积木",
};

export function addButton(parent, label, handler) {
  const button = document.createElement("button");
  button.type = "button";
  button.className = "ghost-button";
  button.textContent = label;
  button.addEventListener("click", handler);
  parent.appendChild(button);
  return button;
}

export function renderReplay(parent, player, isCurrent, onFrame) {
  const control = appendDiv(parent, "", "tutor-replay");
  const steps = appendDiv(control, "", "tutor-replay-steps");
  steps.hidden = true;
  const text = appendParagraph(steps, "", "muted");
  text.setAttribute("role", "status");
  const previous = addButton(steps, "上一步", () => update(player.prev()));
  const next = addButton(steps, "下一步", () => update(player.next()));
  const finish = addButton(steps, "结束回放", () => {
    finishReplay();
    open.focus();
  });
  const open = addButton(control, "看看怎么走的", () => {
    if (!isCurrent()) return;
    steps.hidden = false;
    open.hidden = true;
    update(player.reset());
    next.focus();
  });
  function update(frame) {
    if (!isCurrent()) return;
    const action = frame.action;
    const round = action?.round ? `第 ${action.round} 轮，` : "";
    const motion = action?.kind === "motion.turn_left"
      ? `左转 ${action.degrees}°`
      : action?.kind === "motion.turn_right"
        ? `右转 ${Math.abs(action.degrees)}°`
        : action?.kind === "motion.face"
          ? `面向 ${action.degrees}°`
          : `往前走了 ${action?.steps ?? 1} 格`;
    text.textContent = action
      ? `${round}${motion}。第 ${frame.index} 步，共展示 ${frame.total} 步。${frame.atEnd && frame.hasMore ? "后面还有动作。" : ""}`
      : "海龟在起点。";
    previous.disabled = frame.atStart;
    next.disabled = frame.atEnd;
    if (frame.atEnd && document.activeElement === next) finish.focus();
    if (frame.atStart && document.activeElement === previous) next.focus();
    onFrame?.(frame);
  }
  function finishReplay() {
    if (steps.hidden) return;
    steps.hidden = true;
    open.hidden = false;
    onFrame?.(null);
  }
  return { control, finishReplay };
}
