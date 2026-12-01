import { ApiError, authHeaders, BASE_URL, parseError, request } from "@/lib/api/client";
import type { Flow, GraphEdge, GraphJson, GraphNode } from "@/features/flows/types";

export type Mode = "build" | "docs" | "diagnose";
export interface AssistantStatus {
  provider: string;
  model?: string;
  state?: "configured" | "missing" | "unavailable";
  /** "local" is a key saved on the Connections page; env and file are server sources. */
  source?: "local" | "env" | "file";
  name?: string;
}
export interface ProviderModels {
  id: string;
  label: string;
  /** Models Ciaren knows; any other name can be typed. */
  models: string[];
  efforts: string[];
}
export interface AssistantKey {
  id: string;
  name: string;
  provider: string;
  model: string;
  effort: string;
  is_enabled: boolean;
  is_active: boolean;
  created_at: string;
  updated_at: string;
}
export interface AssistantKeyWrite {
  name?: string;
  provider?: string;
  model?: string;
  effort?: string;
  key?: string;
  acknowledged?: boolean;
  is_enabled?: boolean;
}
export interface Delta {
  added: GraphNode[];
  changed: GraphNode[];
  connected: GraphEdge[];
  disconnected: string[];
  /** Ids of base nodes the proposal deletes, with every edge that touches them. */
  removed?: string[];
}
/** Why a turn proposed nothing. */
export type Reason =
  | "unsupported_node"
  | "locked_node"
  | "unsaved_changes"
  | "multiple_inputs"
  | "no_dataset"
  | "ml_disabled"
  | "no_failed_run"
  | "budget_exhausted"
  | "provider_no_tools"
  | "abstained"
  | "no_change"
  | "needs_choice"
  | "validation_failed"
  | "step_limit"
  | "timeout"
  | "provider_error"
  | "canvas_limit";
/** Reasons the server sends as a 409 conflict instead of a reply. */
export type Conflict = "unsaved_changes" | "disabled_flow";
export interface Suggestion {
  label: string;
  action:
    | "save"
    | "switch_mode"
    | "open_docs"
    | "enable_ml"
    | "manual_edit"
    | "share_names"
    | "retry"
    | "build_request";
  /** The mode for `switch_mode`, a docs URL for `open_docs`, the request text for `build_request`. */
  target?: string;
}
/** The latest failed run, explained on the server with the names the user sees. */
export interface Diagnosis {
  kind: string;
  summary: string;
  next_step: string;
  /** Present when the failing node is still on the canvas. */
  node_id?: string;
  node_label?: string;
  node_type?: string;
  missing_column?: string;
  /** The failing node's input columns in that run. */
  columns?: string[];
  closest_column?: string;
  /** A fixed check the model picked. */
  advice?: string;
}
/** Provider calls and tokens one turn spent; cached and reasoning tokens are parts of the totals. */
export interface Usage {
  calls: number;
  input_tokens: number;
  output_tokens: number;
  cached_input_tokens?: number;
  reasoning_tokens?: number;
}

/** Sums usage across turns, e.g. for a conversation total. */
export function totalUsage(usages: (Usage | undefined)[]): Usage {
  const total: Required<Usage> = {
    calls: 0,
    input_tokens: 0,
    output_tokens: 0,
    cached_input_tokens: 0,
    reasoning_tokens: 0,
  };
  for (const u of usages) {
    if (!u) continue;
    total.calls += u.calls;
    total.input_tokens += u.input_tokens;
    total.output_tokens += u.output_tokens;
    total.cached_input_tokens += u.cached_input_tokens ?? 0;
    total.reasoning_tokens += u.reasoning_tokens ?? 0;
  }
  return total;
}

export interface Reply {
  message: string;
  citation?: { title: string; url: string };
  proposal?: string;
  delta?: Delta;
  usage?: Usage;
  steps?: { tool: string; ok: boolean }[];
  /** Seconds until the server forgets the proposal token. */
  expires_in?: number;
  /** Why no change was proposed. `disabled_flow` only comes from a conflict. */
  reason?: Reason | Conflict;
  supported?: string[];
  suggestions?: Suggestion[];
  /** Short details under a proposal's one-sentence summary. */
  notes?: string[];
  /** For `needs_choice`: the question as the model wrote it, sent back with the pick. */
  ask?: string;
  choices?: Choice[];
  diagnosis?: Diagnosis;
}
/** An option of a `needs_choice` reply: shown by `label`, sent back as `reply`. */
export interface Choice {
  label: string;
  reply: string;
}
/** A pick from an earlier question, carried by the follow-up turn. */
export interface Answer {
  question: string;
  answer: string;
  label: string;
}
/** Apply response: the saved revision and the graph the server stored. */
export interface ApplyResult {
  revision: string;
  graph?: GraphJson;
}
/** One request and its reply in the panel's conversation. */
export interface Turn {
  id: string;
  mode: Mode;
  question: string;
  inputs: Inputs;
  state: "pending" | "reply" | "error" | "cancelled";
  reply?: Reply;
  error?: string;
  base?: GraphJson;
  revision: string;
  session?: number;
  expiresAt?: number;
  outcome?: "applied" | "discarded" | "superseded";
}
export interface Inputs {
  dataset: string;
  secondDataset: string;
  lookup: string;
  target: string;
  shareNames: boolean;
  answers?: Answer[];
}

