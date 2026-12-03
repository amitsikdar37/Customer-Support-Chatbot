import { CheckCircle2, Clock, IndianRupee, ShieldCheck, ShieldAlert } from "lucide-react";
import type { MetricsResponse } from "../api";

interface Props {
    metrics: MetricsResponse | null;
}

export function MetricsStrip({ metrics }: Props) {
    const m = metrics ?? {
        total_turns: 0,
        auto_resolved_pct: 0,
        escalated_count: 0,
        total_pii_scrubbed: 0,
        pii_leaked_total: 0,
        avg_latency_ms: 0,
        avg_ai_cost_inr: 0,
        estimated_savings_inr: 0,
    };

    const zeroLeaks = m.pii_leaked_total === 0;

    return (
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-4">
                <div className="flex items-center justify-between text-xs font-medium text-slate-400">
                    <span>AUTO-RESOLVED RATE</span>
                    <CheckCircle2 className="h-4 w-4 text-emerald-400" />
                </div>
                <div className="mt-2 text-2xl font-bold text-white">{m.auto_resolved_pct}%</div>
                <div className="mt-1 flex items-center gap-1 text-xs text-slate-400">
                    <Clock className="h-3.5 w-3.5" />
                    <span>Avg latency: {m.avg_latency_ms} ms ({m.total_turns} turns)</span>
                </div>
            </div>

            <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-4">
                <div className="flex items-center justify-between text-xs font-medium text-slate-400">
                    <span>PII ENTITIES SCRUBBED</span>
                    <ShieldCheck className="h-4 w-4 text-sky-400" />
                </div>
                <div className="mt-2 text-2xl font-bold text-white">{m.total_pii_scrubbed}</div>
                <div className="mt-1 text-xs text-slate-400">
                    Redacted locally before leaving server
                </div>
            </div>

            <div
                className={`rounded-xl border p-4 ${zeroLeaks
                        ? "border-emerald-500/40 bg-emerald-950/30"
                        : "border-rose-500/40 bg-rose-950/30"
                    }`}
            >
                <div className="flex items-center justify-between text-xs font-medium text-slate-300">
                    <span>PRIVACY GUARANTEE</span>
                    {zeroLeaks ? (
                        <ShieldCheck className="h-4 w-4 text-emerald-400" />
                    ) : (
                        <ShieldAlert className="h-4 w-4 text-rose-400" />
                    )}
                </div>
                <div
                    className={`mt-2 text-2xl font-bold ${zeroLeaks ? "text-emerald-400" : "text-rose-400"
                        }`}
                >
                    PII LEAKED: {m.pii_leaked_total}
                </div>
                <div className="mt-1 text-xs text-slate-400">
                    Verified on every outbound LLM prompt
                </div>
            </div>

            <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-4">
                <div className="flex items-center justify-between text-xs font-medium text-slate-400">
                    <span>ESTIMATED SAVINGS (INR)</span>
                    <IndianRupee className="h-4 w-4 text-amber-400" />
                </div>
                <div className="mt-2 text-2xl font-bold text-amber-300">
                    ₹{m.estimated_savings_inr.toFixed(2)}
                </div>
                <div className="mt-1 text-xs text-slate-400">
                    Avg ₹{m.avg_ai_cost_inr.toFixed(4)} AI vs ₹40.00 human ticket
                </div>
            </div>
        </div>
    );
}