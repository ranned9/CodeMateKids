/** 全局前端状态与订阅。 */

export const state = {
  schema: null,
  blocksByKind: new Map(),
  rejectedKinds: [],
  startup: null,
  course: null,
  tasks: new Map(),
  activeTaskId: null,
  root: null,
  dirty: false,
  programRevision: 0,
  phase: "idle",
  selectedBlockId: null,
  runningBlockId: null,
  errorBlockId: null,
  invalidBlockIds: new Set(),
  lastResult: null,
  lastRunContext: null,
  lastResultOwnership: null,
  workspaceId: null,
  studentId: null,
  seenHintIds: [],
  learningRunRequestId: null,

  runIssue: "",
  lessonObservation: "",

  saveStateSaving: false,
  saveError: null,
  draftSavedRevision: null,
  draftSaveFailed: false,
  lastSavedRevision: 0,
  readonly: false,
  savedSnapshot: null, // 最近一次成功保存的副本：迟到的保存响应不得覆盖它
  pageVersion: 0,
  artifactTaskId: null,
  artifactSource: "task",
  contentVersion: null,
  runRecovery: null,
  readonlyReason: "",

  mainCompletedHint: false,
  modelConfigRevision: 0,
};

let listener = null;

/** @param {(reason:string)=>void} fn */
export function subscribe(fn) {
  listener = fn;
}

/** @param {string} reason */
export function notify(reason) {
  if (listener) {
    listener(reason);
  }
}

export function setPhase(phase) {
  state.phase = phase;
  notify("phase");
}
