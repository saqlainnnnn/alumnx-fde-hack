"use client";

import { useEffect, useRef, useState } from "react";
import * as api from "@/lib/api";
import { formatDay } from "@/lib/dates";

type Props = {
  onClose: () => void;
  onResumeDeleted: () => void;
  explainError: (error: unknown) => string;
};

export default function MemoryDialog({ onClose, onResumeDeleted, explainError }: Props) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [memory, setMemory] = useState<api.Memory | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    dialog.current?.showModal();
    api
      .getMemory()
      .then(setMemory)
      .catch((caught) => setError(explainError(caught)));
  }, [explainError]);

  async function handleClearGoals() {
    setBusy(true);
    setError("");
    try {
      await api.clearGoals();
      setMemory((current) => (current ? { ...current, goals: [] } : current));
    } catch (caught) {
      setError(explainError(caught));
    } finally {
      setBusy(false);
    }
  }

  async function handleDeleteResume() {
    setBusy(true);
    setError("");
    try {
      await api.deleteResume();
      setMemory((current) => (current ? { ...current, resume: null } : current));
      onResumeDeleted();
    } catch (caught) {
      setError(explainError(caught));
    } finally {
      setBusy(false);
    }
  }

  async function handleClearAll() {
    setBusy(true);
    setError("");
    try {
      await api.clearMemory();
      setMemory({ goals: [], resume: null });
      onResumeDeleted();
    } catch (caught) {
      setError(explainError(caught));
    } finally {
      setBusy(false);
    }
  }

  const hasGoals = (memory?.goals.length ?? 0) > 0;
  const hasResume = memory?.resume !== null && memory?.resume !== undefined;

  return (
    <dialog
      ref={dialog}
      onClose={onClose}
      aria-labelledby="memory-heading"
      className="m-auto w-[calc(100%-2rem)] max-w-md rounded-2xl p-6 shadow-xl backdrop:bg-black/50"
    >
      <h2 id="memory-heading" className="text-lg font-semibold">
        Saved memory &amp; resume
      </h2>
      <p className="mt-1 text-sm text-muted">
        New chats remember only your stated goals and resume profile.
      </p>

      {error && (
        <p role="alert" className="mt-3 rounded-lg bg-red-50 p-3 text-sm text-red-800">
          {error}
        </p>
      )}

      {!memory && !error && <p className="mt-4 text-sm text-muted">Loading...</p>}

      {memory && (
        <div className="mt-4 space-y-5">
          <section>
            <div className="flex items-center justify-between">
              <h3 className="font-medium">Stated goals</h3>
              {hasGoals && (
                <button
                  onClick={handleClearGoals}
                  disabled={busy}
                  className="text-sm font-medium text-red-700 hover:underline disabled:opacity-50"
                >
                  Clear goals
                </button>
              )}
            </div>
            {hasGoals ? (
              <ul className="mt-1.5 list-disc space-y-1 pl-5 text-sm">
                {memory.goals.map((goal) => (
                  <li key={goal}>{goal}</li>
                ))}
              </ul>
            ) : (
              <p className="mt-1 text-sm text-muted">No goals saved yet.</p>
            )}
          </section>

          <section className="border-t border-gray-200 pt-4">
            <div className="flex items-center justify-between">
              <h3 className="font-medium">Resume profile</h3>
              {hasResume && (
                <button
                  onClick={handleDeleteResume}
                  disabled={busy}
                  className="text-sm font-medium text-red-700 hover:underline disabled:opacity-50"
                >
                  Delete resume
                </button>
              )}
            </div>
            {memory.resume ? (
              <div className="mt-2 space-y-2 text-sm">
                <p className="text-xs text-muted">
                  Saved {formatDay(memory.resume.created_at)} · auto-deleted after 30 days
                </p>
                {memory.resume.skills.length > 0 && (
                  <p>
                    <span className="font-medium">Skills:</span> {memory.resume.skills.join(", ")}
                  </p>
                )}
                {memory.resume.years_of_experience !== null && (
                  <p>
                    <span className="font-medium">Experience:</span>{" "}
                    {memory.resume.years_of_experience}{" "}
                    {memory.resume.years_of_experience === 1 ? "year" : "years"}
                  </p>
                )}
                {memory.resume.location && (
                  <p>
                    <span className="font-medium">Location:</span> {memory.resume.location}
                  </p>
                )}
                <p className="text-xs text-muted">
                  Deleting removes the resume text, profile, resume summaries, and job match
                  reasons. Job titles and portal links stay.
                </p>
              </div>
            ) : (
              <p className="mt-1 text-sm text-muted">No resume saved.</p>
            )}
          </section>
        </div>
      )}

      <div className="mt-6 flex items-center justify-end gap-3">
        {hasGoals && hasResume && (
          <button
            onClick={handleClearAll}
            disabled={busy}
            className="mr-auto text-sm font-medium text-red-700 hover:underline disabled:opacity-50"
          >
            Clear all
          </button>
        )}
        <button
          onClick={onClose}
          className="rounded-lg bg-action px-4 py-2 font-semibold text-white"
        >
          Done
        </button>
      </div>
    </dialog>
  );
}
