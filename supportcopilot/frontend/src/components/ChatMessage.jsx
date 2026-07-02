// A single chat message row (ported from the Stitch mockup).
// role: "user" | "assistant"
export default function ChatMessage({ role, text }) {
  const isUser = role === "user";

  return (
    <div className={`flex gap-4 ${isUser ? "flex-row-reverse" : ""}`}>
      <div
        className={
          "w-8 h-8 rounded-lg flex-shrink-0 flex items-center justify-center " +
          (isUser
            ? "bg-surface-container-highest text-on-surface-variant"
            : "bg-primary text-white shadow-sm")
        }
      >
        <span className="material-symbols-outlined text-[18px]">
          {isUser ? "person" : "smart_toy"}
        </span>
      </div>

      <div
        className={
          "p-4 max-w-[80%] text-sm leading-5 whitespace-pre-wrap " +
          (isUser
            ? "bg-primary text-on-primary rounded-2xl rounded-tr-none shadow-md"
            : "bg-white border border-outline-variant text-on-surface rounded-2xl rounded-tl-none shadow-sm")
        }
      >
        {text}
      </div>
    </div>
  );
}
