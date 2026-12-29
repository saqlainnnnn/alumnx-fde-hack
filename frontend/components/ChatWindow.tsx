"use client";

import { ArrowLeft } from "lucide-react";
import { useEffect, useState } from "react";
import Avatar from "@/components/Avatar";
import EmptyChat from "@/components/EmptyChat";
import MessageForm from "@/components/MessageForm";
import MessageList from "@/components/MessageList";
import UsageDetails from "@/components/UsageDetails";
import * as api from "@/lib/api";

const CHECK_REPLY_MS = 2500;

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

  const lastQuestion = openChat?.messages.findLast((message) => message.role === "user");
  const isWaiting = reply === null && lastQuestion?.reply_status === "replying";
  const waitingChatId = isWaiting ? conversationId : null;
  const isBusy = reply !== null || isWaiting;
  const canRetry = !isBusy && lastQuestion?.reply_status === "failed";

  function addMessages(chatId: string, messages: api.Message[]) {
    setChat((current) => {
      if (current?.id !== chatId) return current;
      return { ...current, messages: mergeMessages(current.messages, messages) };
    });
  }

  function finishReply(chatId: string, finished: api.Finished) {
    const reply_status = finished.failure ? ("failed" as const) : ("done" as const);
    setChat((current) => {
      if (current?.id !== chatId) return current;
      const messages = current.messages.map((message) =>
        message.id === finished.message_id
          ? { ...message, reply_status, usage: finished.message_usage }
          : message,
      );
      return { ...current, messages, usage: finished.chat_usage };
    });
    if (finished.failure) setError({ chatId, text: finished.failure });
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

  // The server keeps writing after a reload or a dropped connection, so check for the reply.
  useEffect(() => {
    if (!waitingChatId) return;
    const timer = setInterval(async () => {
      try {
        const messages = await api.listMessages(waitingChatId);
        const usage = await api.getUsage(waitingChatId);
        setChat((current) => {
          if (current?.id !== waitingChatId) return current;
          return { ...current, usage, messages: mergeMessages(current.messages, messages) };
        });
        setError(null);
      } catch (caught) {
        setError({ chatId: waitingChatId, text: explainError(caught) });
      }
    }, CHECK_REPLY_MS);
    return () => clearInterval(timer);
  }, [waitingChatId, explainError]);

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

  function handlersFor(chatId: string, onSaved: (message: api.Message) => void): api.StreamHandlers {
    let replyText = "";
    function showReply(text: string) {
      replyText = text;
      setReply({ chatId, text });
    }
    return {
      onSaved,
      onText: (part) => showReply(replyText + part),
      onReply: (message) => {
        addMessages(chatId, [message]);
        showReply("");
      },
      onDiscard: () => showReply(""),
      onDone: (finished) => finishReply(chatId, finished),
    };
  }

  async function startChat(replyText: string): Promise<string> {
    const { id } = await api.createConversation();
    setChat({ id, messages: [], hasOlder: false, usage: [] });
    setReply({ chatId: id, text: replyText });
    onCreated(id);
    return id;
  }

  async function send(text: string) {
    const content = text.trim();
    if (!content || isBusy) return;
    let chatId = conversationId;
    let isSaved = false;
    setDraft("");
    setError(null);
    setReply({ chatId, text: "" });
    try {
      if (!chatId) {
        chatId = await startChat("");
      }
      const savedChatId = chatId;
      const handlers = handlersFor(savedChatId, (message) => {
        isSaved = true;
        addMessages(savedChatId, [message]);
        onSaved();
      });
      await api.sendMessage(savedChatId, content, handlers);
    } catch (caught) {
      // A saved message is still being answered, so the check above takes over.
      if (!isSaved) {
        setDraft((current) => current || content);
        setError({ chatId, text: explainError(caught) });
      }
    } finally {
      setReply(null);
    }
  }

  async function upload(file: File) {
    if (isBusy) return;
    let chatId = conversationId;
    if (file.size > api.MAX_RESUME_BYTES) {
      setError({ chatId, text: "That file is too large. The limit is 5 MB." });
      return;
    }
    setError(null);
    setReply({ chatId, text: "Uploading your resume..." });
    try {
      if (!chatId) {
        chatId = await startChat("Uploading your resume...");
      }
      // The saved message is marked as being answered, so the check above shows its progress.
      addMessages(chatId, [await api.uploadResume(chatId, file)]);
      onSaved();
    } catch (caught) {
      setError({ chatId, text: explainError(caught) });
    } finally {
      setReply(null);
    }
  }

  async function retry(messageId: number) {
    if (!openChat || isBusy) return;
    const chatId = openChat.id;
    let hasStarted = false;
    setError(null);
    setReply({ chatId, text: "" });
    try {
      const handlers = handlersFor(chatId, (message) => {
        hasStarted = true;
        addMessages(chatId, [message]);
      });
      await api.retryMessage(chatId, messageId, handlers);
    } catch (caught) {
      if (!hasStarted) setError({ chatId, text: explainError(caught) });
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
            replyText={isWaiting ? (lastQuestion.progress ?? "") : openReply}
            error={openError || (canRetry ? "I couldn't reply. Your message is saved." : "")}
            onRetry={canRetry ? () => retry(lastQuestion.id) : undefined}
            hasOlder={openChat?.hasOlder ?? false}
            onLoadOlder={loadOlder}
          />
        ) : (
          <p role="status" className="m-auto text-muted">
            Loading messages...
          </p>
        )}
      </div>

      <MessageForm
        draft={draft}
        isBusy={isBusy}
        onChange={setDraft}
        onSend={() => send(draft)}
        onAttach={upload}
      />
    </>
  );
}
