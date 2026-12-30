export type Conversation = { id: string; title: string; updated_at: string };

export type SavedResume = {
  skills: string[];
  years_of_experience: number | null;
  experience: string[];
  qualifications: string[];
  location: string | null;
  job_titles: string[];
  created_at: string;
};

export type Memory = {
  goals: string[];
  resume: SavedResume | null;
};

export type StageUsage = {
  stage: string;
  input_tokens: number;
  cached_tokens: number;
  output_tokens: number;
  cost_usd: number;
};

export type Message = {
  id: number;
  role: "user" | "assistant";
  content: string;
  created_at: string;
  // These only matter on user messages: whether it was answered, how far a slow reply has got,
  // and what it cost.
  reply_status: "replying" | "done" | "failed";
  progress: string | null;
  usage: StageUsage[];
};

export type Finished = {
  message_id: number;
  // What went wrong, or null if every reply arrived.
  failure: string | null;
  message_usage: StageUsage[];
  chat_usage: StageUsage[];
};

// Matches page_size in the backend. A full page means there may be more.
export const PAGE_SIZE = 30;
// Matches max_resume_bytes in the backend.
export const MAX_RESUME_BYTES = 5_000_000;

export type StreamHandlers = {
  onSaved: (message: Message) => void;
  onText: (text: string) => void;
  // Called once for each finished reply. One message can get two.
  onReply: (message: Message) => void;
  // The reply being written failed, so its text should be removed.
  onDiscard: () => void;
  onDone: (finished: Finished) => void;
};

export class ApiError extends Error {
  constructor(
    readonly status: number,
    message: string,
  ) {
    super(message);
  }
}

async function readError(response: Response): Promise<ApiError> {
  const body = await response.json().catch(() => null);
  const detail = body?.detail;
  if (typeof detail === "string") {
    return new ApiError(response.status, detail);
  }
  if (response.status === 422) {
    return new ApiError(422, "Please check what you entered and try again.");
  }
  return new ApiError(response.status, "The server is not responding. Please try again.");
}

async function request(path: string, method = "GET", body?: object): Promise<Response> {
  const response = await fetch(`/api${path}`, {
    method,
    headers: body ? { "Content-Type": "application/json" } : undefined,
    body: body ? JSON.stringify(body) : undefined,
  });
  if (!response.ok) {
    throw await readError(response);
  }
  return response;
}

export async function checkSignedIn(): Promise<void> {
  await request("/auth/me");
}

export async function signUp(email: string, password: string): Promise<void> {
  await request("/auth/signup", "POST", { email, password });
}

export async function signIn(email: string, password: string): Promise<void> {
  await request("/auth/signin", "POST", { email, password });
}

export async function signOut(): Promise<void> {
  await request("/auth/signout", "POST");
}

export async function listConversations(offset = 0): Promise<Conversation[]> {
  const response = await request(`/conversations?offset=${offset}`);
  return response.json();
}

export async function createConversation(): Promise<Conversation> {
  const response = await request("/conversations", "POST");
  return response.json();
}

export async function deleteConversation(conversationId: string): Promise<void> {
  await request(`/conversations/${conversationId}`, "DELETE");
}

export async function listMessages(conversationId: string, before?: number): Promise<Message[]> {
  const query = before ? `?before=${before}` : "";
  const response = await request(`/conversations/${conversationId}/messages${query}`);
  return response.json();
}

export async function getUsage(conversationId: string): Promise<StageUsage[]> {
  const response = await request(`/conversations/${conversationId}/usage`);
  return response.json();
}

export async function getMemory(): Promise<Memory> {
  const response = await request("/memory");
  return response.json();
}

export async function clearGoals(): Promise<void> {
  await request("/memory/goals", "DELETE");
}

export async function deleteResume(): Promise<void> {
  await request("/memory/resume", "DELETE");
}

export async function clearMemory(): Promise<void> {
  await request("/memory", "DELETE");
}

function handleEvent(block: string, handlers: StreamHandlers): boolean {
  const lines = block.split("\n");
  const name = lines.find((line) => line.startsWith("event: "))?.slice(7);
  const data = lines.find((line) => line.startsWith("data: "))?.slice(6);
  if (!name || !data) {
    return false;
  }
  const value = JSON.parse(data);
  if (name === "saved") handlers.onSaved(value);
  if (name === "text") handlers.onText(value.text);
  if (name === "discard") handlers.onDiscard();
  if (name === "reply") handlers.onReply(value);
  if (name === "done") handlers.onDone(value);
  return name === "done";
}

export async function sendMessage(
  conversationId: string,
  content: string,
  handlers: StreamHandlers,
): Promise<void> {
  const path = `/conversations/${conversationId}/messages`;
  await readStream(await request(path, "POST", { content }), handlers);
}

export async function retryMessage(
  conversationId: string,
  messageId: number,
  handlers: StreamHandlers,
): Promise<void> {
  const path = `/conversations/${conversationId}/messages/${messageId}/retry`;
  await readStream(await request(path, "POST"), handlers);
}

// The server checks the file and replies in the chat once it has read it.
export async function uploadResume(conversationId: string, file: File): Promise<Message> {
  const response = await fetch(`/api/conversations/${conversationId}/resume`, {
    method: "POST",
    headers: { "Content-Type": "application/octet-stream" },
    body: file,
  });
  if (!response.ok) {
    throw await readError(response);
  }
  return response.json();
}

async function readStream(response: Response, handlers: StreamHandlers): Promise<void> {
  const reader = response.body!.pipeThrough(new TextDecoderStream()).getReader();
  let buffer = "";
  let finished = false;
  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += value;
    const blocks = buffer.split("\n\n");
    buffer = blocks.pop() ?? "";
    for (const block of blocks) {
      finished = handleEvent(block, handlers) || finished;
    }
  }
  if (!finished) {
    throw new ApiError(0, "The connection dropped.");
  }
}
