import { Link, useLocation } from "react-router-dom";

// Top navigation bar shared by both views (ported from the Stitch mockup).
export default function Brand({ onNewConversation }) {
  const { pathname } = useLocation();

  return (
    <header className="bg-surface border-b border-outline-variant flex justify-between items-center px-6 w-full h-14 z-30 shrink-0">
      <div className="flex items-center gap-8">
        <h1 className="text-[20px] leading-7 font-bold text-primary">SupportCopilot</h1>
        <nav className="hidden md:flex items-center gap-6">
          <NavLink to="/customer" active={pathname === "/customer"}>Customer</NavLink>
          <NavLink to="/admin" active={pathname === "/admin"}>Admin</NavLink>
        </nav>
      </div>

      <button
        onClick={onNewConversation}
        className="bg-primary hover:opacity-90 text-on-primary px-4 py-2 rounded-lg text-sm flex items-center gap-2 transition-all active:scale-95"
      >
        <span className="material-symbols-outlined text-[20px]">add</span>
        New conversation
      </button>
    </header>
  );
}

function NavLink({ to, active, children }) {
  return active ? (
    <Link
      to={to}
      className="text-primary font-bold border-b-2 border-primary pb-1 text-sm"
    >
      {children}
    </Link>
  ) : (
    <Link
      to={to}
      className="text-on-surface-variant hover:bg-surface-container transition-colors text-sm px-2 py-1 rounded"
    >
      {children}
    </Link>
  );
}
