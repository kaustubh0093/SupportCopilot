import { useState, useEffect, useCallback, useRef } from "react";
import ChatPanel from "../components/ChatPanel.jsx";
import Brand from "../components/Brand.jsx";
import { getNotifications } from "../lib/api.js";
import { useChatStore } from "../lib/chatStore.jsx";

const EXAMPLES = [
  "What plan am I on?",
  "Show my invoices",
  "How do I reset my password?",
  "I want a refund",
];

export default function CustomerView() {
  const store = useChatStore();
  const [customerId, setCustomerId] = useState("cust-0003");
  const [preset, setPreset] = useState(null); // {text, key} pushed into composer
  const [notices, setNotices] = useState([]);
  const dismissedRef = useRef(new Set());

  const poll = useCallback(async () => {
    if (!customerId) return;
    const data = await getNotifications(customerId, false);
    const items = (data.notifications || []).filter((n) => !dismissedRef.current.has(n.id));
    if (items.length) setNotices(items);
  }, [customerId]);

  useEffect(() => {
    setNotices([]);
    dismissedRef.current = new Set();
    poll();
    const t = setInterval(poll, 5000);
    return () => clearInterval(t);
  }, [poll]);

  function dismiss(id) {
    dismissedRef.current.add(id);
    setNotices((n) => n.filter((x) => x.id !== id));
  }

  function copyId() {
    navigator.clipboard?.writeText(customerId).catch(() => {});
  }

  return (
    <div className="h-screen flex flex-col overflow-hidden">
      <Brand onNewConversation={() => store.reset("customer")} />

      <div className="flex flex-1 overflow-hidden relative">
        {/* Sidebar */}
        <aside className="w-[280px] bg-surface border-r border-outline-variant flex-col py-6 hidden md:flex shrink-0">
          <div className="px-6 space-y-6">
            <div className="space-y-2">
              <label className="text-[12px] font-semibold tracking-wide text-on-surface-variant uppercase">
                Your customer ID
              </label>
              <div className="relative">
                <input
                  value={customerId}
                  onChange={(e) => setCustomerId(e.target.value)}
                  className="w-full bg-surface-container-low border border-outline-variant rounded-lg px-4 py-2 text-sm focus:ring-2 focus:ring-primary outline-none"
                />
                <button
                  onClick={copyId}
                  className="absolute right-2 top-1/2 -translate-y-1/2 text-on-surface-variant hover:text-primary transition-colors"
                  title="Copy"
                >
                  <span className="material-symbols-outlined text-[18px]">content_copy</span>
                </button>
              </div>
            </div>

            <div className="space-y-2 pt-2">
              <label className="text-[12px] font-semibold tracking-wide text-on-surface-variant uppercase">
                Try asking
              </label>
              <div className="flex flex-wrap gap-2">
                {EXAMPLES.map((e) => (
                  <button
                    key={e}
                    onClick={() => setPreset({ text: e, key: Math.random() })}
                    className="px-3 py-1.5 bg-primary-fixed text-on-primary-fixed rounded-full text-sm hover:bg-primary-container hover:text-on-primary-container transition-all text-left"
                  >
                    {e}
                  </button>
                ))}
              </div>
            </div>
          </div>
        </aside>

        {/* Main */}
        <main className="flex-1 flex flex-col relative bg-[#F9FAFB] overflow-hidden">
          {/* Floating toasts */}
          <div className="absolute top-4 right-4 z-50 space-y-2 w-[320px]">
            {notices.map((n) => (
              <div
                key={n.id}
                className="toast-entrance relative bg-surface border border-outline-variant rounded-xl p-4 shadow-xl flex items-start gap-3"
              >
                <div className="w-1 absolute left-0 top-0 bottom-0 bg-primary rounded-l-xl" />
                <span className="material-symbols-outlined text-primary">check_circle</span>
                <p className="flex-1 text-[13px] text-on-surface">{n.message}</p>
                <button
                  onClick={() => dismiss(n.id)}
                  className="text-on-surface-variant hover:text-on-surface"
                >
                  <span className="material-symbols-outlined text-[18px]">close</span>
                </button>
              </div>
            ))}
          </div>

          <ChatPanel
            storeKey="customer"
            customerId={customerId}
            role="customer"
            presetInput={preset}
          />
        </main>
      </div>

      {/* Decorative background blobs */}
      <div className="fixed top-0 right-0 -z-10 w-[500px] h-[500px] bg-primary/5 rounded-full blur-[120px] pointer-events-none" />
      <div className="fixed bottom-0 left-0 -z-10 w-[400px] h-[400px] bg-secondary/5 rounded-full blur-[100px] pointer-events-none" />
    </div>
  );
}
