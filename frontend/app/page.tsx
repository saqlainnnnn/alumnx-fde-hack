"use client";

import { useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import MessageBubble from "@/components/MessageBubble";
import MessageForm from "@/components/MessageForm";
import * as api from "@/lib/api";

async function loadLatestChat() {
  await api.checkSignedIn();
  const conversations = await api.listConversations();
  const conversation = conversations[0] ?? (await api.createConversation());
  const messages = await api.listMessages(conversation.id);
  return { conversationId: conversation.id, messages };
}

export default function ChatPage() {
  const router = useRouter();
  const [conversationId, setConversationId] = useState<string | null>(null);
  const [messages, setMessages] = useState<api.Message[]>([]);
  const [draft, setDraft] = useState("");
  const [reply, setReply] = useState("");
  const [isBusy, setIsBusy] = useState(false);
  const [error, setError] = useState("");
  const bottom = useRef<HTMLDivElement>(null);

  useEffect(() => {
    let isCurrent = true;
    loadLatestChat()
      .then((chat) => {
        if (!isCurrent) return;
        setConversationId(chat.conversationId);
        setMessages(chat.messages);
      })
      .catch((caught) => {
        if (!isCurrent) return;
        if (caught instanceof api.ApiError && caught.status === 401) {
          router.replace("/signin");
          return;
        }
        setError("Could not load your chat. Please refresh the page.");
      });
    return () => {
      isCurrent = false;
    };
  }, [router]);

  useEffect(() => {
    bottom.current?.scrollIntoView();
  }, [messages, reply, error]);

  async function send() {
    const content = draft.trim();
    if (!conversationId || !content || isBusy) return;
    let isSaved = false;
    setDraft("");
    setError("");
    setIsBusy(true);
    try {
      await api.sendMessage(conversationId, content, {
        onSaved: (message) => {
          isSaved = true;
          setMessages((current) => [...current, message]);
        },
        onText: (text) => setReply((current) => current + text),
        onDone: (message) => setMessages((current) => [...current, message]),
      });
    } catch (caught) {
      if (!isSaved) setDraft(content);
      setError(caught instanceof Error ? caught.message : "Please try again.");
    } finally {
      setReply("");
      setIsBusy(false);
    }
  }

  async function leave() {
    try {
      await api.signOut();
      router.replace("/signin");
    } catch {
      setError("Could not sign out. Please try again.");
    }
  }

  if (!conversationId) {
    return (
      <main className="flex min-h-dvh items-center justify-center p-4">
        <p role="status">{error || "Loading..."}</p>
      </main>
    );
  }

  return (
    <main className="mx-auto flex h-dvh max-w-3xl flex-col">
      <header className="flex items-center justify-between bg-header px-4 py-3 text-white">
        <h1 className="text-lg font-semibold">Alumnx Agent</h1>
        <button onClick={leave} className="underline">
          Sign out
        </button>
      </header>

      <section aria-label="Messages" className="flex flex-1 flex-col gap-2 overflow-y-auto p-4">
        {messages.length === 0 && !isBusy && (
          <p className="m-auto rounded-lg bg-white/80 p-4 text-center">Send a message to start.</p>
        )}
        {messages.map((message) => (
          <MessageBubble
            key={message.id}
            role={message.role}
            content={message.content}
            time={message.created_at}
          />
        ))}
        {isBusy && <MessageBubble role="assistant" content={reply || "Typing..."} />}
        {error && (
          <p role="alert" className="self-center rounded-lg bg-red-50 px-3 py-2 text-red-800">
            {error}
          </p>
        )}
        <div ref={bottom} />
      </section>

      <MessageForm draft={draft} isBusy={isBusy} onChange={setDraft} onSend={send} />
    </main>
  );
}
