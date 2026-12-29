"use client";

import { useEffect, useRef } from "react";

type Props = { title: string; onCancel: () => void; onConfirm: () => void };

export default function DeleteDialog({ title, onCancel, onConfirm }: Props) {
  const dialog = useRef<HTMLDialogElement>(null);

  useEffect(() => {
    dialog.current?.showModal();
  }, []);

  return (
    <dialog
      ref={dialog}
      onClose={onCancel}
      aria-labelledby="delete-heading"
      className="m-auto w-[calc(100%-2rem)] max-w-sm rounded-2xl p-6 shadow-xl backdrop:bg-black/50"
    >
      <h2 id="delete-heading" className="text-lg font-semibold">
        Delete this chat?
      </h2>
      <p className="mt-2 wrap-anywhere text-muted">
        &quot;{title}&quot; and all its messages will be deleted for good.
      </p>
      <div className="mt-6 flex justify-end gap-3">
        <button onClick={onCancel} className="rounded-lg px-4 py-2 font-medium text-action">
          Cancel
        </button>
        <button onClick={onConfirm} className="rounded-lg bg-red-700 px-4 py-2 font-semibold text-white">
          Delete
        </button>
      </div>
    </dialog>
  );
}
