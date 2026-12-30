"use client";

import { useRouter, useSearchParams } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import ChatList from "@/components/ChatList";
import ChatWindow from "@/components/ChatWindow";
import DeleteDialog from "@/components/DeleteDialog";
import MemoryDialog from "@/components/MemoryDialog";
import * as api from "@/lib/api";

// The address decides what is open: "/" is the list, "/?chat=new" or "/?chat=<id>" is a chat.
const NEW_CHAT = "new";

function mergeChats(current: api.Conversation[], incoming: api.Conversation[]) {
  const chats = new Map(current.map((chat) => [chat.id, chat]));
  incoming.forEach((chat) => chats.set(chat.id, chat));
  return [...chats.values()].sort((a, b) => b.updated_at.localeCompare(a.updated_at));
}

export default function ChatApp() {
  const router = useRouter();
  const openChat = useSearchParams().get("chat");
  const conversationId = openChat === NEW_CHAT ? null : openChat;
  const [chats, setChats] = useState<api.Conversation[] | null>(null);
  const [hasMore, setHasMore] = useState(false);
  const [toDelete, setToDelete] = useState<api.Conversation | null>(null);
  const [memoryOpen, setMemoryOpen] = useState(false);
  const [memoryVersion, setMemoryVersion] = useState(0);
  const [listError, setListError] = useState("");

  // Turns any failure into a message, and sends signed-out users to the sign-in page.
  const explainError = useCallback(
    (error: unknown): string => {
      if (error instanceof api.ApiError && error.status === 401) {
        router.replace("/signin");
      }
      return error instanceof api.ApiError ? error.message : "Connection problem. Please try again.";
    },
    [router],
  );

  useEffect(() => {
    api
      .listConversations()
      .then((page) => {
        setChats(page);
        setHasMore(page.length === api.PAGE_SIZE);
      })
      .catch((error) => setListError(explainError(error)));
  }, [explainError]);

  const refreshChats = useCallback(async () => {
    try {
      const page = await api.listConversations();
      setChats((current) => mergeChats(current ?? [], page));
      setListError("");
    } catch (error) {
      setListError(explainError(error));
    }
  }, [explainError]);

  async function loadMore() {
    try {
      const page = await api.listConversations(chats?.length);
      setChats((current) => mergeChats(current ?? [], page));
      setHasMore(page.length === api.PAGE_SIZE);
      setListError("");
    } catch (error) {
      setListError(explainError(error));
    }
  }

  async function deleteChat(chat: api.Conversation) {
    setToDelete(null);
    try {
      await api.deleteConversation(chat.id);
      setChats((current) => current?.filter((other) => other.id !== chat.id) ?? null);
      setListError("");
      if (chat.id === conversationId) router.replace("/");
    } catch (error) {
      setListError(explainError(error));
    }
  }

  async function signOut() {
    try {
      await api.signOut();
      router.replace("/signin");
    } catch (error) {
      setListError(explainError(error));
    }
  }

  return (
    <main className="mx-auto flex h-dvh max-w-7xl overflow-hidden bg-white shadow-xl">
      <div className={`${openChat ? "hidden md:flex" : "flex"} w-full flex-col md:w-88 md:border-r md:border-gray-300`}>
        <ChatList
          chats={chats}
          openId={conversationId}
          hasMore={hasMore}
          error={listError}
          onOpen={(id) => router.push(`/?chat=${id}`)}
          onNew={() => router.push(`/?chat=${NEW_CHAT}`)}
          onDelete={setToDelete}
          onLoadMore={loadMore}
          onOpenMemory={() => setMemoryOpen(true)}
          onSignOut={signOut}
        />
      </div>
      {/* Stays mounted when hidden, so a reply keeps arriving while the list is open. */}
      <div className={`${openChat ? "flex" : "hidden md:flex"} min-w-0 flex-1 flex-col`}>
        <ChatWindow
          key={memoryVersion}
          conversationId={conversationId}
          title={chats?.find((chat) => chat.id === conversationId)?.title}
          onBack={() => router.push("/")}
          onCreated={(id) => router.replace(`/?chat=${id}`)}
          onSaved={refreshChats}
          explainError={explainError}
        />
      </div>
      {toDelete && (
        <DeleteDialog
          title={toDelete.title}
          onCancel={() => setToDelete(null)}
          onConfirm={() => deleteChat(toDelete)}
        />
      )}
      {memoryOpen && (
        <MemoryDialog
          onClose={() => setMemoryOpen(false)}
          onResumeDeleted={() => setMemoryVersion((version) => version + 1)}
          explainError={explainError}
        />
      )}
    </main>
  );
}
