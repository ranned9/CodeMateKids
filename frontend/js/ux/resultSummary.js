/** 结果摘要：目标派生与"实际观察 + 目标达成"两句话，缺数据不补零、不编造结论。 */

/** 目标要走几格：看目标路线的总长度，每个「向前走」走一格。 */
export function deriveTargetMoves(task) {
  const route = task?.teaching?.stageGoal?.route;
  if (Array.isArray(route) && route.length >= 2) {
    const total = route.slice(1).reduce((sum, point, index) => {
      const [x, y] = point;
      const [px, py] = route[index];
      return sum + Math.abs(x - px) + Math.abs(y - py);
    }, 0);
    if (Number.isInteger(total) && total > 0) {
      return total;
    }
  }
  const checks = (task?.successCriteria || []).filter(
    (item) => item?.check?.object === "stage" && item?.check?.field === "moves",
  );
  if (!checks.length) {
    return null;
  }
  const values = new Set();
  for (const item of checks) {
    if (item.check.op !== "eq" || !Number.isInteger(item.check.value) || item.check.value < 0) {
      return null;
    }
    values.add(item.check.value);
  }
  if (values.size !== 1) {
    return null;
  }
  return Array.from(values)[0];
}

export function buildResultSummary({
  data = null,
  task = null,
  ownership = "current",
} = {}) {
  const stage = (data?.objects || []).find((item) => item.id === "stage") || null;
  const moves = Number.isFinite(stage?.moves) ? stage.moves : null;
  const blocked = Number.isFinite(stage?.blocked) ? stage.blocked : null;
  const targetMoves = deriveTargetMoves(task);

  const compareLine = moves == null
    ? "这次没有记录动作次数。"
    : data?.status === "completed"
      ? `这次角色动了 ${moves} 次。`
      : `运行结束前记录到 ${moves} 次动作。`;

  let goalLine = "这次先看看角色走到了哪里。";
  let gap = 0;
  let reached = null;
  if (targetMoves != null && moves != null) {
    reached = data.status === "completed" ? moves === targetMoves : null;
    if (data.status !== "completed") {
      goalLine = `运行结束前记录到 ${moves} 次，目标是 ${targetMoves} 次。`;
    } else if (reached) {
      goalLine = `目标 ${targetMoves} 次，实际动了 ${moves} 次，正好到达目标。`;
    } else if (moves < targetMoves) {
      gap = targetMoves - moves;
      goalLine = `目标 ${targetMoves} 次，实际动了 ${moves} 次，还差 ${gap} 次。`;
    } else {
      gap = moves - targetMoves;
      goalLine = `目标 ${targetMoves} 次，实际动了 ${moves} 次，超出了 ${gap} 次。`;
    }
  }
  if (task?.teaching?.goalKind === "square") {
    const route = data?.learning?.routeMet;
    const structure = data?.learning?.structureMet;
    reached = data?.status === "completed" ? Boolean(route && structure) : null;
    goalLine = route == null ? "运行后看看海龟走过的路线。" : route
      ? structure ? "海龟走完了四条边，前进和转弯也在同一个循环里。" : "路线达到了舞台条件。接下来把前进和转弯放进同一个循环。"
      : "看看海龟走过的边。它回到起点了吗？";
  }
  if (blocked) {
    goalLine = "海龟撞到障碍物走不动了。先在前面看一眼，再决定走还是转弯。";
  }
  const feedback = task?.teaching?.feedback;
  // 没做到时要说清“差在哪”：先给题目写好的那句提示，再退回判题给出的具体条件。
  const failures = Array.isArray(data?.failures)
    ? data.failures.filter((item) => typeof item === "string" && item.trim())
    : [];
  let reasonLine = "";
  if (data?.status === "completed" && !data.success) {
    const authored = data.learning?.routeMet && data.learning?.structureMet === false
      ? feedback?.structureMissed
      : feedback?.retry;
    reasonLine = authored
      || (failures[0] ? `没做到：${failures[0]}` : "再看看目标：路线和动作都按要求做了吗？");
  }
  if (feedback && data?.status === "completed") {
    reached = Boolean(data.success);
    goalLine = data.success ? feedback.success || goalLine
      : data.learning?.routeMet && data.learning?.structureMet === false
        ? feedback.structureMissed || feedback.retry || goalLine
        : feedback.retry || goalLine;
  }

  const detachedCount = Number(data?.detachedStacks) || 0;
  const detachedLine = detachedCount > 0
    ? `有 ${detachedCount} 段积木没接在「当开始」下面，这次没有运行。`
    : "";
  let nextAction = "backToBlocks";
  if (ownership === "stale") {
    nextAction = "rerun";
  } else if (data?.error) {
    nextAction = "backToBlocks";
  } else if (data?.success) {
    nextAction = task?.nextTaskId ? "nextTask" : task?.variantTaskId ? "variant" : "summary";
  } else if (data) {
    nextAction = "hint";
  }

  return {
    compareLine,
    goalLine,
    reasonLine,
    detachedLine,
    reached,
    gap,
    targetMoves,
    actualMoves: moves,
    moves,
    blocked,
    ownership,
    staleLabel: ownership === "stale" ? "上次运行 · 积木已修改" : "",
    nextAction,
  };
}
