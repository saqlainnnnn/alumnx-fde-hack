const SUGGESTIONS = [
  "What does the AI FDE Accelerator cost?",
  "When does the next cohort start?",
  "Which program is right for me?",
  "Find AI engineer jobs in Bengaluru",
];

export default function EmptyChat({ onAsk }: { onAsk: (question: string) => void }) {
  return (
    <div className="m-auto w-full max-w-md rounded-2xl bg-white p-6 text-center shadow-sm">
      <h2 className="text-lg font-semibold">What would you like to know?</h2>
      <p className="mt-1 text-muted">Ask about Alumnx programs, fees, dates, careers or job openings, or attach your resume.</p>
      <div className="mt-4 flex flex-col gap-2">
        {SUGGESTIONS.map((question) => (
          <button
            key={question}
            onClick={() => onAsk(question)}
            className="rounded-xl border border-action px-4 py-2.5 text-action hover:bg-teal-50"
          >
            {question}
          </button>
        ))}
      </div>
    </div>
  );
}
