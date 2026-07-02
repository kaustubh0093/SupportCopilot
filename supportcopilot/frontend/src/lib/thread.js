// Generate a short thread id matching the backend's "thread-xxxxxxxx" style.
export function newThreadId() {
  return `thread-${Math.random().toString(16).slice(2, 10)}`;
}
