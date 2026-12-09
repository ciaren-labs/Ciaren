import { useEffect, useState, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { Ban, Check, CircleAlert, Clock, Compass, MessageCircleQuestion } from "lucide-react";
import { Button } from "@/components/ui/button";
import type { Dataset } from "@/features/datasets/types";
import { cn } from "@/lib/utils";
import {
  headingId,
  type Choice,
  type Conflict,
  type Mode,
  type Reason,
  type Suggestion,
  type Turn,
  type Usage,
} from "./api";
import { ProposalReview } from "./ProposalReview";
import { docsPage } from "@/lib/links";

const count = (n: number, word: string) =>
  `${n.toLocaleString("en-US")} ${word}${n === 1 ? "" : "s"}`;
const plain = (text: string) =>
  text.replace(/\*\*([^*]+)\*\*/g, "$1").replace(/`([^`]+)`/g, "$1");

/** What a turn or a conversation cost in provider calls and tokens. */
export function UsageLine({ usage, label }: { usage: Usage; label?: string }) {
  const cached = usage.cached_input_tokens ?? 0;
  const reasoning = usage.reasoning_tokens ?? 0;
  const parts = [
    count(usage.calls, "call"),
    count(usage.input_tokens, "input token") +
      (cached ? `, ${cached.toLocaleString("en-US")} cached` : ""),
    count(usage.output_tokens, "output token") +
      (reasoning ? `, ${reasoning.toLocaleString("en-US")} reasoning` : ""),
  ];
  return (
    <p
      data-testid="assistant-usage"
      className="text-xs text-muted-foreground"
      title="Your provider bills these tokens. Cached input is usually billed at a lower rate."
    >
      {label && <span className="font-medium">{label}: </span>}
      {parts.join(" · ")}
    </p>
  );
}

function Card({
  turn,
  tone = "primary",
  icon,
  title,
  children,
}: {
  turn: Turn;
  tone?: "primary" | "muted" | "destructive";
  icon: ReactNode;
  title: string;
  children: ReactNode;
}) {
  return (
    <article
      aria-labelledby={headingId(turn)}
      className={cn("assistant-card", `assistant-card--${tone}`)}
    >
      <h3
        id={headingId(turn)}
        tabIndex={-1}
        className="flex items-center gap-2 text-sm font-semibold focus:outline-none focus-visible:ring-2 focus-visible:ring-ring"
      >
        {icon}
        {title}
      </h3>
      {children}
      {!!turn.reply?.usage?.calls && <UsageLine usage={turn.reply.usage} />}
    </article>
  );
}

// Short enough for one row in the 22rem dock; "Checking" matches the trace's "Checked the flow".
const STEPS: Record<Mode, string[]> = {
  build: ["Reading schema", "Planning", "Checking"],
  diagnose: ["Reading schema", "Planning", "Checking"],
  docs: ["Searching guides", "Writing answer"],
};

/** Paced locally: the server reports no progress, so the last step stays current until the reply. */
export function Thinking({
  mode,
  cancel,
  cancelRef,
}: {
  mode: Mode;
  cancel: () => void;
  cancelRef: (el: HTMLButtonElement | null) => void;
}) {
  const steps = STEPS[mode];
  const [step, setStep] = useState(0);
  useEffect(() => {
    const timers = [2500, 6000].map((ms, i) =>
      setTimeout(() => setStep((s) => Math.max(s, Math.min(i + 1, steps.length - 1))), ms),
    );
    return () => timers.forEach(clearTimeout);
  }, [steps.length]);
  return (
    <div className="assistant-card assistant-card--muted">
      <ol aria-label="Assistant progress" className="assistant-steps">
        {steps.map((label, i) => (
          <li
            key={label}
            aria-current={i === step ? "step" : undefined}
            data-done={i < step || undefined}
          >
            <span aria-hidden className="assistant-steps__dot">
              {i < step && <Check className="size-2.5" strokeWidth={3.5} />}
            </span>
            <span className="truncate">{label}</span>
            {i < step && <span className="sr-only">, done</span>}
          </li>
        ))}
      </ol>
      <Button ref={cancelRef} variant="outline" size="sm" onClick={cancel}>
        Cancel request
      </Button>
    </div>
  );
}

function useSecondsLeft(expiresAt: number | undefined, active: boolean) {
  const left = () =>
    expiresAt === undefined ? 0 : Math.max(0, Math.ceil((expiresAt - Date.now()) / 1000));
  const [seconds, setSeconds] = useState(left);
  useEffect(() => {
    if (!active) return;
    const timer = setInterval(() => setSeconds(left()), 1000);
    return () => clearInterval(timer);
    // `left` only reads expiresAt.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [expiresAt, active]);
  // A hidden tab throttles the interval, so the clock is read again before acting.
  const check = () => {
    const now = left();
    setSeconds(now);
    return now;
  };
  return [seconds, check] as const;
}

/** What each assistant tool did, in words. */
const STEP_LABELS: Record<string, string> = {
  list_node_types: "Looked up node types",
  get_node_schema: "Read node settings",
  get_dataset_schema: "Read dataset columns",
  profile_columns: "Profiled columns",
  preview: "Previewed a node",
  propose_edit: "Drafted a change",
  validate: "Checked the flow",
  finish: "Finished",
  abstain: "Stopped",
  ask_user: "Asked a question",
};

/** Limits that end a turn with a draft the final check did not pass. */
const DRAFTS = new Set<Reason | Conflict>(["step_limit", "timeout", "provider_error"]);

export function ProposalCard({
  turn,
  latest,
  datasets,
  disabled,
  dirty,
  busy,
  inspectNode,
  apply,
  discard,
  edit,
  regenerate,
}: {
  turn: Turn;
  latest: boolean;
  datasets: Dataset[];
  disabled: boolean;
  dirty: boolean;
  busy: boolean;
  inspectNode: (id: string) => void;
  apply: () => void;
  discard: () => void;
  edit: () => void;
  regenerate: () => void;
}) {
  const reply = turn.reply!;
  const live = latest && !turn.outcome;
  const [seconds, checkExpiry] = useSecondsLeft(turn.expiresAt, live);
  const expired = live && seconds === 0;
  const draft = reply.reason && DRAFTS.has(reply.reason) ? REASONS[reply.reason] : undefined;
  const status = turn.outcome
    ? { applied: "Saved", discarded: "Discarded", superseded: "Earlier flow revision" }[
        turn.outcome
      ]
    : expired
      ? "Proposal expired"
      : `Expires in ${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, "0")}`;
  const statusLine = (
    <p
      className={cn(
        "flex min-w-0 items-center gap-1.5 text-xs font-medium",
        expired ? "font-semibold text-foreground" : "text-muted-foreground",
      )}
    >
      {turn.outcome === "applied" ? (
        <Check aria-hidden className="size-3.5 shrink-0 text-success" />
      ) : (
        <Clock aria-hidden className={cn("size-3.5 shrink-0", expired && "text-warning")} />
      )}
      <span aria-live={expired ? "polite" : "off"}>{status}</span>
    </p>
  );
  const regenerateButton = (
    <Button size="sm" variant={expired ? "default" : "outline"} disabled={busy} onClick={regenerate}>
      Regenerate
    </Button>
  );
  return (
    <article
      aria-labelledby={headingId(turn)}
      className="assistant-card assistant-card--primary"
    >
      {draft ? (
        <div
          role="note"
          className="flex gap-2 rounded-lg border border-warning/40 bg-warning/10 p-2.5 text-sm"
        >
          <CircleAlert aria-hidden className="mt-0.5 size-4 shrink-0 text-warning" />
          <div>
            <p className="font-medium">{draft.title}: this draft was not checked</p>
            {reply.message && <p className="text-muted-foreground">{plain(reply.message)}</p>}
          </div>
        </div>
      ) : (
        reply.message && <p className="text-sm">{plain(reply.message)}</p>
      )}
      {!!reply.notes?.length && (
        <ul aria-label="Details" className="list-disc space-y-0.5 pl-5 text-xs text-muted-foreground">
          {reply.notes.map((note, i) => (
            <li key={i}>{plain(note)}</li>
          ))}
        </ul>
      )}
      <ProposalReview
        headingId={headingId(turn)}
        delta={reply.delta!}
        base={turn.base!}
        datasets={datasets}
        inspectNode={inspectNode}
        compact={!live}
      />
      {!!reply.steps?.length && (
        <details className="text-xs text-muted-foreground">
          <summary className="flex min-h-8 cursor-pointer items-center font-medium">
            Steps ({reply.steps.length})
          </summary>
          <ol className="mt-1 space-y-1">
            {reply.steps.map((step, i) => (
              <li key={i} className="flex items-center gap-1.5">
                {step.ok ? (
                  <Check aria-hidden className="size-3.5 text-success" />
                ) : (
                  <CircleAlert aria-hidden className="size-3.5 text-warning" />
                )}
                {STEP_LABELS[step.tool] ?? <code>{step.tool}</code>}
                {step.ok ? (
                  <span className="sr-only">· done</span>
                ) : (
                  <span>· did not pass</span>
                )}
              </li>
            ))}
          </ol>
        </details>
      )}
      {live ? (
        <>
          {disabled && (
            <p className="text-xs text-muted-foreground">
              This flow is disabled. Re-enable it to apply the proposal.
            </p>
          )}
          {dirty && <p className="text-xs text-muted-foreground">Save or discard your canvas edits before applying.</p>}
          {/* The primary action spans the card; the rest share even columns, so the
              buttons line up at both dock widths. */}
          <div role="group" aria-label="Proposal actions" className="grid gap-2">
            {expired ? (
              regenerateButton
            ) : (
              <Button
                size="sm"
                disabled={busy || disabled || dirty}
                onClick={() => {
                  if (checkExpiry() > 0) apply();
                }}
              >
                Apply and save
              </Button>
            )}
            <div className="grid auto-cols-fr grid-flow-col gap-2">
              {!expired && regenerateButton}
              <Button size="sm" variant="outline" disabled={busy} onClick={edit}>
                Edit request
              </Button>
            </div>
            <div className="flex items-center justify-between gap-2">
              {statusLine}
              <Button
                size="sm"
                variant="ghost"
                className="shrink-0 text-muted-foreground hover:text-foreground"
                disabled={busy}
                onClick={discard}
              >
                Discard
              </Button>
            </div>
          </div>
        </>
      ) : (
        statusLine
      )}
    </article>
  );
}

const REASONS: Record<Reason | Conflict, { title: string; text: string }> = {
  unsupported_node: {
    title: "This step is not available yet",
    text: "The assistant cannot build this kind of node, so add it from the node palette.",
  },
  locked_node: {
    title: "This node is locked",
    text: "The assistant leaves this node as it is, so change it on the canvas instead.",
  },
  unsaved_changes: {
    title: "Save your changes first",
    text: "The assistant works from the saved flow, so save your canvas edits before asking.",
  },
  canvas_limit: {
    title: "The canvas is too large",
    text: "The assistant works on flows of up to 80 nodes and 160 connections, so split this flow or edit it manually.",
  },
  disabled_flow: {
    title: "This flow is disabled",
    text: "Re-enable the flow from the banner above the canvas before asking for changes.",
  },
  multiple_inputs: {
    title: "Several inputs on the canvas",
    text: "The assistant needs to know which input to work from, so name it in the request.",
  },
  no_dataset: {
    title: "Choose a dataset first",
    text: "Pick a project dataset or add a file input so the assistant knows the columns.",
  },
  ml_disabled: {
    title: "Machine learning is turned off",
    text: "Training and model nodes need machine learning to be enabled in Settings.",
  },
  no_failed_run: {
    title: "No failed run to diagnose",
    text: "Diagnosis explains the latest failed run, and this flow has none.",
  },
  budget_exhausted: {
    title: "Request budget used up",
    text: "The assistant reached its call or token limit before it finished the proposal.",
  },
  provider_no_tools: {
    title: "This model cannot edit flows",
    text: "The selected model does not support the tools the assistant needs to build flows.",
  },
  abstained: {
    title: "The assistant was not confident",
    text: "The assistant stopped rather than guess, so add detail to the request and try again.",
  },
  no_change: {
    title: "Nothing to change",
    text: "The flow already does what the request asks for.",
  },
  needs_choice: {
    title: "Choose one to continue",
    text: "The assistant needs one choice from you before it can propose a change.",
  },
  validation_failed: {
    title: "The proposal did not pass checks",
    text: "The assistant drafted a change that failed validation, so nothing was proposed.",
  },
  step_limit: {
    title: "Too many steps for one request",
    text: "Split the request into smaller changes and apply them one at a time.",
  },
  timeout: {
    title: "The request took too long",
    text: "The provider did not finish in time; retry, or ask for a smaller change.",
  },
  provider_error: {
    title: "The provider stopped responding",
    text: "The provider call failed partway through. Review the draft carefully or retry.",
  },
};

const ASSISTANT_GUIDE = docsPage("guide/flow-assistant");
const docsUrl = (target?: string) =>
  target && /^https:\/\//.test(target) ? target : ASSISTANT_GUIDE;

function SuggestionButtons({
  suggestions,
  busy,
  act,
}: {
  suggestions: Suggestion[];
  busy: boolean;
  act: (suggestion: Suggestion) => void;
}) {
  return (
    <div className="flex flex-wrap gap-2">
      {suggestions.map((s, i) =>
        // Links and actions share one button shape, so a row of them lines up.
        s.action === "open_docs" ? (
          <Button key={i} asChild size="sm" variant="outline">
            <a href={docsUrl(s.target)} target="_blank" rel="noreferrer">
              {s.label}
            </a>
          </Button>
        ) : s.action === "enable_ml" ? (
          <Button key={i} asChild size="sm" variant="outline">
            <Link to="/settings">{s.label}</Link>
          </Button>
        ) : (
          <Button
            key={i}
            size="sm"
            variant={i === 0 ? "default" : "outline"}
            // A column name can be long; the label wraps inside the 22rem dock.
            className="h-auto min-h-8 max-w-full whitespace-normal break-words text-left"
            disabled={busy}
            onClick={() => act(s)}
          >
            {s.label}
          </Button>
        ),
      )}
    </div>
  );
}

/** Why the latest run failed, worked out on the server, with the fix it implies. */
export function DiagnosisCard({
  turn,
  busy,
  inspectNode,
  act,
}: {
  turn: Turn;
  busy: boolean;
  inspectNode: (id: string) => void;
  act: (suggestion: Suggestion) => void;
}) {
  const reply = turn.reply!;
  const d = reply.diagnosis!;
  const node = d.node_label ?? d.node_type;
  return (
    <Card
      turn={turn}
      icon={<CircleAlert aria-hidden className="size-4 shrink-0 text-destructive" />}
      title={node ? `${node} failed` : "The run failed"}
    >
      <div className="grid min-w-0 gap-2 text-sm [overflow-wrap:anywhere]">
        {(d.node_type || d.node_id) && (
          <p className="flex flex-wrap items-center gap-x-2 text-xs text-muted-foreground">
            {d.node_type && d.node_type !== node && <span>{d.node_type}</span>}
            {d.node_id && (
              <button
                type="button"
                className="font-medium text-primary underline"
                onClick={() => inspectNode(d.node_id!)}
              >
                Inspect node
              </button>
            )}
          </p>
        )}
        <p>{d.summary}</p>
        {d.missing_column && (
          <dl className="grid grid-cols-[auto_minmax(0,1fr)] gap-x-3 gap-y-1 text-xs">
            <dt className="text-muted-foreground">Missing</dt>
            <dd className="font-medium">{d.missing_column}</dd>
            {d.closest_column && (
              <>
                <dt className="text-muted-foreground">Closest</dt>
                <dd className="font-medium">{d.closest_column}</dd>
              </>
            )}
            {!!d.columns?.length && (
              <>
                <dt className="text-muted-foreground">Input had</dt>
                <dd>
                  <ul aria-label="Input columns" className="flex flex-wrap gap-1">
                    {d.columns.map((c) => (
                      <li key={c} className="rounded-md bg-muted px-1.5 py-0.5">
                        {c}
                      </li>
                    ))}
                  </ul>
                </dd>
              </>
            )}
          </dl>
        )}
        <div>
          <p className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">
            Next step
          </p>
          <p>{d.next_step}</p>
        </div>
        {d.advice && <p className="text-muted-foreground">{d.advice}</p>}
      </div>
      {!!reply.suggestions?.length && (
        <SuggestionButtons suggestions={reply.suggestions} busy={busy} act={act} />
      )}
    </Card>
  );
}

/** Shown when the reply proposes nothing: explain why and offer next actions. */
export function GuidanceCard({
  turn,
  busy,
  act,
}: {
  turn: Turn;
  busy: boolean;
  act: (suggestion: Suggestion) => void;
}) {
  const reply = turn.reply!;
  const reason = reply.reason ? REASONS[reply.reason] : undefined;
  return (
    <Card
      turn={turn}
      icon={<Compass aria-hidden className="size-4 text-primary" />}
      title={reason?.title ?? "No change proposed"}
    >
      {reason && (
        <p data-testid="guidance-explanation" className="text-sm">
          {reason.text}
        </p>
      )}
      {reply.message && (
        <p className={cn("text-sm", reason && "text-muted-foreground")}>{plain(reply.message)}</p>
      )}
      {!!reply.supported?.length && (
        <div>
          <p className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">
            Supported
          </p>
          <ul className="mt-1 flex flex-wrap gap-1.5 text-xs">
            {reply.supported.map((s) => (
              <li key={s} className="rounded-md bg-muted px-2 py-1">
                {s}
              </li>
            ))}
          </ul>
        </div>
      )}
      {!!reply.suggestions?.length && (
        <SuggestionButtons suggestions={reply.suggestions} busy={busy} act={act} />
      )}
    </Card>
  );
}

/** The assistant asks one question; each option is a card that answers it. */
export function ChoiceCard({
  turn,
  busy,
  choose,
}: {
  turn: Turn;
  busy: boolean;
  choose: (choice: Choice) => void;
}) {
  const reply = turn.reply!;
  const question = `${headingId(turn)}-question`;
  return (
    <Card
      turn={turn}
      icon={<MessageCircleQuestion aria-hidden className="size-4 text-primary" />}
      title="Choose one to continue"
    >
      <p id={question} className="text-sm">
        {plain(reply.message)}
      </p>
      <div role="group" aria-labelledby={question} className="assistant-choices">
        {reply.choices!.map((c) => (
          <button
            key={c.reply}
            type="button"
            className="assistant-choice"
            disabled={busy}
            onClick={() => choose(c)}
          >
            {c.label}
          </button>
        ))}
      </div>
      <p className="text-xs text-muted-foreground">
        None fits? Edit the request below with more detail.
      </p>
    </Card>
  );
}

export function PromptChips({ prompts, choose }: { prompts: string[]; choose: (p: string) => void }) {
  return (
    <div className="mt-1 flex flex-wrap gap-1.5">
      {prompts.map((p) => (
        <button key={p} type="button" className="assistant-chip" onClick={() => choose(p)}>
          {p}
        </button>
      ))}
    </div>
  );
}

export function AnswerCard({ turn }: { turn: Turn }) {
  const reply = turn.reply!;
  return (
    <Card
      turn={turn}
      icon={<Check aria-hidden className="size-4 text-primary" />}
      title={turn.mode === "docs" ? "From the guides" : "Assistant"}
    >
      <p className="whitespace-pre-line text-sm">{plain(reply.message)}</p>
      {reply.citation && (
        <a
          className="inline-flex min-h-8 items-center text-sm font-medium text-primary underline"
          href={reply.citation.url}
          target="_blank"
          rel="noreferrer"
        >
          {reply.citation.title}
        </a>
      )}
    </Card>
  );
}

/** A cancelled or failed request; the latest one offers to send it again or edit it first. */
export function StatusCard({
  turn,
  busy,
  retry,
  edit,
}: {
  turn: Turn;
  busy: boolean;
  retry?: () => void;
  edit?: () => void;
}) {
  const actions = retry && edit && (
    <div className="grid auto-cols-fr grid-flow-col gap-2">
      <Button size="sm" variant="outline" disabled={busy} onClick={retry}>
        Retry
      </Button>
      <Button size="sm" variant="outline" disabled={busy} onClick={edit}>
        Edit request
      </Button>
    </div>
  );
  if (turn.state === "cancelled")
    return (
      <Card turn={turn} tone="muted" icon={<Ban aria-hidden className="size-4" />} title="Request cancelled">
        <p className="text-sm text-muted-foreground">
          The canvas is unchanged. A provider can still bill work it already started.
        </p>
        {actions}
      </Card>
    );
  return (
    <Card
      turn={turn}
      tone="destructive"
      icon={<CircleAlert aria-hidden className="size-4 text-destructive" />}
      title="Request failed"
    >
      <p role="alert" className="text-sm">
        {turn.error}
      </p>
      {actions}
    </Card>
  );
}
