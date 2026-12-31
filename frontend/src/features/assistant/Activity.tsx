import { useEffect, useRef, useState } from "react";
import { useInfiniteQuery, useQueryClient } from "@tanstack/react-query";
import {
  ArrowRight,
  Check,
  History,
  Link2,
  Minus,
  Pencil,
  Plus,
  RotateCcw,
  Unlink2,
  type LucideIcon,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import type { Flow, GraphJson } from "@/features/flows/types";
import { getNodeTypeDef } from "@/features/flows/editor/nodeCatalog";
import { request } from "@/lib/api/client";
import { useFlowEditorStore } from "@/stores/flowEditorStore";
import {
  activityKey,
  activityUrl,
  confirmReversal,
  loadFlow,
  previewReversal,
  type ActivityEntry,
  type ActivityPage,
  type Fact,
  type ReversalPreview,
} from "./api";
import { factCounts, summarize } from "./changeSummary";
import { nodeMark } from "./nodePresentation";

const kicker = {
  build: "Proposal saved",
  diagnose: "Repair saved",
  revert: "Reversal",
};

type ActivityFilter = "all" | ActivityEntry["source"];

const FILTER_OPTIONS: Array<{ value: ActivityFilter; label: string }> = [
  { value: "all", label: "All changes" },
  { value: "build", label: "Proposals" },
  { value: "diagnose", label: "Repairs" },
  { value: "revert", label: "Reversals" },
];

const stepMark: Partial<
  Record<string, { label: string; Icon: LucideIcon; tone: string }>
> = {
  add_node: { label: "Add", Icon: Plus, tone: "bg-success/10 text-success" },
  remove_node: {
    label: "Remove",
    Icon: Minus,
    tone: "bg-destructive/10 text-destructive",
  },
  edit_field: {
    label: "Update setting",
    Icon: Pencil,
    tone: "bg-muted text-primary",
  },
  connect: { label: "Connect", Icon: Link2, tone: "bg-info/10 text-info" },
  disconnect: {
    label: "Disconnect",
    Icon: Unlink2,
    tone: "bg-destructive/10 text-destructive",
  },
};

const capitalize = (text: string) => text.charAt(0).toUpperCase() + text.slice(1);

function StepNode({ kind, port }: { kind?: string; port?: string }) {
  const { Icon, color } = nodeMark(kind ?? "");
  return (
    <span className="inline-flex max-w-full min-w-0 items-start gap-1.5 rounded-md border border-border bg-card px-2 py-1 text-xs">
      <Icon aria-hidden className={`mt-0.5 size-3 shrink-0 ${color}`} />
      <span className="min-w-0 wrap-anywhere">
        <span className="block font-medium">
          {(kind && getNodeTypeDef(kind)?.label) || kind || "Node"}
        </span>
        {port && <span className="block text-muted-foreground">{port}</span>}
      </span>
    </span>
  );
}

function fieldLabel(kind?: string, field?: string) {
  switch (field) {
    case "how":
      if (kind === "join") return "Join type";
      if (kind === "dropNulls") return "Drop when";
      return "Mode";
    case "on":
      return "Join key";
    case "n":
      return "Number of rows";
    case "ascending":
      return "Sort order";
    default:
      return field ? capitalize(field.replace(/_/g, " ")) : "Setting";
  }
}

function recordedValue(field: string | undefined, value: unknown) {
  switch (typeof value) {
    case "boolean":
      if (field === "ascending") return value ? "Ascending" : "Descending";
      return String(value);
    case "number":
    case "string":
      return String(value);
    default:
      return undefined;
  }
}

function SettingChange({ fact }: { fact: Fact }) {
  const before = recordedValue(fact.field, fact.before);
  const after = recordedValue(fact.field, fact.after);
  return (
    <>
      <p className="text-sm font-medium">{fieldLabel(fact.kind, fact.field)}</p>
      {before === undefined && after === undefined ? (
        <p className="text-xs text-muted-foreground">Values not recorded</p>
      ) : (
        <dl className="flex flex-wrap items-center gap-x-2 gap-y-1 text-xs">
          <div className="flex max-w-full flex-wrap items-center gap-1.5">
            <dt className="text-muted-foreground">Before</dt>
            <dd className="wrap-anywhere rounded-md bg-muted px-1.5 py-0.5">
              {before ?? "Value not recorded"}
            </dd>
          </div>
          <div className="flex max-w-full flex-wrap items-center gap-1.5">
            <dt className="flex items-center gap-2 text-muted-foreground">
              <ArrowRight aria-hidden className="size-3.5 shrink-0" />
              After
            </dt>
            <dd className="wrap-anywhere rounded-md bg-accent px-1.5 py-0.5 font-semibold text-accent-foreground">
              {after ?? "Value not recorded"}
            </dd>
          </div>
        </dl>
      )}
    </>
  );
}

function ChangeSteps({ facts, name }: { facts: Fact[]; name: string }) {
  return (
    <ol
      role="list"
      aria-label={name}
      className="divide-y divide-border border-y border-border"
    >
      {facts.map((fact, i) => {
        const mark = Object.prototype.hasOwnProperty.call(stepMark, fact.action)
          ? stepMark[fact.action]
          : undefined;
        const { Icon, tone, label } = mark ?? {
          Icon: History,
          tone: "bg-muted text-muted-foreground",
          label: "Change details unavailable",
        };
        const connection =
          fact.action === "connect" || fact.action === "disconnect";
        const inputPort =
          fact.port === "in" ? "Input" : fact.port && `${capitalize(fact.port)} input`;
        const outputPort = fact.source_port && `${capitalize(fact.source_port)} output`;
        return (
          <li key={i} className="grid grid-cols-[auto_minmax(0,1fr)] gap-2.5 py-2.5">
            <span className={`grid size-8 place-items-center rounded-md ${tone}`}>
              <Icon aria-hidden className="size-4" />
            </span>
            <div className="min-w-0 space-y-1.5">
              <p className="text-xs font-semibold">{label}</p>
              {connection ? (
                <div className="flex flex-wrap items-center gap-1.5">
                  <StepNode kind={fact.from} port={outputPort} />
                  <span className="inline-flex max-w-full min-w-0 items-center gap-1.5">
                    <ArrowRight aria-hidden className="size-3.5 shrink-0 text-muted-foreground" />
                    <span className="sr-only"> to </span>
                    <StepNode kind={fact.to} port={inputPort} />
                  </span>
                </div>
              ) : (
                mark && <StepNode kind={fact.kind} />
              )}
              {fact.action === "edit_field" && <SettingChange fact={fact} />}
            </div>
          </li>
        );
      })}
    </ol>
  );
}

export function Activity({
  flowId,
  projectId,
  revision,
  disabled,
  current,
  restored,
  locking,
}: {
  flowId: string;
  projectId: string | null;
  revision: string;
  disabled: boolean;
  current: () => GraphJson;
  restored: (flow: Flow) => void;
  locking: (busy: boolean) => void;
}) {
  const client = useQueryClient();
  const queryKey = activityKey(projectId, flowId);
  const url = activityUrl(flowId);
  const feed = useInfiniteQuery({
    queryKey,
    initialPageParam: null as string | null,
    queryFn: ({ pageParam }) =>
      request<ActivityPage>(
        url + (pageParam ? `?cursor=${encodeURIComponent(pageParam)}` : ""),
        { cache: "no-store" },
      ),
    getNextPageParam: (last) => last.next,
    staleTime: 0,
  });
  const dirty = useFlowEditorStore((s) => s.dirty);
  const [preview, setPreview] = useState<
    ReversalPreview & {
      id: string;
      revision: string;
      snapshot: string;
      session: number;
    }
  >();
  const [pending, setPending] = useState(false);
  const [notice, setNotice] = useState("");
  const [error, setError] = useState("");
  const [filter, setFilter] = useState<ActivityFilter>("all");
  const alive = useRef(true);
  useEffect(() => {
    alive.current = true;
    return () => {
      alive.current = false;
    };
  }, []);
  const reviewHeading = useRef<HTMLHeadingElement>(null);
  const reviewTrigger = useRef<HTMLButtonElement>(null);
  const status = useRef<HTMLParagraphElement>(null);
  useEffect(() => {
    if (preview) reviewHeading.current?.focus();
    else {
      reviewTrigger.current?.focus();
      reviewTrigger.current = null;
    }
  }, [preview]);
  useEffect(() => {
    if (notice) status.current?.focus();
  }, [notice]);
  async function review(id: string, trigger: HTMLButtonElement) {
    if (useFlowEditorStore.getState().dirty || disabled || pending) return;
    const session = useFlowEditorStore.getState().sessionId;
    const snapshot = JSON.stringify(current());
    setError("");
    setNotice("");
    setPending(true);
    try {
      const response = await previewReversal(flowId, id, revision);
      if (alive.current) {
        reviewTrigger.current = trigger;
        setPreview({ ...response, id, revision, snapshot, session });
      }
    } catch (e) {
      if (alive.current)
        setError(e instanceof Error ? e.message : "Preview failed.");
    } finally {
      if (alive.current) setPending(false);
    }
  }
  async function confirm() {
    if (!preview || pending || disabled) return;
    const unchanged = () =>
      alive.current &&
      !useFlowEditorStore.getState().dirty &&
      useFlowEditorStore.getState().sessionId === preview.session &&
      JSON.stringify(current()) === preview.snapshot;
    if (!unchanged() || preview.revision !== revision) {
      setPreview(undefined);
      setError(
        "The canvas changed. Save or discard local edits before previewing again.",
      );
      return;
    }
    setPending(true);
    locking(true);
    setError("");
    let committed = false;
    try {
      const result = await confirmReversal(
        flowId,
        preview.id,
        preview.confirmation,
      );
      committed = true;
      const flow = await loadFlow(flowId);
      if (unchanged() && flow.updated_at === result.revision) {
        restored(flow);
        setNotice("Reversal saved to activity.");
      } else if (alive.current)
        setNotice("Reversal saved. Reload when your local edits are safe.");
    } catch (e) {
      if (alive.current)
        setError(
          committed
            ? "Reversal saved. Reload to see the latest flow."
            : e instanceof Error
              ? e.message
              : "Confirmation failed. Refresh activity before retrying.",
        );
    } finally {
      void client.invalidateQueries({ queryKey });
      if (alive.current) {
        setPreview(undefined);
        setPending(false);
        locking(false);
      }
    }
  }
  const rows = feed.data?.pages.flatMap((p) => p.entries) ?? [];
  const visibleRows = filter === "all" ? rows : rows.filter((r) => r.source === filter);
  const reversed = (entry: ActivityEntry) => {
    const target = rows.find((r) => r.id === entry.reverses);
    return target
      ? `Reverses “${summarize(factCounts(target.details))}” from ${new Date(target.date).toLocaleString()}`
      : "Reverses an earlier change";
  };
  return (
    <div className="grid gap-4">
      <div>
        <h3 className="text-base font-semibold">Saved changes</h3>
      </div>
      {dirty && (
        <p
          role="status"
          className="rounded-lg border border-border p-3 text-sm"
        >
          Save or discard your pending canvas edits before reverting a saved
          change.
        </p>
      )}
      {notice && (
        <p
          ref={status}
          tabIndex={-1}
          role="status"
          className="text-sm font-medium"
        >
          {notice}
        </p>
      )}
      {error && (
        <p role="alert" className="text-sm text-destructive">
          {error}
        </p>
      )}
      {preview && (
        <section
          aria-label="Reversal preview"
          className="space-y-4 rounded-xl border border-primary/40 bg-accent/40 p-4 shadow-sm"
        >
          <h4 ref={reviewHeading} tabIndex={-1} className="font-semibold">
            <RotateCcw
              aria-hidden
              className="mr-2 inline size-4 text-primary"
            />
            Review reversal
          </h4>
          <ChangeSteps facts={preview.details} name="Reversal steps" />
          <p className="text-sm text-muted-foreground">
            Adds a reversal to this flow’s activity.
          </p>
          <div className="flex flex-wrap gap-2">
            <Button
              disabled={pending || dirty || disabled}
              onClick={() => void confirm()}
            >
              Confirm reversal
            </Button>
            <Button
              variant="outline"
              disabled={pending}
              onClick={() => setPreview(undefined)}
            >
              Cancel reversal
            </Button>
          </div>
        </section>
      )}
      <div hidden={preview !== undefined}>
        <div className="grid gap-4">
          {feed.isPending ? (
            <p role="status">Loading activity…</p>
          ) : feed.isError ? (
            <div role="alert" className="flex flex-wrap items-center justify-between gap-2 text-sm">
              Activity could not be loaded.
              <Button variant="outline" size="sm" onClick={() => void feed.refetch()}>
                Retry
              </Button>
            </div>
          ) : !rows.length ? (
            <div className="rounded-xl border border-dashed border-border p-6 text-center">
              <History
                aria-hidden
                className="mx-auto mb-2 size-6 text-muted-foreground"
              />
              <p className="font-medium">No saved changes yet</p>
              <p className="mt-1 text-sm text-muted-foreground">
                Review and save a proposal to start this flow’s history.
              </p>
            </div>
          ) : (
            <>
              <div
                role="group"
                aria-label="Filter saved changes"
                className="flex flex-wrap gap-1.5"
              >
                {FILTER_OPTIONS.map((option) => (
                  <Button
                    key={option.value}
                    type="button"
                    size="sm"
                    variant={filter === option.value ? "default" : "outline"}
                    aria-pressed={filter === option.value}
                    onClick={() => setFilter(option.value)}
                  >
                    {option.label}
                  </Button>
                ))}
              </div>
              {!visibleRows.length ? (
                <div className="rounded-xl border border-dashed border-border p-6 text-center">
                  <History
                    aria-hidden
                    className="mx-auto mb-2 size-6 text-muted-foreground"
                  />
                  <p className="font-medium">No matching changes loaded</p>
                  <p className="mt-1 text-sm text-muted-foreground">
                    Try another filter
                    {feed.hasNextPage ? " or load older changes." : "."}
                  </p>
                </div>
              ) : (
                <ol className="ml-2 space-y-4 border-l-2 border-primary/25 pl-4">
                  {visibleRows.map((entry) => (
                <li
                  key={entry.id}
                  className="assistant-event relative rounded-xl border border-border bg-card p-4 shadow-sm"
                >
                  <div className="flex items-start gap-3">
                    {entry.source === "revert" ? (
                      <RotateCcw
                        aria-hidden
                        className="mt-1 size-4 text-primary"
                      />
                    ) : (
                      <Check aria-hidden className="mt-1 size-4 text-primary" />
                    )}
                    <div className="min-w-0">
                      <p className="text-xs font-medium uppercase tracking-wide text-muted-foreground">
                        {kicker[entry.source]} ·{" "}
                        <time dateTime={entry.date}>
                          {new Date(entry.date).toLocaleString()}
                        </time>
                      </p>
                      <h4 className="font-semibold">
                        {summarize(factCounts(entry.details))}
                      </h4>
                      {entry.source === "revert" && (
                        <p className="text-xs text-muted-foreground">
                          {reversed(entry)}
                        </p>
                      )}
                    </div>
                  </div>
                  <details className="mt-1 text-sm">
                    <summary className="flex min-h-11 w-fit cursor-pointer items-center rounded-sm pr-2 font-medium text-primary hover:underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring">
                      View steps ({entry.details.length})
                    </summary>
                    <div className="mb-3">
                      <ChangeSteps facts={entry.details} name="Saved change steps" />
                    </div>
                  </details>
                  {entry.state === "available" ? (
                    <Button
                      variant="outline"
                      size="sm"
                      disabled={pending || dirty || disabled}
                      onClick={(event) => void review(entry.id, event.currentTarget)}
                    >
                      <RotateCcw aria-hidden className="size-3.5" />
                      Preview reversal
                    </Button>
                  ) : entry.state === "reverted" ? (
                    <p className="text-xs text-muted-foreground">
                      Already reverted
                    </p>
                  ) : (
                    entry.source !== "revert" && (
                      <p className="text-xs text-muted-foreground">
                        Restore the earlier configuration manually.
                      </p>
                    )
                  )}
                </li>
              ))}
                </ol>
              )}
            </>
          )}
          {feed.hasNextPage && (
            <Button
              variant="outline"
              disabled={feed.isFetchingNextPage}
              onClick={() => void feed.fetchNextPage()}
            >
              Load older changes
            </Button>
          )}
        </div>
      </div>
    </div>
  );
}
