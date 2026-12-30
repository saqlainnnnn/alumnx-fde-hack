import type { StageUsage } from "@/lib/api";

const STAGE_NAMES: Record<string, string> = {
  planning: "Understanding",
  answer: "Answering",
  summary: "Summarising",
  resume: "Reading resume",
  ranking: "Ranking jobs",
};

type Props = { usage: StageUsage[]; isChatTotal?: boolean };

function formatCost(cost: number): string {
  return cost < 0.0001 ? "<$0.0001" : `$${cost.toFixed(4)}`;
}

function add(usage: StageUsage[], field: "input_tokens" | "output_tokens" | "cost_usd"): number {
  return usage.reduce((sum, stage) => sum + stage[field], 0);
}

// Shows the total. Opening it shows the cost of each stage.
export default function UsageDetails({ usage, isChatTotal = false }: Props) {
  const inputTokens = add(usage, "input_tokens");
  const outputTokens = add(usage, "output_tokens");
  const tokens = (inputTokens + outputTokens).toLocaleString();
  const cost = formatCost(add(usage, "cost_usd"));
  const summaryStyle = isChatTotal ? "py-2 text-right text-sm text-white" : "py-1 text-xs text-muted";
  const panelStyle = isChatTotal
    ? "absolute top-full right-2 z-10 mt-1 w-80 max-w-[calc(100%-1rem)] rounded-xl bg-white p-3 text-ink shadow-xl"
    : "pt-1 pb-2";

  return (
    <details>
      <summary className={`cursor-pointer ${summaryStyle}`}>
        <span className="sr-only">{isChatTotal ? "Chat total: " : "Cost of this reply: "}</span>
        {isChatTotal ? cost : `${tokens} tokens · ${cost}`}
      </summary>
      <div className={panelStyle}>
        {isChatTotal && <p className="mb-2 font-medium">This chat: {tokens} tokens</p>}
        <table className="w-full text-xs">
          <thead className="text-left text-muted">
            <tr>
              <th className="font-medium">Stage</th>
              <th className="text-right font-medium">In</th>
              <th className="text-right font-medium">Out</th>
              <th className="text-right font-medium">Cost</th>
            </tr>
          </thead>
          <tbody>
            {usage.map((stage) => (
              <tr key={stage.stage}>
                <td>{STAGE_NAMES[stage.stage] ?? stage.stage}</td>
                <td className="pl-2 text-right">{stage.input_tokens.toLocaleString()}</td>
                <td className="pl-2 text-right">{stage.output_tokens.toLocaleString()}</td>
                <td className="pl-2 text-right">{formatCost(stage.cost_usd)}</td>
              </tr>
            ))}
            <tr className="border-t border-gray-300 font-medium">
              <td>Total</td>
              <td className="pl-2 text-right">{inputTokens.toLocaleString()}</td>
              <td className="pl-2 text-right">{outputTokens.toLocaleString()}</td>
              <td className="pl-2 text-right">{cost}</td>
            </tr>
          </tbody>
        </table>
        <p className="mt-2 text-xs text-muted">Estimated from Gemini&apos;s paid prices.</p>
      </div>
    </details>
  );
}
