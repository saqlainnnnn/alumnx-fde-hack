import LinkedText from "@/components/LinkedText";
import UsageDetails from "@/components/UsageDetails";
import type { StageUsage } from "@/lib/api";
import { formatTime } from "@/lib/dates";

type Props = {
  role: "user" | "assistant";
  content: string;
  time?: string;
  usage?: StageUsage[];
};

export default function MessageBubble({ role, content, time, usage }: Props) {
  const isUser = role === "user";
  const side = isUser ? "self-end bg-sent" : "self-start bg-white";
  return (
    <div className={`max-w-[85%] rounded-lg px-3 py-2 shadow-sm sm:max-w-[70%] ${side}`}>
      <span className="sr-only">{isUser ? "You said:" : "Alumnx Agent said:"}</span>
      <p className="wrap-anywhere whitespace-pre-wrap">
        <LinkedText text={content} />
      </p>
      {time && <time className="mt-1 block text-right text-xs text-muted">{formatTime(time)}</time>}
      {usage && usage.length > 0 && (
        <div className="mt-1 border-t border-gray-200 pt-1">
          <UsageDetails usage={usage} />
        </div>
      )}
    </div>
  );
}
