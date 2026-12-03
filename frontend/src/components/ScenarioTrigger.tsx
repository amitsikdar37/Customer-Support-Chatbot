import { useState } from "react";
import { Play, Loader2 } from "lucide-react";
import { runSimulation, type ScenarioType } from "../api";

interface Props {
    onSimulated: () => Promise<void>;
}

const SCENARIOS: { id: ScenarioType; title: string; subtitle: string; color: string }[] = [
    {
        id: "faq",
        title: "1. COD & Delivery FAQ",
        subtitle: "pgvector RAG policy answer",
        color: "border-sky-500/40 hover:bg-sky-500/10 text-sky-300",
    },
    {
        id: "pii_order",
        title: "2. PII + Order #4821",
        subtitle: "Presidio scrub + Redis vault + blind lookup",
        color: "border-emerald-500/40 hover:bg-emerald-500/10 text-emerald-300",
    },
    {
        id: "escalation",
        title: "3. ₹4,500 UPI Dispute",
        subtitle: "Deterministic Risk Gate (0 LLM tokens)",
        color: "border-rose-500/40 hover:bg-rose-500/10 text-rose-300",
    },
];

export function ScenarioTrigger({ onSimulated }: Props) {
    const [running, setRunning] = useState<ScenarioType | null>(null);
    const [error, setError] = useState<string | null>(null);

    async function handleClick(id: ScenarioType) {
        setRunning(id);
        setError(null);
        try {
            await runSimulation(id);
            await onSimulated();
        } catch (err) {
            setError(err instanceof Error ? err.message : "Simulation failed");
        } finally {
            setRunning(null);
        }
    }

    return (
        <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-4">
            <div className="mb-3 flex items-center justify-between">
                <div>
                    <h2 className="text-sm font-semibold text-white">Live Scenario Simulator</h2>
                    <p className="text-xs text-slate-400">
                        Replay all 3 customer flows live through FastAPI without needing a phone
                    </p>
                </div>
                {error && <span className="text-xs text-rose-400">{error}</span>}
            </div>

            <div className="grid grid-cols-1 gap-3 md:grid-cols-3">
                {SCENARIOS.map((s) => {
                    const isBusy = running === s.id;
                    return (
                        <button
                            key={s.id}
                            disabled={running !== null}
                            onClick={() => handleClick(s.id)}
                            className={`flex items-center justify-between rounded-lg border bg-slate-950/60 px-4 py-3 text-left transition disabled:opacity-50 ${s.color}`}
                        >
                            <div>
                                <div className="text-sm font-semibold">{s.title}</div>
                                <div className="text-xs text-slate-400">{s.subtitle}</div>
                            </div>
                            {isBusy ? (
                                <Loader2 className="h-4 w-4 shrink-0 animate-spin" />
                            ) : (
                                <Play className="h-4 w-4 shrink-0" />
                            )}
                        </button>
                    );
                })}
            </div>
        </div>
    );
}