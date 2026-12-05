/**
 * 标签页归属：同一个人开两个标签页时，运行槽、教学状态与证据按标签页隔离，
 * 学习档案（SQLite 记忆）仍然共用一份。
 *
 * 只用于区分内存态，不承担鉴权；服务端只认 `tab-<32 位十六进制>`。
 * 传递方式有意分成两条：普通请求带 `X-CMK-Tab-Id` 头；运行事件流走
 * `EventSource`，带不了自定义头，所以拼在 URL 的 `tab` 参数上。
 * 不能用 cookie：cookie 是整站共享的，后开的标签页会把先开的那个覆盖掉。
 */

const STORAGE_KEY = "cmk.tab";
const PATTERN = /^tab-[a-f0-9]{32}$/;

export const TAB_HEADER = "X-CMK-Tab-Id";

function randomHex(byteLength) {
  const bytes = new Uint8Array(byteLength);
  if (globalThis.crypto?.getRandomValues) {
    globalThis.crypto.getRandomValues(bytes);
  } else {
    for (let index = 0; index < bytes.length; index += 1) {
      bytes[index] = Math.floor(Math.random() * 256);
    }
  }
  return Array.from(bytes, (byte) => byte.toString(16).padStart(2, "0")).join("");
}

/** 进程内缓存：存储不可用时也要保证同一页面内的 id 稳定，否则运行会"查不到"。 */
let cachedTabId = null;

/** @returns {string|null} 已存在的标签页 id，没有或格式不对时为 null */
export function currentTabId() {
  if (cachedTabId) {
    return cachedTabId;
  }
  try {
    const stored = window.sessionStorage.getItem(STORAGE_KEY);
    if (PATTERN.test(stored || "")) {
      cachedTabId = stored;
      return cachedTabId;
    }
  } catch {
    return null;
  }
  return null;
}

/** 确保本标签页有 id（存 `sessionStorage`，同标签页刷新后不变）。 */
export function ensureTabId() {
  const existing = currentTabId();
  if (existing) {
    return existing;
  }
  const id = `tab-${randomHex(16)}`;
  cachedTabId = id;
  try {
    window.sessionStorage.setItem(STORAGE_KEY, id);
  } catch {
    // 隐私模式禁用存储：本页生命周期内仍用同一个 id，刷新才会换新。
  }
  return id;
}
