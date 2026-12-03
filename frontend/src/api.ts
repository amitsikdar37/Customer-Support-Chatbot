export interface MetricsResponse {
  total_turns: number;
  auto_resolved_pct: number;
  escalated_count: number;
  total_pii_scrubbed: number;
  pii_leaked_total: number;
  avg_latency_ms: number;
  avg_ai_cost_inr: number;
  estimated_savings_inr: number;
}

export interface AuditLogRow {
  id: number;
  turn_id: string;
  conversation_id: number;
  channel: string;
  raw_preview_ephemeral: string | null;
  redacted_input: string;
  bot_reply: string;
  pii_types_detected: string[];
  pii_count: number;
  pii_leaked_count: number;
  disposition: "automated" | "tool_lookup" | "escalated";
  escalation_reason: string | null;
  rag_top_score: number | null;
  latency_ms: number;
  input_tokens: number;
  output_tokens: number;
  estimated_cost_inr: number;
  chatwoot_url: string | null;
  created_at: string;
}

export type ScenarioType = "faq" | "pii_order" | "escalation";

async function requestJson<T>(url: string, init?: RequestInit): Promise<T> {
  const res = await fetch(url, init);
  if (!res.ok) {
    throw new Error(`API error ${res.status}: ${await res.text()}`);
  }
  return res.json() as Promise<T>;
}

export function fetchMetrics(): Promise<MetricsResponse> {
  return requestJson<MetricsResponse>("/api/metrics");
}

export function fetchAuditLogs(limit = 25): Promise<AuditLogRow[]> {
  return requestJson<AuditLogRow[]>(`/api/audit-logs?limit=${limit}`);
}

export function runSimulation(scenario: ScenarioType): Promise<unknown> {
  return requestJson("/api/simulate", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ scenario, dry_run: true }),
  });
}