/**
 * 最近一次的真实运行：只活在当前标签页的 sessionStorage 里。
 *
 * 为什么不是 SQLite：学习档案的口径不变（本机只持久化匿名档案与跨题观察），
 * 这份快照只服务于「刷新页面后还能看到这次结果、还能回放」，关掉标签页就没了。
 * 判题与回放仍以服务端这次会话产出的结果为准；孩子重新运行会用新结果覆盖。
 */

export const LAST_RUN_KEY = "cmk.lastRun.v1";
export const LAST_RUN_VERSION = 1;

function storageOf(storage) {
  if (storage) {
    return storage;
  }
  try {
    if (typeof window !== "undefined" && window.sessionStorage) {
      return window.sessionStorage;
    }
  } catch {
    // 隐私模式下访问 sessionStorage 会抛错，继续看全局兜底。
  }
  try {
    return typeof sessionStorage === "undefined" ? null : sessionStorage;
  } catch {
    return null;
  }
}

function isSnapshot(value) {
  return Boolean(value)
    && typeof value === "object"
    && value.version === LAST_RUN_VERSION
    && typeof value.taskId === "string"
    && Boolean(value.taskId)
    && typeof value.requestId === "string"
    && Boolean(value.requestId)
    && typeof value.fingerprint === "string"
    && value.result !== null
    && typeof value.result === "object"
    && typeof value.result.status === "string";
}

export function createLastRunSnapshot({ taskId, contentVersion, workspaceId, requestId, fingerprint, result }) {
  return {
    version: LAST_RUN_VERSION,
    taskId,
    contentVersion: contentVersion ?? null,
    workspaceId: workspaceId ?? null,
    requestId,
    fingerprint,
    savedAt: new Date().toISOString(),
    result,
  };
}

/** 快照能不能接回当前画布：题、内容版本、积木指纹三项都要对上。 */
export function matchesLastRun(snapshot, { taskId, contentVersion, fingerprint }) {
  return isSnapshot(snapshot)
    && snapshot.taskId === taskId
    && (snapshot.contentVersion ?? null) === (contentVersion ?? null)
    && snapshot.fingerprint === fingerprint;
}

export function saveLastRun(snapshot, storage = null) {
  const target = storageOf(storage);
  if (!target || !isSnapshot(snapshot)) {
    return false;
  }
  try {
    target.setItem(LAST_RUN_KEY, JSON.stringify(snapshot));
    return true;
  } catch {
    // 配额满或隐私模式：静默放弃，刷新后只是看不到上次结果。
    return false;
  }
}

export function readLastRun(storage = null) {
  const target = storageOf(storage);
  if (!target) {
    return null;
  }
  try {
    const raw = target.getItem(LAST_RUN_KEY);
    const snapshot = raw ? JSON.parse(raw) : null;
    return isSnapshot(snapshot) ? snapshot : null;
  } catch {
    return null;
  }
}

export function clearLastRun(storage = null) {
  const target = storageOf(storage);
  if (!target) {
    return false;
  }
  try {
    target.removeItem(LAST_RUN_KEY);
    return true;
  } catch {
    return false;
  }
}
