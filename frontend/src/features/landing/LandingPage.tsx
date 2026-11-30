import { Link } from "react-router-dom";
import {
  ArrowRight,
  BookOpen,
  BrainCircuit,
  CalendarClock,
  Code2,
  Database,
  Eye,
  KeyRound,
  Plug,
  Puzzle,
  ShieldCheck,
  Sparkles,
  Workflow,
  type LucideIcon,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { DOCS_URL, docsPage } from "@/lib/links";
import { getCategoryTheme, getNodeIcon } from "@/lib/nodeVisuals";
import { cn } from "@/lib/utils";

interface Feature {
  icon: LucideIcon;
  title: string;
  body: string;
}

/** What the app does today, grouped the way a flow is made: build, run, ship. */
const GROUPS: { label: string; features: Feature[] }[] = [
  {
    label: "Build",
    features: [
      {
        icon: Sparkles,
        title: "Flow assistant",
        body: "Describe the result in plain language. The assistant proposes the nodes, settings and connections; nothing is saved until you approve it.",
      },
      {
        icon: Workflow,
        title: "Visual canvas",
        body: "Connect inputs, cleaning, joins, reshaping, data-quality checks and charts by hand, with no API key needed.",
      },
      {
        icon: Eye,
        title: "Live preview",
        body: "Inspect the rows and schema each node produces before you run the whole flow.",
      },
    ],
  },
  {
    label: "Run",
    features: [
      {
        icon: CalendarClock,
        title: "Schedules and webhooks",
        body: "Run flows on a cron schedule or from an HTTP call with parameters, and get notified when a run fails.",
      },
      {
        icon: Database,
        title: "Versioned datasets",
        body: "Every upload keeps its versions, so a scheduled run reads the same data it was built on.",
      },
      {
        icon: Plug,
        title: "Connections",
        body: "Read from SQL databases, S3, GCS, Azure Blob and REST APIs, write back to databases and storage, and keep secrets in the OS keychain.",
      },
    ],
  },
  {
    label: "Ship",
    features: [
      {
        icon: Code2,
        title: "Python export",
        body: "Export any flow as readable pandas, polars or lazy polars code that runs without Ciaren.",
      },
      {
        icon: BrainCircuit,
        title: "Machine learning",
        body: "Split, train, cross-validate, evaluate and predict on the canvas, with runs tracked in MLflow.",
      },
      {
        icon: Puzzle,
        title: "Plugins",
        body: "Add nodes, connectors and model types as signed packages, and approve their permissions before they run.",
      },
    ],
  },
];

/** A sample request and the nodes the assistant would propose for it. */
const SAMPLE_PROMPT =
  "Join orders with customers, total revenue per country and chart it";
const SAMPLE_NODES: {
  type: string;
  category: string;
  label: string;
  detail: string;
}[] = [
  {
    type: "fileInput",
    category: "input",
    label: "File Input",
    detail: "orders.csv · customers.csv",
  },
  {
    type: "join",
    category: "reshape",
    label: "Join",
    detail: "customer_id · left",
  },
  {
    type: "groupByAggregate",
    category: "reshape",
    label: "Group By Aggregate",
    detail: "country · sum(revenue)",
  },
  {
    type: "chartBar",
    category: "chart",
    label: "Bar Chart",
    detail: "revenue by country",
  },
];

function SampleFlow() {
  return (
    <figure
      aria-label="Example: a request and the flow the assistant proposes"
      className="rounded-2xl border border-border bg-card p-4 shadow-sm sm:p-5"
    >
      <div className="flex items-start gap-2 rounded-xl bg-muted/60 px-3 py-2.5 text-sm">
        <Sparkles
          className="mt-0.5 h-4 w-4 shrink-0 text-brand-600"
          aria-hidden
        />
        <p className="text-foreground">{SAMPLE_PROMPT}</p>
      </div>
      <ol className="mt-4 space-y-2">
        {SAMPLE_NODES.map((node) => {
          const theme = getCategoryTheme(node.category);
          const Icon = getNodeIcon(node.type);
          return (
            <li
              key={node.type}
              className={cn(
                "flex items-center gap-3 rounded-lg border px-3 py-2",
                theme.card,
              )}
            >
              <span
                className={cn(
                  "flex h-7 w-7 shrink-0 items-center justify-center rounded-md",
                  theme.badge,
                )}
              >
                <Icon className="h-4 w-4" aria-hidden />
              </span>
              <span className="min-w-0">
                <span className="block text-sm font-medium text-foreground">
                  {node.label}
                </span>
                <span className="block truncate text-xs text-muted-foreground">
                  {node.detail}
                </span>
              </span>
            </li>
          );
        })}
      </ol>
      <figcaption className="mt-4 flex items-center gap-2 text-xs text-muted-foreground">
        <ShieldCheck className="h-3.5 w-3.5" aria-hidden />
        You review the proposal, then save, run and export it.
      </figcaption>
    </figure>
  );
}

export function LandingPage() {
  return (
    <div className="mx-auto max-w-6xl px-6 py-10 sm:py-14">
      <section className="grid items-center gap-10 lg:grid-cols-[1.1fr_1fr]">
        <div>
          <p className="text-sm font-medium text-brand-700">
            Open source · local-first
          </p>
          <h1 className="mt-3 text-4xl font-bold tracking-tight sm:text-5xl">
            Describe the pipeline. Review it. Keep the code.
          </h1>
          <p className="mt-4 max-w-xl text-base text-muted-foreground sm:text-lg">
            Build data and machine-learning flows on a canvas, or ask the Flow
            assistant to draft them with your own provider API key. Preview
            every step, schedule runs, and export the same logic as pandas or
            polars Python.
          </p>
          <div className="mt-7 flex flex-wrap items-center gap-3">
            <Button asChild size="lg">
              <Link to="/flows">
                Open the editor <ArrowRight className="h-4 w-4" />
              </Link>
            </Button>
            <Button asChild size="lg" variant="outline">
              <Link to="/connections">
                <KeyRound className="h-4 w-4" /> Add an assistant key
              </Link>
            </Button>
            <Button asChild size="lg" variant="ghost">
              <a href={DOCS_URL} target="_blank" rel="noreferrer">
                <BookOpen className="h-4 w-4" /> Docs
              </a>
            </Button>
          </div>
          <p className="mt-4 text-xs text-muted-foreground">
            The assistant is optional. Building by hand needs no key.{" "}
            <a
              href={docsPage("guide/flow-assistant-quick-start")}
              target="_blank"
              rel="noreferrer"
              className="font-medium text-foreground underline-offset-4 hover:underline"
            >
              AI quick start
            </a>
          </p>
        </div>
        <SampleFlow />
      </section>

      <section
        className="mt-16 grid gap-8 md:grid-cols-3"
        aria-label="What you can do with Ciaren"
      >
        {GROUPS.map((group) => (
          <div key={group.label}>
            <h2 className="border-b border-border pb-2 text-xs font-semibold uppercase tracking-wider text-muted-foreground">
              {group.label}
            </h2>
            <ul className="mt-4 space-y-5">
              {group.features.map((f) => (
                <li key={f.title} className="flex gap-3">
                  <f.icon
                    className="mt-0.5 h-5 w-5 shrink-0 text-brand-600"
                    aria-hidden
                  />
                  <div>
                    <h3 className="font-semibold">{f.title}</h3>
                    <p className="mt-1 text-sm text-muted-foreground">
                      {f.body}
                    </p>
                  </div>
                </li>
              ))}
            </ul>
          </div>
        ))}
      </section>
    </div>
  );
}
