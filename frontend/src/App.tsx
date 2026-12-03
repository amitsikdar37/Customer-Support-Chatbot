import { useCallback, useEffect, useState } from "react";
import { Shield } from "lucide-react";
import {
    fetchAuditLogs,
    fetchMetrics,
    type AuditLogRow,
    type MetricsResponse,
} from "./api";
import { MetricsStrip } from "./components/MetricsStrip";
import { ScenarioTrigger } from "./components/ScenarioTrigger";
import { PrivacyInspector } from "./components/PrivacyInspector";
import { EscalationQueue } from "./components/EscalationQueue";

export default function App() {
    const [metrics, setMetrics] = useState<MetricsResponse | null>(null);
    const [logs, setLogs] = useState<AuditLogRow[]>([]);
    const [selectedId, setSelectedId] = useState<number | null>(null);

    const refreshAll = useCallback(async (selectNewest = false) => {
        try {
            const [m, l] = await Promise.all([fetchMetrics(), fetchAuditLogs(25)]);
            setMetrics(m);
            setLogs(l);
            if (selectNewest && l.length > 0) {
                setSelectedId(l[0].id);
            }
        } catch (err) {
            console.error("Failed polling Ops API:", err);
        }
    }, []);

    useEffect(() => {
        refreshAll(true);
        const timer = setInterval(() => refreshAll(false), 3000);
        return () => clearInterval(timer);
    }, [refreshAll]);

    return (
        <div className="min-h-screen bg-slate-950 text-slate-100">
            <header className="border-b border-slate-800 bg-slate-900/60">
                <div className="mx-auto flex max-w-7xl items-center justify-between px-4 py-4 sm:px-6">
                    <div className="flex items-center gap-2.5">
                        <div className="rounded-lg bg-emerald-500/15 p-2 ring-1 ring-emerald-500/30">
                            <Shield className="h-5 w-5 text-emerald-400" />
                        </div>
                        <div>
                            <h1 className="text-base font-bold text-white">
                                Privacy-First WhatsApp Front Desk
                            </h1>
                            <p className="text-xs text-slate-400">
                                Ops Console • Live 3s telemetry • Zero-PII LLM Proxy
                            </p>
                        </div>
                    </div>
                    <span className="rounded-full border border-emerald-500/30 bg-emerald-500/10 px-3 py-1 text-xs font-medium text-emerald-300">
                        ● Live Polling
                    </span>
                </div>
            </header>

            <main className="mx-auto max-w-7xl space-y-5 px-4 py-6 sm:px-6">
                <MetricsStrip metrics={metrics} />
                <ScenarioTrigger onSimulated={() => refreshAll(true)} />
                <PrivacyInspector logs={logs} selectedId={selectedId} onSelect={setSelectedId} />
                <EscalationQueue logs={logs} />
            </main>
        </div>
    );
}