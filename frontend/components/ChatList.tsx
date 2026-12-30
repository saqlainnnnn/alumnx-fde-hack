import { Brain, LogOut, MessageSquarePlus, Trash2 } from "lucide-react";
import Avatar from "@/components/Avatar";
import type { Conversation } from "@/lib/api";
import { formatDay, formatTime } from "@/lib/dates";

type Props = {
  chats: Conversation[] | null;
  openId: string | null;
  hasMore: boolean;
  error: string;
  onOpen: (id: string) => void;
  onNew: () => void;
  onDelete: (chat: Conversation) => void;
  onLoadMore: () => void;
  onOpenMemory: () => void;
  onSignOut: () => void;
};

function shortDate(date: string): string {
  const day = formatDay(date);
  return day === "Today" ? formatTime(date) : day;
}

export default function ChatList(props: Props) {
  const { chats, openId, hasMore, error } = props;
  return (
    <>
      <header className="flex h-16 shrink-0 items-center gap-1 bg-header px-4 text-white">
        <h1 className="flex-1 text-xl font-semibold">Chats</h1>
        <button onClick={props.onNew} aria-label="New chat" title="New chat" className="icon-button">
          <MessageSquarePlus aria-hidden />
        </button>
        <button
          onClick={props.onOpenMemory}
          aria-label="Saved memory and resume"
          title="Saved memory and resume"
          className="icon-button"
        >
          <Brain aria-hidden />
        </button>
        <button onClick={props.onSignOut} aria-label="Sign out" title="Sign out" className="icon-button">
          <LogOut aria-hidden />
        </button>
      </header>

      {error && (
        <p role="alert" className="bg-red-50 p-3 text-red-800">
          {error}
        </p>
      )}

      <nav aria-label="Chats" className="flex-1 overflow-y-auto">
        {!chats && !error && <p className="p-4 text-muted">Loading chats...</p>}
        {chats?.length === 0 && (
          <div className="p-6 text-center">
            <p className="text-muted">No chats yet.</p>
            <button onClick={props.onNew} className="mt-3 rounded-full bg-action px-5 py-2.5 font-semibold text-white">
              Start a chat
            </button>
          </div>
        )}
        <ul>
          {chats?.map((chat) => (
            <li
              key={chat.id}
              className={`flex items-center border-b border-gray-200 pr-2 ${chat.id === openId ? "bg-gray-200" : "hover:bg-gray-100"}`}
            >
              <button
                onClick={() => props.onOpen(chat.id)}
                aria-current={chat.id === openId ? "page" : undefined}
                className="flex min-w-0 flex-1 items-center gap-3 px-4 py-3 text-left"
              >
                <Avatar />
                <span className="min-w-0 flex-1">
                  <span className="block truncate font-medium">{chat.title}</span>
                  <span className="block text-sm text-muted">{shortDate(chat.updated_at)}</span>
                </span>
              </button>
              <button
                onClick={() => props.onDelete(chat)}
                aria-label={`Delete chat: ${chat.title}`}
                title="Delete chat"
                className="icon-button text-muted"
              >
                <Trash2 aria-hidden size={18} />
              </button>
            </li>
          ))}
        </ul>
        {hasMore && (
          <button onClick={props.onLoadMore} className="w-full p-4 font-medium text-action underline">
            Load more chats
          </button>
        )}
      </nav>
    </>
  );
}
