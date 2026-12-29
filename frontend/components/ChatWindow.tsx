"use client";

import { ArrowLeft } from "lucide-react";
import { useEffect, useState } from "react";
import Avatar from "@/components/Avatar";
import EmptyChat from "@/components/EmptyChat";
import MessageForm from "@/components/MessageForm";
import MessageList from "@/components/MessageList";
import UsageDetails from "@/components/UsageDetails";
import * as api from "@/lib/api";

type LoadedChat = {
  id: string;
  messages: api.Message[];
  hasOlder: boolean;
  usage: api.StageUsage[];
};
type ChatError = { chatId: string | null; text: string };
type Reply = { chatId: string | null; text: string };

type Props = {
  conversationId: string | null;
  title?: string;
  onBack: () => void;
  onCreated: (id: string) => void;
  onSaved: () => void;
  explainError: (error: unknown) => string;
};

function mergeMessages(current: api.Message[], incoming: api.Message[]) {
  const messages = new Map(current.map((message) => [message.id, message]));
  incoming.forEach((message) => messages.set(message.id, message));
  return [...messages.values()].sort((a, b) => a.id - b.id);
}

export default function ChatWindow(props: Props) {
  const { conversationId, title, onBack, onCreated, onSaved, explainError } = props;
  const [chat, setChat] = useState<LoadedChat | null>(null);
  const [reply, setReply] = useState<Reply | null>(null);
  const [error, setError] = useState<ChatError | null>(null);
  const [draft, setDraft] = useState("");

  // Everything is tagged with its chat, so switching chats never mixes them up.
  const openChat = chat?.id === conversationId ? chat : null;
  const openReply = reply?.chatId === conversationId ? reply.text : null;
  const openError = error?.chatId === conversationId ? error.text : "";

  function addMessages(chatId: string, messages: api.Message[]) {
    setChat((current) => {
      if (current?.id !== chatId) return current;
      return { ...current, messages: mergeMessages(current.messages, messages) };
    });
  }

  function addUsage(chatId: string, finished: api.FinishedUsage) {
    setChat((current) => {
      if (current?.id !== chatId) return current;
      const messages = current.messages.map((message) =>
        message.id === finished.message_id ? { ...message, usage: finished.message_usage } : message,
      );
      return { ...current, messages, usage: finished.chat_usage };
    });
  }

  useEffect(() => {
    if (!conversationId) return;
    let isCurrent = true;
    Promise.all([api.listMessages(conversationId), api.getUsage(conversationId)])
      .then(([messages, usage]) => {
        if (!isCurrent) return;
        setChat((current) => {
          const known = current?.id === conversationId ? current.messages : [];
          const hasOlder = messages.length === api.PAGE_SIZE;
          const merged = mergeMessages(messages, known);
          return { id: conversationId, messages: merged, hasOlder, usage };
        });
      })
      .catch((caught) => {
        if (isCurrent) setError({ chatId: conversationId, text: explainError(caught) });
      });
    return () => {
      isCurrent = false;
    };
  }, [conversationId, explainError]);

  async function loadOlder() {
    if (!openChat) return;
    try {
      const older = await api.listMessages(openChat.id, openChat.messages[0].id);
      addMessages(openChat.id, older);
      const hasOlder = older.length === api.PAGE_SIZE;
      setChat((current) => (current?.id === openChat.id ? { ...current, hasOlder } : current));
    } catch (caught) {
      setError({ chatId: openChat.id, text: explainError(caught) });
    }
  }

  async function send(text: string) {
    const content = text.trim();
    if (!content || reply) return;
    let chatId = conversationId;
    let isSaved = false;
    let replyText = "";
    setDraft("");
    setError(null);
    setReply({ chatId, text: "" });
    try {
      if (!chatId) {
        chatId = (await api.createConversation()).id;
        setChat({ id: chatId, messages: [], hasOlder: false, usage: [] });
        setReply({ chatId, text: "" });
        onCreated(chatId);
      }
      const savedChatId = chatId;
      await api.sendMessage(savedChatId, content, {
        onSaved: (message) => {
          isSaved = true;
          addMessages(savedChatId, [message]);
          onSaved();
        },
        onText: (part) => {
          replyText += part;
          setReply({ chatId: savedChatId, text: replyText });
        },
        onReply: (message) => {
          addMessages(savedChatId, [message]);
          replyText = "";
          setReply({ chatId: savedChatId, text: "" });
        },
        onDone: (finished) => addUsage(savedChatId, finished),
      });
    } catch (caught) {
      if (!isSaved) setDraft((current) => current || content);
      setError({ chatId, text: explainError(caught) });
    } finally {
      setReply(null);
    }
  }

  const isEmpty = !conversationId || (openChat?.messages.length === 0 && openReply === null);

  return (
    <>
      <header className="relative flex h-16 shrink-0 items-center gap-3 bg-header px-4 text-white">
        <button onClick={onBack} aria-label="Back to chats" className="icon-button -ml-2 md:hidden">
          <ArrowLeft aria-hidden />
        </button>
        <Avatar />
        <div className="min-w-0 flex-1">
          <h2 className="font-semibold">Alumnx Agent</h2>
          <p className="truncate text-sm text-white/90">{title ?? "New chat"}</p>
        </div>
        {openChat && openChat.usage.length > 0 && (
          <UsageDetails key={openChat.id} usage={openChat.usage} isChatTotal />
        )}
      </header>

      <div className="flex min-h-0 flex-1 flex-col bg-wallpaper">
        {isEmpty && openReply === null ? (
          <div className="flex flex-1 flex-col overflow-y-auto p-4">
            <EmptyChat onAsk={send} />
            {openError && (
              <p role="alert" className="mt-3 self-center rounded-lg bg-red-50 px-3 py-2 text-red-800">
                {openError}
              </p>
            )}
          </div>
        ) : openChat || openReply !== null || openError ? (
          <MessageList
            key={conversationId}
            messages={openChat?.messages ?? []}
            replyText={openReply}
            error={openError}
            hasOlder={openChat?.hasOlder ?? false}
            onLoadOlder={loadOlder}
          />
        ) : (
          <p role="status" className="m-auto text-muted">
            Loading messages...
          </p>
        )}
      </div>

      <MessageForm draft={draft} isBusy={reply !== null} onChange={setDraft} onSend={() => send(draft)} />
    </>
  );
}
