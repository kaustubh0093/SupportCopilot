import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";

// A single chat message row (ported from the Stitch mockup).
// role: "user" | "assistant"
//
// Assistant replies arrive as Markdown (tables, **bold**, lists) from the LLM,
// so they're rendered through react-markdown. User messages are plain text.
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
          "p-4 max-w-[80%] text-sm leading-5 " +
          (isUser
            ? "bg-primary text-on-primary rounded-2xl rounded-tr-none shadow-md whitespace-pre-wrap"
            : "bg-white border border-outline-variant text-on-surface rounded-2xl rounded-tl-none shadow-sm overflow-hidden")
        }
      >
        {isUser ? text : <Markdown text={text} />}
      </div>
    </div>
  );
}

// Markdown renderer with themed elements. GFM enables tables & strikethrough.
function Markdown({ text }) {
  return (
    <div className="markdown-body">
      <ReactMarkdown
        remarkPlugins={[remarkGfm]}
        components={{
          p: (props) => <p className="mb-2 last:mb-0" {...props} />,
          strong: (props) => <strong className="font-semibold text-on-surface" {...props} />,
          ul: (props) => <ul className="list-disc pl-5 mb-2 space-y-0.5" {...props} />,
          ol: (props) => <ol className="list-decimal pl-5 mb-2 space-y-0.5" {...props} />,
          li: (props) => <li className="marker:text-outline" {...props} />,
          a: (props) => (
            <a className="text-primary underline hover:opacity-80" target="_blank" rel="noreferrer" {...props} />
          ),
          code: (props) => (
            <code className="bg-surface-container-lowest border border-outline-variant rounded px-1 py-0.5 text-[12px] font-mono" {...props} />
          ),
          // Tables — scroll horizontally on narrow bubbles.
          table: (props) => (
            <div className="overflow-x-auto my-2">
              <table className="w-full text-[13px] border border-outline-variant rounded-lg border-collapse" {...props} />
            </div>
          ),
          thead: (props) => <thead className="bg-surface-container" {...props} />,
          th: (props) => (
            <th className="text-left font-semibold px-3 py-2 border border-outline-variant" {...props} />
          ),
          td: (props) => <td className="px-3 py-2 border border-outline-variant" {...props} />,
        }}
      >
        {text}
      </ReactMarkdown>
    </div>
  );
}
