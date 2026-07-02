import { useState, useEffect, useCallback } from "react";
import ChatPanel from "../components/ChatPanel.jsx";
import Brand from "../components/Brand.jsx";
import { listApprovals, resolveApproval, searchCustomers } from "../lib/api.js";
import { useChatStore } from "../lib/chatStore.jsx";
import { humanizeAction, argRows } from "../lib/format.js";

export default function AdminView() {
  const store = useChatStore();
  const [adminId, setAdminId] = useState("admin");
  const [tab, setTab] = useState("chat");

  const [search, setSearch] = useState("");
  const [results, setResults] = useState([]);
  const [target, setTarget] = useState("");
  const [targetName, setTargetName] = useState("");

  useEffect(() => {
    if (!search.trim()) {
      setResults([]);
      return;
    }
    let active = true;
    const t = setTimeout(async () => {
      const data = await searchCustomers(search);
      if (active) setResults((data.customers || []).slice(0, 10));
    }, 300);
    return () => {
      active = false;
      clearTimeout(t);
    };
  }, [search]);

  function selectCustomer(c) {
    setTarget(c.id);
    setTargetName(c.name);
    setSearch("");
    setResults([]);
  }

  return (
    <div className="h-screen flex flex-col overflow-hidden">
      <Brand onNewConversation={() => store.reset("admin")} />

      <div className="flex flex-1 overflow-hidden">
        {/* Sidebar */}
        <aside className="w-[280px] bg-surface border-r border-outline-variant flex-col py-6 px-4 gap-6 overflow-y-auto custom-scrollbar hidden md:flex shrink-0">
          <div>
            <label className="block text-[12px] font-semibold tracking-wide text-on-surface-variant uppercase mb-2">
              Admin identity
            </label>
            <div className="relative">
              <span className="material-symbols-outlined absolute left-3 top-1/2 -translate-y-1/2 text-outline text-[20px]">
                badge
              </span>
              <input
                value={adminId}
                onChange={(e) => setAdminId(e.target.value)}
                className="w-full pl-10 pr-4 py-2 bg-white border border-outline-variant rounded-lg text-sm focus:ring-2 focus:ring-primary outline-none"
              />
            </div>
          </div>

          <div className="flex-1">
            <label className="block text-[12px] font-semibold tracking-wide text-on-surface-variant uppercase mb-2">
              Target customer
            </label>
            <div className="relative mb-3">
              <span className="material-symbols-outlined absolute left-3 top-1/2 -translate-y-1/2 text-outline text-[20px]">
                search
              </span>
              <input
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="Search by name..."
                className="w-full pl-10 pr-4 py-2 bg-white border border-outline-variant rounded-lg text-sm focus:ring-2 focus:ring-primary outline-none"
              />
            </div>

            <div className="space-y-2">
              {results.map((c) => (
                <button
                  key={c.id}
                  onClick={() => selectCustomer(c)}
                  className={
                    "w-full text-left p-3 rounded-xl flex flex-col gap-1 transition-all " +
                    (c.id === target
                      ? "bg-surface-container-high border border-primary/20"
                      : "bg-white border border-outline-variant hover:bg-surface-container")
                  }
                >
                  <div className="flex justify-between items-center">
                    <span className="font-bold text-on-surface text-sm">{c.name}</span>
                    <span className="bg-primary text-on-primary text-[10px] px-2 py-0.5 rounded-full font-bold uppercase">
                      {c.plan}
                    </span>
                  </div>
                  <div className="text-on-surface-variant text-[11px]">ID: {c.id}</div>
                </button>
              ))}
            </div>
          </div>

          {/* Manual target + active-session indicator */}
          <div className="space-y-3">
            <input
              value={target}
              onChange={(e) => {
                setTarget(e.target.value);
                setTargetName("");
              }}
              placeholder="Or type a customer ID"
              className="w-full px-4 py-2 bg-white border border-outline-variant rounded-lg text-sm focus:ring-2 focus:ring-primary outline-none"
            />
            {target && (
              <div className="p-4 bg-primary-container/10 border-l-4 border-primary rounded-r-lg">
                <p className="text-[11px] font-bold text-primary uppercase tracking-wider mb-1">
                  Active session
                </p>
                <p className="text-sm font-medium text-on-surface">
                  Acting on {targetName || target}
                </p>
              </div>
            )}
          </div>
        </aside>

        {/* Main */}
        <main className="flex-1 bg-surface-container-low flex flex-col overflow-hidden">
          {/* Tabs */}
          <div className="bg-white border-b border-outline-variant px-8 flex gap-8 shrink-0">
            <TabButton active={tab === "chat"} onClick={() => setTab("chat")} icon="chat" label="Chat" />
            <TabButton
              active={tab === "approvals"}
              onClick={() => setTab("approvals")}
              icon="lock"
              label="Approvals"
            />
          </div>

          {/* Both panels stay mounted; we toggle visibility so switching tabs
              never unmounts the chat (preserves scroll + any in-flight reply). */}
          <div className={tab === "chat" ? "flex-1 flex flex-col overflow-hidden" : "hidden"}>
            <ChatPanel
              storeKey="admin"
              customerId={adminId}
              role="admin"
              targetCustomerId={target || null}
              allowApprovals
            />
          </div>
          <div className={tab === "approvals" ? "flex-1 flex flex-col overflow-hidden" : "hidden"}>
            <ApprovalsTab />
          </div>
        </main>
      </div>
    </div>
  );
}

function TabButton({ active, onClick, icon, label }) {
  return (
    <button
      onClick={onClick}
      className={
        "py-4 border-b-2 flex items-center gap-2 transition-all " +
        (active
          ? "border-primary text-primary font-bold"
          : "border-transparent text-on-surface-variant font-medium hover:text-on-surface")
      }
    >
      <span className="material-symbols-outlined text-[20px]">{icon}</span>
      <span className="text-sm">{label}</span>
    </button>
  );
}

