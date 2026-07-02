import { createContext, useContext, useState, useCallback } from "react";
import { newThreadId } from "./thread.js";

// A tiny in-memory store that lives ABOVE the routes, so each role's chat
// (history + pending interrupt + thread id) survives switching between the
// Customer/Admin routes and the Chat/Approvals tabs. Both would otherwise
// unmount ChatPanel and lose its local state.
//
// State is per role key ("customer" | "admin"). It is intentionally NOT
// persisted to storage — a full page refresh starts fresh.

const ChatStoreContext = createContext(null);

function blankBucket() {
  return { history: [], pending: null, threadId: newThreadId() };
}

export function ChatStoreProvider({ children }) {
  const [buckets, setBuckets] = useState({
    customer: blankBucket(),
    admin: blankBucket(),
  });

  const get = useCallback((role) => buckets[role], [buckets]);

  // Merge a partial update into one role's bucket.
  const patch = useCallback((role, updater) => {
    setBuckets((prev) => {
      const cur = prev[role];
      const next = typeof updater === "function" ? updater(cur) : updater;
      return { ...prev, [role]: { ...cur, ...next } };
    });
  }, []);

  // Start a brand-new conversation for a role (new thread, cleared history).
  const reset = useCallback((role) => {
    setBuckets((prev) => ({ ...prev, [role]: blankBucket() }));
  }, []);

  return (
    <ChatStoreContext.Provider value={{ get, patch, reset }}>
      {children}
    </ChatStoreContext.Provider>
  );
}

export function useChatStore() {
  const ctx = useContext(ChatStoreContext);
  if (!ctx) throw new Error("useChatStore must be used within ChatStoreProvider");
  return ctx;
}
