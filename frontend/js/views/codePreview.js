/**
 * 只读 Python 对照窗的唯一生成器。
 *
 * 这段文本必须与后端 `backend/runner/compiler.py` 编译出的可执行源码逐字一致：
 * `tests/fixtures/preview_parity.json` 由 `scripts/gen_preview_fixture.py` 用真实编译器生成，
 * `tests/js_preview_parity_check.mjs` 逐例比对，`tests/test_preview_parity.py` 保证快照不过期。
 * 改这里就等于改「孩子看到的代码」，不要单独美化措辞。
 *
 * 只有画布为空、没接在「当开始」下面、以及判断/数值还没补全时，才用中文提示
 * 或 `?` 占位——这些草稿本来就运行不了，不在对照范围内。
 */
import { numberInputValue, runnableRoots, workspaceStacks } from "../editor/model.js";

const CHAIN_GUARD = 200;

export function previewSource(root, definitions) {
  if (!workspaceStacks(root).length) {
    return "# 画布是空的\n";
  }
  const roots = runnableRoots(root);
  if (!roots.length) {
    return "# 把动作接在「当开始」下面就能运行\n";
  }
  const lines = [];
  // 重复计数的编号跟着编译器走：整个程序共用一个自增序号，跨积木组也连续。
  let repeatSeq = 0;

  function expression(node) {
    if (!node) {
      return "?";
    }
    if (node.kind === "value.number") {
      return String(node.inputs?.value ?? 0);
    }
    if (node.kind === "value.calc") {
      const left = expression(node.inputs?.left);
      const right = expression(node.inputs?.right);
      return `(${left} ${node.inputs?.op ?? "+"} ${right})`;
    }
    return "?";
  }

  function condition(node) {
    if (!node) {
      return "True  # 还没有放条件";
    }
    if (node.kind === "sense.front_obstacle") {
      return "stage.front_obstacle()";
    }
    if (node.kind === "sense.front_clear") {
      return "not stage.front_obstacle()";
    }
    if (node.kind === "sense.at_label") {
      return `stage.at_label(${JSON.stringify(node.inputs?.label ?? "")})`;
    }
    if (node.kind === "sense.not_at_label") {
      return `not stage.at_label(${JSON.stringify(node.inputs?.label ?? "")})`;
    }
    return "?";
  }

  // 「重复执行直到」在 Python 里是 while not 条件：条件自带「不」时折回肯定式，
  // 免得孩子看到 while not not ...。编译器按同一条规则输出执行源码。
  function untilCondition(node) {
    const text = condition(node);
    return text.startsWith("not ") ? text.slice(4) : `not ${text}`;
  }

  function chain(node, indent) {
    let current = node;
    let guard = 0;
    while (current && guard < CHAIN_GUARD) {
      guard += 1;
      const pad = "    ".repeat(indent);
      if (current.kind === "event.start") {
        lines.push(`${pad}pass  # 当开始`);
      } else if (["control.repeat", "control.repeat_until", "control.if", "control.else"].includes(current.kind)) {
        let hasOwnPass = false;
        if (current.kind === "control.repeat") {
          repeatSeq += 1;
          lines.push(`${pad}for _repeat_${repeatSeq} in range(${numberInputValue(current.inputs?.times) ?? 0}):`);
        } else if (current.kind === "control.repeat_until") {
          lines.push(`${pad}while ${untilCondition(current.inputs?.condition)}:`);
        } else if (current.kind === "control.if") {
          lines.push(`${pad}if ${condition(current.inputs?.condition)}:`);
        } else {
          lines.push(`${pad}else:`);
          // 「否则」的头部不是可跟踪的 Python 指令：编译器用 pass 作为单步入口，
          // 这里照抄，孩子单步时停的正是这一行。
          lines.push(`${pad}    pass`);
          hasOwnPass = true;
        }
        if (current.body?.length) {
          for (const child of current.body) {
            chain(child, indent + 1);
          }
        } else if (!hasOwnPass) {
          lines.push(`${pad}    pass`);
        }
      } else if (current.kind === "motion.move") {
        lines.push(`${pad}stage.move(${numberInputValue(current.inputs?.steps) ?? 1})`);
      } else if (current.kind === "motion.turn_left") {
        lines.push(`${pad}stage.turn_left(${numberInputValue(current.inputs?.degrees) ?? 90})`);
      } else if (current.kind === "motion.turn_right") {
        lines.push(`${pad}stage.turn_right(${numberInputValue(current.inputs?.degrees) ?? 90})`);
      } else if (current.kind === "motion.face") {
        lines.push(`${pad}stage.face(${numberInputValue(current.inputs?.degrees) ?? 0})`);
      } else if (current.kind === "look.say") {
        lines.push(`${pad}stage.say(${JSON.stringify(current.inputs?.text ?? "")})`);
      } else if (current.kind === "text.print") {
        lines.push(`${pad}print(${expression(current.inputs?.value)})`);
      } else {
        lines.push(`${pad}# ${definitions?.get?.(current.kind)?.displayName || "未知积木"}`);
      }
      current = current.next;
    }
  }

  for (const script of roots) {
    chain(script, 0);
  }
  return `${lines.join("\n")}\n`;
}
