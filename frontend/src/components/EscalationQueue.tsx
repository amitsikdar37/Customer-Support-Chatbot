import { AlertTriangle, ExternalLink } from "lucide-react";
import type { AuditLogRow } from "../api";

interface Props {
    logs: AuditLogRow[];
}

export function EscalationQueue({ logs }: Props) {
    const escalated = logs.filter((l) => l.disposition === "escalated");

    return (
        <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-4">
            <div className="mb-3 flex items-center justify-between">
                <div className="flex items-center gap-2">
                    <AlertTriangle className="h-4 w-4 text-rose-400" />
                    <h2 className="text-sm font-semibold text-white">
                        Human Escalation Queue ({escalated.length})
                    </h2>
                </div>
                <span className="text-xs text-slate-400">Bot auto-paused (`open`)</span>
            </div>

            {escalated.length === 0 ? (
                <div className="rounded-lg border border-dashed border-slate-800 p-6 text-center text-xs text-slate-400">
                    No escalated tickets right now.
                </div>
            ) : (
                <div className="space-y-2.5">
                    {escalated.map((row) => (
                        <div
                            key={row.id}
                            className="flex flex-col justify-between gap-3 rounded-lg border border-rose-500/25 bg-slate-950/70 p-3 sm:flex-row sm:items-center"
                        >
                            <div className="min-w-0 flex-1">
                                <div className="flex flex-wrap items-center gap-2">
                                    <span className="rounded bg-rose-500/20 px-2 py-0.5 text-[11px] font-semibold text-rose-300">
                                        {row.escalation_reason ?? "escalated"}
                                    </span>
                                    <span className="text-xs text-slate-400">
                                        Conv #{row.conversation_id} • {row.channel}
                                    </span>
                                </div>
                                <p className="mt-1 truncate text-xs text-slate-200">{row.redacted_input}</p>
                            </div>

                            {row.chatwoot_url && (
                                <a
                                    href={row.chatwoot_url}
                                    target="_blank"
                                    rel="noreferrer"
                                    className="inline-flex shrink-0 items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-800 px-3 py-1.5 text-xs font-medium text-white transition hover:bg-slate-700"
                                >
                                    <span>Open in Chatwoot</span>
                                    <ExternalLink className="h-3.5 w-3.5" />
                                </a>
                            )}
                        </div>
                    ))}
                </div>
            )}
        </div>
    );
}