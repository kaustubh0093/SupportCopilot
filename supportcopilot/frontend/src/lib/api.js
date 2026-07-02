// Thin client over the FastAPI backend. All calls go through the Vite proxy
// at /api/* -> http://localhost:8000, so these are same-origin in dev.

const BASE = "/api";

async function post(path, body) {
  try {
    const res = await fetch(`${BASE}${path}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    if (!res.ok) {
      return { status: "error", error: `HTTP ${res.status}` };
    }
    return await res.json();
  } catch (err) {
    return { status: "error", error: String(err) };
  }
}

async function get(path, params) {
  const qs = params ? `?${new URLSearchParams(params)}` : "";
  try {
    const res = await fetch(`${BASE}${path}${qs}`);
    if (!res.ok) return { error: `HTTP ${res.status}` };
    return await res.json();
  } catch (err) {
    return { error: String(err) };
  }
}

// --- endpoints -------------------------------------------------------------
export const sendChat = (payload) => post("/chat", payload);
export const resumeApproval = (payload) => post("/resume", payload);
export const listApprovals = () => get("/admin/approvals");
export const resolveApproval = (id, decision) =>
  post(`/admin/approvals/${id}`, { decision });
export const searchCustomers = (name) => get("/admin/customers", { name });
// consume=false: non-destructive peek so the banner can poll repeatedly.
export const getNotifications = (customerId, consume = false) =>
  get("/notifications", { customer_id: customerId, consume: String(consume) });