/** Id of a reply heading, which receives focus when the reply lands. */
export const headingId = (turn: Pick<Turn, "id">) => `assistant-turn-${turn.id}`;
/** The server keeps a proposal for this long when the reply does not say. */
export const DEFAULT_PROPOSAL_TTL = 180;
export const expiryOf = (reply: Reply) =>
  Date.now() + (reply.expires_in ?? DEFAULT_PROPOSAL_TTL) * 1000;

export type Fact = {
  action: string;
  kind?: string;
  field?: string;
  before?: unknown;
  after?: unknown;
  from?: string;
  to?: string;
  port?: string;
  source_port?: string;
};
export type ActivityEntry = {
  id: string;
  date: string;
  source: "build" | "diagnose" | "revert";
  state: "available" | "recorded" | "reverted";
  reverses: string | null;
  details: Fact[];
};
export type ActivityPage = { entries: ActivityEntry[]; next: string | null };
export type ReversalPreview = { confirmation: string; details: Fact[] };

export const activityKey = (projectId: string | null, flowId: string) => [
  "assistant-activity",
  projectId,
  flowId,
];
export const activityUrl = (flowId: string) =>
  `/assistant/flows/${flowId}/activity`;
export const previewReversal = (flowId: string, id: string, revision: string) =>
  request<ReversalPreview>(`${activityUrl(flowId)}/${id}/preview`, {
    method: "POST",
    body: JSON.stringify({ revision }),
  });
export const confirmReversal = (flowId: string, id: string, confirmation: string) =>
  request<{ revision: string }>(`${activityUrl(flowId)}/${id}/revert`, {
    method: "POST",
    body: JSON.stringify({ proposal: confirmation }),
  });
export const loadFlow = (flowId: string) =>
  request<Flow>(`/flows/${flowId}`, { cache: "no-store" });

/** Compares server timestamps that may omit the UTC designator. */
export function sameInstant(a: string, b: string) {
  const parse = (s: string) =>
    Date.parse(/(?:[zZ]|[+-]\d\d:?\d\d)$/.test(s) ? s : `${s}Z`);
  return parse(a) === parse(b);
}
export const status = () =>
  request<AssistantStatus>("/assistant/status", { cache: "no-store" });
const keysUrl = "/assistant/keys";
const send = { redirect: "error", cache: "no-store" } as const;
export const keys = {
  providers: () => request<ProviderModels[]>("/assistant/providers"),
  keychain: () =>
    request<{ available: boolean; detail?: string }>("/assistant/keychain", { cache: "no-store" }),
  list: () => request<AssistantKey[]>(keysUrl, { cache: "no-store" }),
  create: (body: AssistantKeyWrite) =>
    request<AssistantKey>(keysUrl, { ...send, method: "POST", body: JSON.stringify(body) }),
  update: (id: string, body: AssistantKeyWrite) =>
    request<AssistantKey>(`${keysUrl}/${id}`, { ...send, method: "PATCH", body: JSON.stringify(body) }),
  activate: (id: string) =>
    request<AssistantKey>(`${keysUrl}/${id}/activate`, { ...send, method: "POST" }),
  remove: (id: string) => request<void>(`${keysUrl}/${id}`, { ...send, method: "DELETE" }),
};
export function applyDelta(base: GraphJson, delta: Delta): GraphJson {
  const removed = new Set(delta.removed);
  return {
    ...base,
    nodes: [
      ...base.nodes
        .filter((n) => !removed.has(n.id))
        .map((n) => delta.changed.find((c) => c.id === n.id) ?? n),
      ...delta.added,
    ],
    edges: [
      ...base.edges.filter(
        (e) =>
          !delta.disconnected.includes(e.id) &&
          !removed.has(e.source) &&
          !removed.has(e.target),
      ),
      ...delta.connected,
    ],
  };
}

const CONFLICTS: readonly string[] = ["unsaved_changes", "disabled_flow"] satisfies Conflict[];

/**
 * Posts a turn. A conflict the editor can resolve (unsaved canvas, disabled
 * flow) resolves as a reply with its reason; the shared `request` would drop
 * the top-level `reason` of the 409 body.
 */
export async function sendTurn(
  flowId: string,
  body: Record<string, unknown>,
  signal: AbortSignal,
): Promise<Reply> {
  const res = await fetch(`${BASE_URL}/assistant/flows/${flowId}/turn`, {
    method: "POST",
    signal,
    redirect: "error",
    body: JSON.stringify(body),
    headers: { "Content-Type": "application/json", ...authHeaders() },
  });
  if (res.status !== 409) {
    if (!res.ok) throw await parseError(res);
    return (await res.json()) as Reply;
  }
  const conflict = (await res.json().catch(() => null)) as {
    detail?: unknown;
    reason?: unknown;
  } | null;
  const detail = typeof conflict?.detail === "string" ? conflict.detail : "";
  if (typeof conflict?.reason === "string" && CONFLICTS.includes(conflict.reason))
    return { message: detail, reason: conflict.reason as Conflict };
  throw new ApiError(detail || "Request failed with status 409", 409, conflict?.detail);
}
