import { useState, useRef, useEffect } from "react";
import ChatMessage from "./ChatMessage.jsx";
import { sendChat, resumeApproval } from "../lib/api.js";
import { useChatStore } from "../lib/chatStore.jsx";

// Shared chat surface for both views (styled from the Stitch mockups).
//
// History + pending interrupt + threadId are read from the shared ChatStore
// (keyed by `storeKey`), so they PERSIST across route/tab switches that
// unmount this component. Only the transient composer input and the in-flight
// loading flag are local — losing a half-typed line on tab switch is fine.
//
// Props: storeKey ("customer" | "admin"), customerId, role, targetCustomerId,
//        allowApprovals, onBeforeSend, presetInput (a clicked suggestion chip)
export default function ChatPanel({
  storeKey,
  customerId,
  role,
  targetCustomerId = null,
  allowApprovals = false,
  onBeforeSend,
  presetInput,
}) {
  const store = useChatStore();
  const bucket = store.get(storeKey);
  const { history, pending, threadId } = bucket;

  const [input, setInput] = useState("");
  const [loading, setLoading] = useState(false);
  const scrollRef = useRef(null);

  const setHistory = (updater) =>
    store.patch(storeKey, (b) => ({
      history: typeof updater === "function" ? updater(b.history) : updater,
    }));
  const setPending = (value) => store.patch(storeKey, { pending: value });

  // Fill the composer when a suggestion chip is clicked upstream.
  useEffect(() => {
    if (presetInput?.text) setInput(presetInput.text);
  }, [presetInput]);

  useEffect(() => {
    scrollRef.current?.scrollTo({ top: scrollRef.current.scrollHeight, behavior: "smooth" });
  }, [history, pending, loading]);

  function applyResponse(data) {
    if (data.status === "approval_required") {
      setPending(data.interrupt);
    } else if (data.status === "answer") {
      setHistory((h) => [...h, { role: "assistant", text: data.answer }]);
    } else if (data.status === "error") {
      setHistory((h) => [...h, { role: "assistant", text: `⚠️ Backend error: ${data.error}` }]);
    }
  }

  async function submit() {
    const text = input.trim();
    if (!text || loading) return;
    onBeforeSend?.();
    setInput("");
    setHistory((h) => [...h, { role: "user", text }]);
    setLoading(true);
    const data = await sendChat({
      thread_id: threadId,
      customer_id: customerId,
      role,
      target_customer_id: targetCustomerId,
      message: text,
    });
    setLoading(false);
    applyResponse(data);
  }

  async function decide(decision) {
    const payload = {
      thread_id: threadId,
      customer_id: customerId,
      role,
      target_customer_id: targetCustomerId,
      decision,
    };
    if (pending && "amount" in pending) payload.amount = pending.amount;
    setPending(null);
    setLoading(true);
    const data = await resumeApproval(payload);
    setLoading(false);
    applyResponse(data);
  }

  return (
    <div className="flex flex-col h-full">
      <div ref={scrollRef} className="flex-1 overflow-y-auto custom-scrollbar p-6">
        <div className="max-w-4xl mx-auto w-full space-y-6">
          {history.length === 0 && !pending && !loading && (
            <div className="flex flex-col items-center justify-center pt-20 text-center space-y-4 opacity-80">
              <div className="w-16 h-16 bg-primary-container text-on-primary-container rounded-2xl flex items-center justify-center shadow-lg">
                <span className="material-symbols-outlined text-[32px]">bolt</span>
              </div>
              <div>
                <h2 className="text-[20px] leading-7 font-semibold text-on-surface">How can we help?</h2>
                <p className="text-on-surface-variant text-sm">AI-powered support for your account needs.</p>
              </div>
            </div>
          )}

          {history.map((m, i) => (
            <ChatMessage key={i} role={m.role} text={m.text} />
          ))}

          {/* Inline approval card — admin only. */}
          {pending && allowApprovals && (
            <div className="ml-12 border-2 border-primary-container bg-white rounded-2xl overflow-hidden shadow-md max-w-[420px]">
              <div className="bg-primary-container/10 px-4 py-3 border-b border-primary-container/20 flex items-center gap-2">
                <span className="material-symbols-outlined text-primary">security</span>
                <span className="font-bold text-primary text-sm">Admin Approval Required</span>
              </div>
              <div className="p-4 space-y-4">
                {pending.action && (
                  <div>
                    <p className="text-[11px] font-bold text-outline uppercase">Action</p>
                    <p className="font-mono text-sm text-on-surface font-bold">{pending.action}</p>
                  </div>
                )}
                <div>
                  <p className="text-[11px] font-bold text-outline uppercase">Description</p>
                  <p className="text-sm text-on-surface">{pending.prompt || "Approve this action?"}</p>
                </div>
                <div className="flex gap-3 pt-1">
                  <button
                    onClick={() => decide("approve")}
                    className="flex-1 bg-success hover:bg-green-600 text-white py-2 rounded-lg font-bold text-sm transition-colors flex items-center justify-center gap-2"
                  >
                    <span className="material-symbols-outlined text-[18px]">check_circle</span> Approve
                  </button>
                  <button
                    onClick={() => decide("reject")}
                    className="flex-1 bg-error hover:bg-red-700 text-white py-2 rounded-lg font-bold text-sm transition-colors flex items-center justify-center gap-2"
                  >
                    <span className="material-symbols-outlined text-[18px]">cancel</span> Reject
                  </button>
                </div>
              </div>
            </div>
          )}

          {/* Typing indicator */}
          {loading && (
            <div className="flex items-center gap-3">
              <div className="w-8 h-8 rounded-lg bg-surface-container-highest flex items-center justify-center shrink-0">
                <span className="material-symbols-outlined text-on-surface-variant text-[18px]">smart_toy</span>
              </div>
              <div className="flex gap-1.5 px-4 py-3 bg-white border border-outline-variant rounded-2xl">
                <div className="w-2 h-2 bg-primary rounded-full typing-dot" />
                <div className="w-2 h-2 bg-primary rounded-full typing-dot" />
                <div className="w-2 h-2 bg-primary rounded-full typing-dot" />
              </div>
            </div>
          )}
        </div>
      </div>

      {/* Composer */}
      <div className="p-6 pt-0">
        <div className="max-w-4xl mx-auto">
          <div className="glass-panel border border-outline-variant rounded-2xl p-2 shadow-2xl flex items-center gap-2">
            <input
              value={input}
              onChange={(e) => setInput(e.target.value)}
              onKeyDown={(e) => e.key === "Enter" && submit()}
              disabled={loading || (!!pending && allowApprovals)}
              placeholder="Type your message..."
              className="flex-1 bg-transparent border-none focus:ring-0 focus:outline-none text-sm px-3 py-3 disabled:opacity-50"
            />
            <button
              onClick={submit}
              disabled={loading || !input.trim()}
              className="bg-primary text-on-primary p-3 rounded-xl hover:opacity-90 transition-all active:scale-95 shadow-lg flex items-center justify-center disabled:opacity-40"
            >
              <span className="material-symbols-outlined">send</span>
            </button>
          </div>
          <p className="text-center text-[11px] text-on-surface-variant mt-3">
            SupportCopilot may use AI to generate responses. Check for accuracy.
          </p>
        </div>
      </div>
    </div>
  );
}
