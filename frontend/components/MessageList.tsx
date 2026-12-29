"use client";

import { Fragment, useLayoutEffect, useRef } from "react";
import MessageBubble from "@/components/MessageBubble";
import type { Message } from "@/lib/api";
import { formatDay } from "@/lib/dates";

const NEAR_BOTTOM = 150;

type Props = {
  messages: Message[];
  replyText: string | null;
  error: string;
  onRetry?: () => void;
  hasOlder: boolean;
  onLoadOlder: () => void;
};

// The cost of a question is shown on the last reply to it.
function usageForReply(messages: Message[], index: number) {
  const isLastReply = messages[index + 1]?.role !== "assistant";
  if (messages[index].role === "user" || !isLastReply) return undefined;
  return messages.slice(0, index).findLast((message) => message.role === "user")?.usage;
}

export default function MessageList(props: Props) {
  const { messages, replyText, error, onRetry, hasOlder, onLoadOlder } = props;
  const area = useRef<HTMLElement>(null);
  const previous = useRef({ firstId: 0, lastId: 0, height: 0 });
  const firstId = messages[0]?.id ?? 0;
  const lastMessage = messages.at(-1);
  const lastId = lastMessage?.id ?? 0;
  const lastIsMine = lastMessage?.role === "user";

  useLayoutEffect(() => {
    const element = area.current;
    if (!element) return;
    const before = previous.current;
    const addedOlder = before.lastId === lastId && firstId < before.firstId;
    const distanceBefore = before.height - element.scrollTop - element.clientHeight;
    const isFirstView = before.height === 0;
    const justSent = lastIsMine && before.lastId !== lastId;
    if (addedOlder) {
      // Keep the same message in view when older ones appear above it.
      element.scrollTop += element.scrollHeight - before.height;
    } else if (isFirstView || justSent || distanceBefore < NEAR_BOTTOM) {
      element.scrollTop = element.scrollHeight;
    }
    previous.current = { firstId, lastId, height: element.scrollHeight };
  }, [firstId, lastId, lastIsMine, replyText, error]);

  return (
    <section ref={area} aria-label="Messages" className="flex-1 overflow-y-auto p-4">
      <div className="flex flex-col gap-2">
        {hasOlder && (
          <button onClick={onLoadOlder} className="self-center rounded-full bg-white px-4 py-2 text-sm text-action shadow-sm">
            Load older messages
          </button>
        )}
        {messages.map((message, index) => {
          const day = formatDay(message.created_at);
          const isNewDay = index === 0 || day !== formatDay(messages[index - 1].created_at);
          return (
            <Fragment key={message.id}>
              {isNewDay && (
                <p className="self-center rounded-lg bg-white px-3 py-1 text-xs text-muted shadow-sm">{day}</p>
              )}
              <MessageBubble
                role={message.role}
                content={message.content}
                time={message.created_at}
                usage={usageForReply(messages, index)}
              />
            </Fragment>
          );
        })}
        {replyText !== null && <MessageBubble role="assistant" content={replyText || "Typing..."} />}
        {error && (
          <div className="flex flex-wrap items-center justify-center gap-3 self-center rounded-lg bg-red-50 px-3 py-2 text-red-800">
            <p role="alert">{error}</p>
            {onRetry && (
              <button onClick={onRetry} className="rounded-full bg-red-800 px-4 py-1.5 font-semibold text-white">
                Retry
              </button>
            )}
          </div>
        )}
      </div>
    </section>
  );
}
