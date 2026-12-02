/** 零依赖静态扫描：未定义引用回归 + 关键 DOM 契约。
 *  DOM 契约从 frontend/js/composition/domIds.js 推导：main.js 要查的每个 id
 *  都必须存在于 index.html 且唯一。改动界面只改那一份清单，本文件不另抄一份。 */
import { readdirSync, readFileSync, statSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

import { DOM_IDS } from "../frontend/js/composition/domIds.js";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const target = path.join(root, "frontend", "js");
const files = [];

function walk(directory) {
  for (const entry of readdirSync(directory)) {
    const full = path.join(directory, entry);
    const stat = statSync(full);
    if (stat.isDirectory()) {
      walk(full);
    } else if (entry.endsWith(".js")) {
      files.push(full);
    }
  }
}

walk(target);

const pattern = /(^|[^\w$.])void\s+([A-Za-z_$][\w$]*)\s*;/;
let hits = 0;
for (const file of files) {
  const source = readFileSync(file, "utf-8");
  const lines = source.split(/\r?\n/);
  lines.forEach((line, index) => {
    if (pattern.test(line)) {
      hits += 1;
      process.stderr.write(`${path.relative(root, file)}:${index + 1}: ${line.trim()}\n`);
    }
  });
  for (const token of ["skippedTaskIds", "skippedTasks", "skipTask", "createSkipRecorder", "task-list-panel", "task-list-trigger", "summary-skipped"]) {
    if (source.includes(token)) {
      hits += 1;
      process.stderr.write(`${path.relative(root, file)}: forbidden token "${token}" must be removed\n`);
    }
  }
}

const html = readFileSync(path.join(root, "frontend", "index.html"), "utf-8");
const idPattern = /\sid\s*=\s*"([^"]+)"/g;
const idCounts = new Map();
let match = idPattern.exec(html);
while (match) {
  idCounts.set(match[1], (idCounts.get(match[1]) || 0) + 1);
  match = idPattern.exec(html);
}

for (const id of DOM_IDS) {
  const count = idCounts.get(id) || 0;
  if (count === 0) {
    hits += 1;
    process.stderr.write(`frontend/index.html: missing required id "${id}"\n`);
  } else if (count > 1) {
    hits += 1;
    process.stderr.write(`frontend/index.html: duplicated id "${id}" (${count})\n`);
  }
}

for (const [id, count] of idCounts) {
  if (count > 1) {
    hits += 1;
    process.stderr.write(`frontend/index.html: duplicated id "${id}" (${count})\n`);
  }
}

const FORBIDDEN_IDS = [
  "task-list-trigger", "task-list-panel", "learning-objectives-panel", "other-themes-panel", "summary-skipped",
  // 0.8.0 的“提示式”辅导面板已并入对话面板，不得回流第二套辅导 UI。
  "tutor-legacy", "tutor-message", "tutor-detail", "tutor-input", "tutor-submit",
  // 工作台只服务一个学生、改动默认存草稿，不再有档案入口与保存状态条。
  "student-controls", "student-select", "student-dialog", "student-form", "student-name",
  "student-create", "student-save", "student-cancel", "save-state",
];
for (const id of FORBIDDEN_IDS) {
  if (idCounts.has(id)) {
    hits += 1;
    process.stderr.write(`frontend/index.html: forbidden id "${id}" must be removed\n`);
  }
}
const FORBIDDEN_TOKENS = [
  'data-panel-trigger="taskList"',
  'data-panel-trigger="learningObjectives"',
  'data-panel-trigger="otherThemes"',
  'data-choice="skip"',
  "其他任务",
  "后续主题",
  "先跳过",
  "看看跳过的任务",
  "先跳过的任务",
];
for (const token of FORBIDDEN_TOKENS) {
  if (html.includes(token)) {
    hits += 1;
    process.stderr.write(`frontend/index.html: forbidden token "${token}" must be removed\n`);
  }
}

// 语音控件在配置可用前显示为不可用，并使用独立的按钮与可访问名称。
const speechActionsLine = html.match(/<div[^>]*class="tutor-speech-actions"[^>]*>/)?.[0] ?? "";
const speechNoteLine = (html.match(/<p[^>]*id="tutor-speech-note"[^>]*>/) || [])[0] || "";
if (!speechActionsLine || speechActionsLine.includes("hidden")) {
  hits += 1;
  process.stderr.write(`frontend/index.html: speech actions must be visible before configuration\n`);
}
for (const [id, label] of [["tutor-speech-button", "听写"], ["tutor-voice-button", "语音对话"]]) {
  const tag = html.match(new RegExp(`<button[^>]*id="${id}"[^>]*>`))?.[0] ?? "";
  for (const attribute of [`aria-label="${label}"`, 'aria-pressed="false"', 'aria-disabled="true"', 'type="button"']) {
    if (!tag.includes(attribute)) {
      hits += 1;
      process.stderr.write(`frontend/index.html: ${id} must expose ${attribute}\n`);
    }
  }
}
if (!speechNoteLine.includes("aria-live")) {
  hits += 1;
  process.stderr.write(`frontend/index.html: speech note must be an aria-live region\n`);
}
if (!speechNoteLine.includes("hidden")) {
  hits += 1;
  process.stderr.write(`frontend/index.html: speech note must default to hidden\n`);
}
if (!/maxlength="300"/.test(html)) {
  hits += 1;
  process.stderr.write(`frontend/index.html: composer maxlength=300 contract violated\n`);
}

if (hits > 0) {
  process.stderr.write(`JS-STATIC-CHECK FAILED: ${hits} hit(s)\n`);
  process.exitCode = 1;
} else {
  console.log("JS-STATIC-CHECK PASSED");
}
