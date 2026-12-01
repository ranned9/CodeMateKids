/** RP-NF-09 + DW-NF-07 + RE-NF-07：课堂可见文案不得残留预测、走六步或示例类关键词。 */
import assert from "node:assert/strict";
import { readFileSync, readdirSync, statSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const PREDICTION_KEYWORDS = ["先猜", "猜一猜", "猜对啦", "再猜一次", "猜想", "预测"];
const WALK_KEYWORDS = ["走六步", "小海龟走六步", "走 6 步", "再走 6 步", "累计走 6 步", "变式为 6 步"];
const EXAMPLE_KEYWORDS = ["换个例子", "局部示例", "举个别的例子"];
const INTERNAL = [/prediction_mismatch/g, /predictionQuestion/g, /predictionMatch/g, /predictionValue/g, /predictionId/g, /predictionIds/g, /prediction/g, /predict/g];
const PREDICTION_FILES = [
  "frontend/index.html",
  "content/demo-loop/course.json",
  "content/demo-loop/tutor.replies.json",
  "backend/tutor/mock.py",
  "backend/tutor/classroom.py",
];
const EXAMPLE_FILES = [
  ...PREDICTION_FILES,
  "frontend/js/views/tutor.js",
];

function listFiles(directory, extensions) {
  return readdirSync(directory).flatMap((name) => {
    if (name.startsWith("backup-")) {
      return [];
    }
    const full = path.join(directory, name);
    if (statSync(full).isDirectory()) {
      return listFiles(full, extensions);
    }
    return extensions.some((extension) => name.endsWith(extension)) ? [full] : [];
  });
}

function scan(files, keywords, label) {
  let hits = 0;
  for (const file of files) {
    let source = readFileSync(file, "utf-8");
    for (const pattern of INTERNAL) {
      source = source.replace(pattern, "");
    }
    source.split(/\r?\n/).forEach((line, index) => {
      for (const keyword of keywords) {
        if (line.includes(keyword)) {
          hits += 1;
          process.stderr.write(`${path.relative(root, file)}:${index + 1}: ${keyword} -> ${line.trim()}\n`);
        }
      }
    });
  }
  assert.equal(hits, 0, `${label}命中 ${hits} 处`);
}

scan(PREDICTION_FILES.map((file) => path.join(root, file)), PREDICTION_KEYWORDS, "预测类可见文案");
scan(EXAMPLE_FILES.map((file) => path.join(root, file)), EXAMPLE_KEYWORDS, "示例类可见文案");

const walkFiles = [
  path.join(root, "README.md"),
  ...listFiles(path.join(root, "docs"), [".md"]),
  ...listFiles(path.join(root, "mockups"), [".html"]),
  ...PREDICTION_FILES.map((file) => path.join(root, file)),
];
scan(walkFiles, WALK_KEYWORDS, "「走六步」相关文案");

const course = JSON.parse(readFileSync(path.join(root, "content/demo-loop/course.json"), "utf-8"));
const version = course.contentVersion.split(".").map(Number);
const baseline = [1, 4, 2];
const newer = version[0] > baseline[0]
  || (version[0] === baseline[0] && version[1] > baseline[1])
  || (version[0] === baseline[0] && version[1] === baseline[1] && version[2] > baseline[2]);
assert.equal(newer, true, `contentVersion ${course.contentVersion} 必须高于 1.4.2`);
console.log("JS-TEXT-RESIDUE-CHECK PASSED");