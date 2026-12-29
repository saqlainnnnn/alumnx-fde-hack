type Props = { role: "user" | "assistant"; content: string; time?: string };

function formatTime(time: string): string {
  return new Date(time).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });
}

export default function MessageBubble({ role, content, time }: Props) {
  const isUser = role === "user";
  const side = isUser ? "self-end bg-sent" : "self-start bg-white";
  return (
    <div className={`max-w-[85%] rounded-lg px-3 py-2 shadow-sm sm:max-w-[70%] ${side}`}>
      <span className="sr-only">{isUser ? "You said:" : "Alumnx Agent said:"}</span>
      <p className="wrap-anywhere whitespace-pre-wrap">{content}</p>
      {time && <time className="mt-1 block text-right text-xs text-muted">{formatTime(time)}</time>}
    </div>
  );
}
