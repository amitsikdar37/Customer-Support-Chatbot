import { ShieldCheck, Lock } from "lucide-react";
import type { AuditLogRow } from "../api";

interface Props {
    logs: AuditLogRow[];
    selectedId: number | null;
    onSelect: (id: number) => void;
}

function highlightTokens(text: string) {
    const parts = text.split(/(\[[A-Z]+_\d+\])/g);
    return parts.map((part, i) =>
        /^\[[A-Z]+_\d+\]$/.test(part) ? (
            <span
                key={i}
                className="mx-0.5 rounded bg-emerald-500/20 px-1.5 py-0.5 font-mono text-xs font-semibold text-emerald-300 ring-1 ring-emerald-500/40"
            >
                {part}
            </span>
        ) : (
            <span key={i}>{part}</span>
        )
    );
}

const DISPOSITION_STYLE: Record<AuditLogRow["disposition"], string> = {
    automated: "bg-sky-500/15 text-sky-300 border-sky-500/30",
    tool_lookup: "bg-emerald-500/15 text-emerald-300 border-emerald-500/30",
    escalated: "bg-rose-500/15 text-rose-300 border-rose-500/30",
};

export function PrivacyInspector({ logs, selectedId, onSelect }: Props) {
    const selected = logs.find((l) => l.id === selectedId) ?? logs[0] ?? null;

    return (
        <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-4">
            <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
                <div>
                    <h2 className="text-sm font-semibold text-white">Split-Screen Privacy Inspector</h2>
                    <p className="text-xs text-slate-400">
                        Select any turn to inspect the exact scrubbed payload sent to Gemini
                    </p>
                </div>
                {selected && (
                    <span className="inline-flex items-center gap-1.5 rounded-full border border-emerald-500/40 bg-emerald-500/15 px-3 py-1 text-xs font-bold text-emerald-300">
                        <ShieldCheck className="h-3.5 w-3.5" />
                        PII LEAKED: {selected.pii_leaked_count}
                    </span>
                )}
            </div>

            {logs.length === 0 ? (
                <div className="rounded-lg border border-dashed border-slate-800 p-8 text-center text-sm text-slate-400">
                    No turns recorded yet. Click a scenario button above or send a WhatsApp message!
                </div>
            ) : (
                <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
                    {/* Left: Recent Turn Selector */}
                    <div className="max-h-96 space-y-2 overflow-y-auto pr-1 lg:col-span-5">
                        {logs.map((row) => {
                            const active = selected?.id === row.id;
                            return (
                                <button
                                    key={row.id}
                                    onClick={() => onSelect(row.id)}
                                    className={`w-full rounded-lg border p-3 text-left transition ${active
                                            ? "border-sky-500 bg-slate-800/90"
                                            : "border-slate-800 bg-slate-950/60 hover:border-slate-700"
                                        }`}
                                >
                                    <div className="flex items-center justify-between gap-2">
                                        <span
                                            className={`rounded border px-2 py-0.5 text-[11px] font-medium ${DISPOSITION_STYLE[row.disposition]
                                                }`}
                                        >
                                            {row.disposition}
                                        </span>
                                        <span className="text-[11px] text-slate-400">
                                            {row.pii_count} PII • {row.latency_ms} ms
                                        </span>
                                    </div>
                                    <p className="mt-1.5 truncate text-xs text-slate-200">{row.redacted_input}</p>
                                </button>
                            );
                        })}
                    </div>

                    {/* Right: Raw vs. Redacted Diff */}
                    {selected && (
                        <div className="space-y-3 lg:col-span-7">
                            <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
                                <div className="rounded-lg border border-slate-800 bg-slate-950 p-3">
                                    <div className="mb-1.5 flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wide text-amber-300">
                                        <Lock className="h-3.5 w-3.5" />
                                        Original Input (Local Only)
                                    </div>
                                    {selected.raw_preview_ephemeral ? (
                                        <p className="whitespace-pre-wrap text-xs leading-relaxed text-slate-200">
                                            {selected.raw_preview_ephemeral}
                                        </p>
                                    ) : (
                                        <p className="text-xs italic text-slate-500">
                                            Hidden (privacy-first mode: raw customer text is never saved to PostgreSQL on
                                            live channels).
                                        </p>
                                    )}
                                </div>

                                <div className="rounded-lg border border-emerald-500/30 bg-slate-950 p-3">
                                    <div className="mb-1.5 text-[11px] font-semibold uppercase tracking-wide text-emerald-300">
                                        Exact Redacted Payload → Gemini
                                    </div>
                                    <p className="whitespace-pre-wrap text-xs leading-relaxed text-slate-100">
                                        {highlightTokens(selected.redacted_input)}
                                    </p>
                                </div>
                            </div>

                            <div className="flex flex-wrap items-center gap-1.5">
                                <span className="text-xs text-slate-400">Entities caught:</span>
                                {selected.pii_types_detected.length > 0 ? (
                                    selected.pii_types_detected.map((t, idx) => (
                                        <span
                                            key={idx}
                                            className="rounded bg-sky-500/15 px-2 py-0.5 font-mono text-[11px] text-sky-300 ring-1 ring-sky-500/30"
                                        >
                                            {t}
                                        </span>
                                    ))
                                ) : (
                                    <span className="text-xs text-slate-500">None</span>
                                )}
                            </div>

                            <div className="rounded-lg border border-slate-800 bg-slate-950 p-3">
                                <div className="mb-1 flex items-center justify-between text-[11px] text-slate-400">
                                    <span className="font-semibold uppercase">Bot Reply</span>
                                    <span>
                                        RAG: {selected.rag_top_score ?? "skipped"} • Tokens:{" "}
                                        {selected.input_tokens + selected.output_tokens} • Cost: ₹
                                        {selected.estimated_cost_inr.toFixed(4)}
                                    </span>
                                </div>
                                <p className="whitespace-pre-wrap text-xs text-slate-200">{selected.bot_reply}</p>
                            </div>
                        </div>
                    )}
                </div>
            )}
        </div>
    );
}