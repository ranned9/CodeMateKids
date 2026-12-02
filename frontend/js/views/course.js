/** 课程区：展示当前任务卡，并直接展示课程学习目标。 */
import { deriveTargetMoves } from "../ux/resultSummary.js";
import { appendParagraph, clearNode } from "../util/dom.js";

const TYPE_LABEL = { main: "初始任务", variant: "变式任务" };

function taskBadge(task) {
  return task.teaching?.badge || (task.teaching?.goalKind === "square" ? "迁移挑战" : TYPE_LABEL[task.type] || "任务");
}

export function renderCourse(container, state, callbacks) {
  if (!container) {
    return;
  }
  clearNode(container);
  if (!state.course) {
    appendParagraph(container, "正在读取课程…", "muted");
    return;
  }
  const task = state.tasks.get(state.activeTaskId);
  if (!task) {
    appendParagraph(container, "先选一个任务再开始。", "muted");
    return;
  }
  container.appendChild(buildCurrentTask(task, state, callbacks));
  const objectives = buildLearningObjectives(state);
  if (objectives) {
    container.appendChild(objectives);
  }
}

function buildLearningObjectives(state) {
  const objectives = (state.course?.course?.learningObjectives || [])
    .filter((objective) => typeof objective === "string" && objective.trim());
  if (!objectives.length) {
    return null;
  }
  const block = document.createElement("div");
  block.className = "learning-objectives";
  const heading = document.createElement("h4");
  heading.textContent = "学习目标";
  block.appendChild(heading);
  const list = document.createElement("ul");
  list.className = "objective-list";
  for (const objective of objectives) {
    const item = document.createElement("li");
    item.textContent = objective;
    list.appendChild(item);
  }
  block.appendChild(list);
  return block;
}

export function buildCurrentTask(task, state, callbacks = {}) {
  const card = document.createElement("div");
  card.className = "task-card active";
  const header = document.createElement("div");
  header.className = "task-card-heading";

  const heading = document.createElement("h3");
  heading.textContent = task.title;
  const tag = document.createElement("span");
  tag.className = "task-tag";
  tag.textContent = taskBadge(task);
  heading.appendChild(tag);
  header.appendChild(heading);
  if (callbacks.taskReader) {
    header.appendChild(callbacks.taskReader.button);
  }
  card.appendChild(header);
  if (callbacks.taskReader) {
    card.appendChild(callbacks.taskReader.status);
  }

  const goal = buildGoal(task);
  if (goal) card.appendChild(goal);

  const objective = document.createElement("p");
  objective.textContent = task.objective;
  card.appendChild(objective);

  // 完成标准全部摊开写：不折叠，孩子不用点开才知道这道题要满足哪几条。
  const criteria = (task.successCriteria || [])
    .map((item) => String(item?.description || "").trim())
    .filter(Boolean);
  const criterion = document.createElement("div");
  criterion.className = "task-criterion";
  const criterionLabel = document.createElement("p");
  criterion.appendChild(criterionLabel);
  if (criteria.length <= 1) {
    criterionLabel.textContent = `完成标准：${criteria[0] || "按目标完成这一轮练习"}`;
  } else {
    criterionLabel.textContent = "完成标准：";
    const list = document.createElement("ul");
    list.className = "steps-list";
    for (const text of criteria) {
      const entry = document.createElement("li");
      entry.textContent = text;
      list.appendChild(entry);
    }
    criterion.appendChild(list);
  }
  card.appendChild(criterion);

  if (!task.enterable) {
    const blocked = document.createElement("p");
    blocked.className = "blocked";
    blocked.textContent = task.blockedReason || "这个任务暂时不能运行";
    card.appendChild(blocked);
  }
  if (task.type === "variant" && !task.practice && !state.mainCompletedHint) {
    const note = document.createElement("p");
    note.className = "muted";
    note.textContent = "可以试试，不过初始任务还没完成哦。";
    card.appendChild(note);
  }
  return card;
}

/** 目标卡：把这题要比较的量放大显示，与舞台上的目标旗一致。 */
function buildGoal(task) {
  const goalLabel = task.teaching?.goalLabel || (task.teaching?.goalKind === "square" ? "正方形" : null);
  const moves = deriveTargetMoves(task);
  if (!goalLabel && moves == null) return null;
  const goal = document.createElement("div");
  goal.className = goalLabel ? "task-goal is-shape" : "task-goal";
  const label = document.createElement("span");
  label.className = "task-goal-label";
  label.textContent = "目标";
  goal.appendChild(label);
  const value = document.createElement("span");
  value.className = "task-goal-value";
  value.textContent = goalLabel || String(moves);
  goal.appendChild(value);
  if (!goalLabel) {
    const unit = document.createElement("span");
    unit.className = "task-goal-unit";
    unit.textContent = "次前进";
    goal.appendChild(unit);
  }
  return goal;
}
