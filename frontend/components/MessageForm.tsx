"use client";

import { Paperclip, SendHorizontal } from "lucide-react";
import { useRef } from "react";
import type { ChangeEvent, KeyboardEvent } from "react";

type Props = {
  draft: string;
  isBusy: boolean;
  onChange: (draft: string) => void;
  onSend: () => void;
  onAttach: (file: File) => void;
};

export default function MessageForm({ draft, isBusy, onChange, onSend, onAttach }: Props) {
  const fileInput = useRef<HTMLInputElement>(null);

  function attach(event: ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0];
    // Cleared so the same file can be picked again after an error.
    event.target.value = "";
    if (file) onAttach(file);
  }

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
      <input
        ref={fileInput}
        type="file"
        accept=".pdf,.docx"
        aria-label="Resume file"
        onChange={attach}
        className="hidden"
      />
      <button
        type="button"
        disabled={isBusy}
        onClick={() => fileInput.current?.click()}
        aria-label="Attach resume"
        title="Attach resume (PDF or DOCX, up to 5 MB)"
        className="flex size-11 shrink-0 items-center justify-center rounded-full text-muted hover:bg-gray-200 disabled:opacity-60"
      >
        <Paperclip aria-hidden size={20} />
      </button>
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