function ApprovalsTab() {
  const [approvals, setApprovals] = useState([]);
  const [loading, setLoading] = useState(false);
  const [toast, setToast] = useState(null); // { kind: "approve"|"reject", text }

  const refresh = useCallback(async () => {
    setLoading(true);
    const data = await listApprovals();
    setApprovals(data.approvals || []);
    setLoading(false);
  }, []);

  useEffect(() => {
    refresh();
  }, [refresh]);

  async function decide(id, decision) {
    const r = await resolveApproval(id, decision);
    // The backend runs the tool and returns its confirmation string in `result`
    // (e.g. "Account cust-0161 has been reactivated on the Pro plan…").
    if (r.status === "error") {
      setToast({ kind: "reject", text: r.message || "Something went wrong." });
    } else if (decision === "approve") {
      setToast({ kind: "approve", text: r.result || "Request approved." });
    } else {
      setToast({ kind: "reject", text: "Request rejected." });
    }
    refresh();
  }

  // Auto-dismiss the toast after a few seconds.
  useEffect(() => {
    if (!toast) return;
    const t = setTimeout(() => setToast(null), 5000);
    return () => clearTimeout(t);
  }, [toast]);

  return (
    <div className="flex-1 overflow-y-auto custom-scrollbar p-6 relative">
      {/* Success / failure toast after an approve/reject decision */}
      {toast && (
        <div
          className={
            "toast-entrance fixed bottom-6 right-6 z-50 w-80 bg-white shadow-xl rounded-xl border-l-4 p-4 flex items-start gap-3 " +
            (toast.kind === "approve" ? "border-success" : "border-error")
          }
        >
          <span
            className={
              "material-symbols-outlined " +
              (toast.kind === "approve" ? "text-success" : "text-error")
            }
          >
            {toast.kind === "approve" ? "check_circle" : "cancel"}
          </span>
          <div className="flex-1">
            <p className="font-bold text-on-surface text-sm">
              {toast.kind === "approve" ? "Action approved" : "Action rejected"}
            </p>
            <p className="text-on-surface-variant text-[12px]">{toast.text}</p>
          </div>
          <button onClick={() => setToast(null)} className="text-on-surface-variant hover:text-on-surface">
            <span className="material-symbols-outlined text-[18px]">close</span>
          </button>
        </div>
      )}

      <div className="max-w-5xl mx-auto w-full">
        <div className="flex justify-between items-center mb-4">
          <h2 className="text-[20px] leading-7 font-bold text-on-surface">Pending Requests</h2>
          <button
            onClick={refresh}
            className="flex items-center gap-2 px-4 py-2 bg-white border border-outline-variant rounded-lg hover:bg-surface-container transition-colors text-sm font-medium"
          >
            <span className="material-symbols-outlined text-[20px]">refresh</span> Refresh
          </button>
        </div>

        {approvals.length === 0 && !loading && (
          <div className="bg-white rounded-2xl border border-outline-variant p-10 text-center text-on-surface-variant">
            🎉 No pending approvals.
          </div>
        )}

        <div className="grid grid-cols-1 xl:grid-cols-2 gap-6">
          {approvals.map((a) => (
            <div
              key={a.id}
              className="bg-white rounded-2xl border border-outline-variant p-6 shadow-sm flex flex-col gap-4"
            >
              <div className="flex items-center gap-3">
                <span className="bg-secondary-fixed text-on-secondary-fixed text-[11px] font-bold px-2 py-1 rounded">
                  #{a.id}
                </span>
                <div>
                  <h3 className="font-bold text-on-surface text-sm leading-tight">
                    {humanizeAction(a.action)}
                  </h3>
                  <p className="text-[11px] font-mono text-outline">{a.action}</p>
                </div>
              </div>

              <div className="grid grid-cols-2 gap-4 py-1">
                <div>
                  <p className="text-[11px] font-bold text-outline uppercase">Customer</p>
                  <p className="text-sm text-on-surface">{a.customer_id}</p>
                </div>
                <div>
                  <p className="text-[11px] font-bold text-outline uppercase">Requested by</p>
                  <p className="text-sm text-on-surface">{a.requested_by}</p>
                </div>
              </div>

              <div>
                <p className="text-[11px] font-bold text-outline uppercase mb-2">Details</p>
                {argRows(a.args).length > 0 ? (
                  <div className="bg-surface-container-lowest rounded-xl border border-outline-variant divide-y divide-outline-variant/60 overflow-hidden">
                    {argRows(a.args).map((row) => (
                      <div key={row.label} className="flex justify-between gap-4 px-4 py-2.5">
                        <span className="text-[13px] text-on-surface-variant">{row.label}</span>
                        <span className="text-[13px] font-medium text-on-surface text-right break-words">
                          {row.value}
                        </span>
                      </div>
                    ))}
                  </div>
                ) : (
                  <div className="bg-surface-container-lowest px-4 py-3 rounded-xl text-[13px] text-on-surface-variant border border-outline-variant">
                    This action takes no parameters — nothing to configure.
                  </div>
                )}
              </div>

              <div className="flex gap-3 mt-1">
                <button
                  onClick={() => decide(a.id, "approve")}
                  className="flex-1 bg-success text-white py-2 rounded-lg font-bold text-sm hover:bg-green-600 transition-colors"
                >
                  Approve
                </button>
                <button
                  onClick={() => decide(a.id, "reject")}
                  className="flex-1 border border-outline-variant text-on-surface-variant py-2 rounded-lg font-bold text-sm hover:bg-surface-container transition-colors"
                >
                  Reject
                </button>
              </div>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
