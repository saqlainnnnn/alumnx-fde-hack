"use client";

import { useRouter } from "next/navigation";
import { type FormEvent, useState } from "react";
import { signIn, signUp } from "@/lib/api";

const FIELD_STYLE = "mt-1 w-full rounded-lg border border-gray-500 px-3 py-2 text-base";

export default function SignInPage() {
  const router = useRouter();
  const [isNew, setIsNew] = useState(false);
  const [error, setError] = useState("");
  const [isBusy, setIsBusy] = useState(false);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const email = String(form.get("email"));
    const password = String(form.get("password"));
    setError("");
    setIsBusy(true);
    try {
      if (isNew) {
        await signUp(email, password);
      } else {
        await signIn(email, password);
      }
      router.replace("/");
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Please try again.");
      setIsBusy(false);
    }
  }

  const action = isNew ? "Create account" : "Sign in";

  return (
    <main className="flex min-h-dvh items-center justify-center p-4">
      <form onSubmit={submit} className="w-full max-w-sm rounded-2xl bg-white p-6 shadow-lg">
        <h1 className="text-2xl font-semibold text-header">Alumnx Agent</h1>
        <p className="mt-1 text-muted">Ask about Alumnx programs and find matching jobs.</p>

        <label className="mt-6 block font-medium">
          Email
          <input name="email" type="email" autoComplete="email" required className={FIELD_STYLE} />
        </label>
        <label className="mt-4 block font-medium">
          Password
          <input
            name="password"
            type="password"
            autoComplete={isNew ? "new-password" : "current-password"}
            minLength={8}
            maxLength={128}
            required
            className={FIELD_STYLE}
          />
        </label>
        {isNew && (
          <p className="mt-4 rounded-lg bg-amber-50 p-3 text-sm">
            At least 8 characters for your password. The Alumnx team can read chats to improve this
            service. Resume files and the details taken from them are hidden from the team, but
            anything you type in a message is not.
          </p>
        )}
        {error && (
          <p role="alert" className="mt-4 text-red-700">
            {error}
          </p>
        )}

        <button
          disabled={isBusy}
          className="mt-6 w-full rounded-lg bg-action py-2.5 font-semibold text-white disabled:opacity-60"
        >
          {isBusy ? "Please wait..." : action}
        </button>
        <button
          type="button"
          onClick={() => {
            setIsNew(!isNew);
            setError("");
          }}
          className="mt-4 w-full text-action underline"
        >
          {isNew ? "I already have an account" : "Create a new account"}
        </button>
      </form>
    </main>
  );
}
