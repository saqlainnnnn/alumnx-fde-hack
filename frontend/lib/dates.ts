export function formatTime(date: string): string {
  return new Date(date).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });
}

export function formatDay(date: string): string {
  const day = new Date(date).toDateString();
  const yesterday = new Date();
  yesterday.setDate(yesterday.getDate() - 1);
  if (day === new Date().toDateString()) return "Today";
  if (day === yesterday.toDateString()) return "Yesterday";
  return new Date(date).toLocaleDateString([], { day: "numeric", month: "short", year: "numeric" });
}
