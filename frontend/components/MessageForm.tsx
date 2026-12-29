"use client";

import { SendHorizontal } from "lucide-react";
import type { KeyboardEvent } from "react";

type Props = {
  draft: string;
  isBusy: boolean;
  onChange: (draft: string) => void;
  onSend: () => void;
};

export default function MessageForm({ draft, isBusy, onChange, onSend }: Props) {
  function sendOnEnter(event: KeyboardEvent<HTMLTextAreaElement>) {
    const isPlainEnter = event.key === "Enter" && !event.shiftKey;
    if (isPlainEnter && !event.nativeEvent.isComposing) {
      event.preventDefault();
      onSend();
    }
  }

  return (
    <form
      onSubmit={(event) => {
        event.preventDefault();
        onSend();
      }}
      className="flex items-end gap-2 bg-gray-100 p-3"
    >
      <textarea
        aria-label="Message"
        placeholder="Type a message"
        rows={1}
        maxLength={4000}
        value={draft}
        onChange={(event) => onChange(event.target.value)}
        onKeyDown={sendOnEnter}
        className="field-sizing-content max-h-32 min-w-0 flex-1 resize-none rounded-2xl bg-white px-4 py-2.5 text-base"
      />
      <button
        disabled={isBusy || !draft.trim()}
        aria-label="Send"
        title="Send"
        className="flex size-11 shrink-0 items-center justify-center rounded-full bg-action text-white disabled:opacity-60"
      >
        <SendHorizontal aria-hidden size={20} />
      </button>
    </form>
  );
}
