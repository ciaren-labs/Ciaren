import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { ReactFlowProvider } from "@xyflow/react";
import { TooltipProvider } from "@/components/ui/tooltip";
import type { GraphJson } from "@/features/flows/types";
import { useFlowEditorStore } from "@/stores/flowEditorStore";
import { AssistantPanel } from "../AssistantPanel";
import { Activity } from "../Activity";
import { Thinking } from "../ReplyCards";

type Call = { method: string; path: string; body: Record<string, unknown> | undefined };
type Handler = (call: Call) => unknown;

let calls: Call[] = [];
let routes: Record<string, Handler> = {};
const turn = (call: Call) => call.method === "POST" && call.path.endsWith("/turn");
const turns = () => calls.filter(turn);

function respond(body: unknown, status = 200) {
  return {
    ok: status < 400,
    status,
    headers: new Headers({ "content-type": "application/json" }),
    json: async () => body,
    text: async () => JSON.stringify(body),
  };
}

const conflict = (body: unknown) =>
  new Response(JSON.stringify(body), { status: 409, headers: { "content-type": "application/json" } });

beforeEach(() => {
  calls = [];
  routes = {
    "GET /api/assistant/status": () => ({ provider: "deepseek", state: "configured", model: "deepseek-chat" }),
  };
  vi.stubGlobal("matchMedia", (query: string) => ({ matches: false, media: query }));
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init: RequestInit = {}) => {
      const call: Call = {
        method: init.method ?? "GET",
        path: url.split("?")[0],
        body: typeof init.body === "string" ? JSON.parse(init.body) : undefined,
      };
      calls.push(call);
      const handler = routes[`${call.method} ${call.path}`];
      const result = handler ? await handler(call) : [];
      return result instanceof Response ? result : respond(result);
    }),
  );
});

afterEach(() => {
  vi.unstubAllGlobals();
  useFlowEditorStore.setState({ dirty: false });
});

const base: GraphJson = {
  nodes: [
    { id: "i1", type: "fileInput", position: { x: 0, y: 0 }, data: { label: "Orders", config: { dataset_id: "d1", dataset_version: 1 } } },
    { id: "l1", type: "limitRows", position: { x: 200, y: 0 }, data: { label: "Limit", config: { n: 10 } } },
  ],
  edges: [{ id: "e1", source: "i1", target: "l1" }],
} as never;

const proposal = (extra: Record<string, unknown> = {}) => ({
  message: "Review the proposed canvas changes.",
  proposal: "a".repeat(32),
  delta: {
    added: [{ id: "s1", type: "sortRows", position: { x: 400, y: 0 }, data: { label: "Sort", config: { columns: ["amount"] } } }],
    changed: [{ ...base.nodes[1], data: { label: "Limit", config: { n: 100 } } }],
    connected: [{ id: "e2", source: "l1", target: "s1" }],
    disconnected: [],
  },
  ...extra,
});

const datasets = [
  {
    id: "d1",
    name: "orders",
    source_type: "csv",
    latest_version: 2,
    is_disabled: false,
    column_schema: [
      { name: "customer_id", type: "integer" },
      { name: "email", type: "string" },
      { name: "shipping_cost", type: "float" },
    ],
    column_profile: [{ name: "email", null_count: 3 }],
  },
  { id: "d2", name: "customers", source_type: "csv", latest_version: 1, is_disabled: false, column_schema: [{ name: "customer_id", type: "integer" }] },
  { id: "d3", name: "catalog", source_type: "csv", latest_version: 1, is_disabled: false, column_schema: [{ name: "sku", type: "string" }] },
];

function setup(
  options: {
    graph?: GraphJson;
    disabled?: boolean;
    datasets?: unknown[];
    save?: () => Promise<string | null>;
  } = {},
) {
  let canvas = options.graph ?? base;
  const restored = vi.fn();
  const save = vi.fn(options.save ?? (async () => null));
  const focusPalette = vi.fn();
  const saved = vi.fn((_: string, graph: GraphJson) => {
    canvas = graph;
  });
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const tree = (list: unknown[], revision = "2026-01-01T00:00:00") => (
    <QueryClientProvider client={client}>
      <MemoryRouter>
        <ReactFlowProvider>
          <TooltipProvider>
            <AssistantPanel
              flowId="f1"
              flowName="Orders"
              projectId="p1"
              revision={revision}
              disabled={options.disabled ?? false}
              datasets={list as never}
              validation={{ errors: [], warnings: [] } as never}
              restored={restored}
              current={() => canvas}
              saved={saved}
              save={save}
              focusPalette={focusPalette}
            />
          </TooltipProvider>
        </ReactFlowProvider>
      </MemoryRouter>
    </QueryClientProvider>
  );
  const view = render(tree(options.datasets ?? datasets));
  return {
    restored,
    save,
    saved,
    focusPalette,
    canvas: () => canvas,
    rerender: (list: unknown[], revision?: string) => view.rerender(tree(list, revision)),
  };
}

async function openPanel() {
  fireEvent.click(screen.getByRole("button", { name: /^Assistant(, new reply)?$/ }));
  const panel = screen.getByRole("dialog", { name: /Flow assistant/ });
  const textarea = await within(panel).findByRole("textbox", { name: "Request" });
  return { panel, textarea };
}

async function ask(text: string, submit = "Create proposal") {
  const { textarea } = await openPanelIfClosed();
  fireEvent.change(textarea, { target: { value: text } });
  fireEvent.click(screen.getByRole("button", { name: submit }));
}

async function openPanelIfClosed() {
  if (!screen.queryByRole("dialog", { name: /Flow assistant/ })) return openPanel();
  return { panel: screen.getByRole("dialog"), textarea: screen.getByRole("textbox", { name: "Request" }) };
}

function deferred<T>() {
  let resolve!: (value: T) => void;
  const promise = new Promise<T>((r) => (resolve = r));
  return { promise, resolve };
}

describe("docked assistant panel (AC-U1)", () => {
  it("is non-modal, focuses the request and returns focus to its opener on Escape", async () => {
    setup();
    const opener = screen.getByRole("button", { name: "Assistant" });
    const { panel, textarea } = await openPanel();
    expect(panel).not.toHaveAttribute("aria-modal", "true");
    expect(document.querySelector("[data-state].fixed.inset-0")).toBeNull();
    await waitFor(() => expect(textarea).toHaveFocus());
    fireEvent.keyDown(textarea, { key: "Escape" });
    expect(screen.queryByRole("dialog", { name: /Flow assistant/ })).not.toBeInTheDocument();
    expect(opener).toHaveFocus();
  });

  it("keeps the composer compact without dropping its hints", async () => {
    const height = vi.spyOn(HTMLTextAreaElement.prototype, "scrollHeight", "get").mockReturnValue(96);
    setup({ graph: { nodes: [], edges: [] } as never });
    const { panel, textarea } = await openPanel();
    // The shortcut is announced on the field instead of a footer hint that truncated.
    expect(textarea).toHaveAttribute("aria-keyshortcuts", "Control+Enter Meta+Enter");
    expect(within(panel).queryByText(/Ctrl\+Enter/)).not.toBeInTheDocument();
    expect(within(panel).getByText("deepseek-chat")).toBeInTheDocument();
    // The request field grows with its text up to a cap, then scrolls.
    fireEvent.change(textarea, { target: { value: "Keep 100 rows" } });
    expect(textarea.style.height).toBe("96px");
    height.mockReturnValue(900);
    fireEvent.change(textarea, { target: { value: "Keep 100 rows, sorted by amount" } });
    expect(textarea.style.height).toBe("160px");
    height.mockRestore();
    fireEvent.change(screen.getByLabelText("Input dataset"), { target: { value: "d1" } });
    const right = screen.getByLabelText("Right input for Join");
    expect(right).not.toHaveAccessibleDescription();
    fireEvent.change(right, { target: { value: "d2" } });
    expect(right).toHaveAccessibleDescription(
      "The first dataset is the left input. A left Join keeps every row from it.",
    );
  });

  it("keeps an in-flight request alive when the panel closes", async () => {
    const pending = deferred<unknown>();
    routes["POST /api/assistant/flows/f1/turn"] = () => pending.promise;
    setup();
    await ask("Keep 100 rows");
    fireEvent.click(screen.getByRole("button", { name: "Close assistant" }));
    await act(async () => pending.resolve(proposal()));
    expect(calls.some((c) => c.method === "DELETE")).toBe(false);
    expect(screen.getByRole("button", { name: "Assistant, new reply" })).toBeInTheDocument();
    await openPanel();
    expect(await screen.findByRole("button", { name: "Apply and save" })).toBeEnabled();
  });

  it("keeps the proposal and request after Inspect on canvas", async () => {
    routes["POST /api/assistant/flows/f1/turn"] = () => proposal();
    setup();
    await ask("Keep 100 rows");
    fireEvent.click(await screen.findByRole("button", { name: "Inspect on canvas" }));
    expect(screen.getByRole("dialog", { name: /Flow assistant/ })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Apply and save" })).toBeInTheDocument();
    expect(within(screen.getByRole("list", { name: "Conversation" })).getByText("Keep 100 rows")).toBeInTheDocument();
  });
});

describe("conversation thread (AC-U2)", () => {
  it("lists requests and replies in order and keeps them across close and reopen", async () => {
    let n = 0;
    routes["POST /api/assistant/flows/f1/turn"] = () => ({ message: `Answer ${++n}` });
    setup();
    await ask("First question");
    await screen.findByText("Answer 1");
    await ask("Second question");
    await screen.findByText("Answer 2");
    fireEvent.click(screen.getByRole("button", { name: "Close assistant" }));
    await openPanel();
    const thread = screen.getByRole("list", { name: "Conversation" });
    const items = Array.from(thread.children).map((li) => li.textContent ?? "");
    expect(items.map((t) => t.match(/First question|Answer 1|Second question|Answer 2/)?.[0])).toEqual([
      "First question",
      "Answer 1",
      "Second question",
      "Answer 2",
    ]);
  });

  it("copies the original multiline prompt and re-announces consecutive successes", async () => {
    const prompt = "Train a model\nusing the latest orders";
    const asked = {
      message: "Which column is the target?",
      reason: "needs_choice",
      ask: "Choose the target column",
      choices: [{ label: "churn", reply: "c2: churn" }],
    };
    let resolveSecondCopy: (() => void) | undefined;
    const writeText = vi.fn()
      .mockResolvedValueOnce(undefined)
      .mockImplementationOnce(() => new Promise<void>((resolve) => {
        resolveSecondCopy = resolve;
      }));
    vi.stubGlobal("navigator", Object.assign(Object.create(navigator), {
      clipboard: { writeText },
    }));
    routes["POST /api/assistant/flows/f1/turn"] = () => asked;
    setup();
    await ask(prompt);
    const choices = await screen.findByRole("group", { name: "Which column is the target?" });
    routes["POST /api/assistant/flows/f1/turn"] = () => ({ message: "Training proposal ready." });
    fireEvent.click(within(choices).getByRole("button", { name: "churn" }));
    await screen.findByText("Training proposal ready.");

    const request = within(screen.getByRole("list", { name: "Conversation" })).getAllByRole("listitem")[0];
    expect(request.querySelector(".whitespace-pre-wrap")?.textContent).toBe(prompt);
    vi.useFakeTimers();
    try {
      await act(async () => {
        fireEvent.click(within(request).getByRole("button", { name: "Copy prompt" }));
        await Promise.resolve();
      });

      expect(writeText).toHaveBeenCalledWith(prompt);
      expect(writeText).toHaveBeenCalledTimes(1);
      expect(within(request).getByRole("button", { name: "Copied prompt" })).toHaveTextContent("Copied");
      expect(screen.getByText("Prompt copied")).toHaveAttribute("aria-live", "polite");

      await act(async () => {
        fireEvent.click(within(request).getByRole("button", { name: "Copied prompt" }));
        await Promise.resolve();
      });
      expect(writeText).toHaveBeenCalledTimes(2);
      expect(screen.queryByText("Prompt copied")).not.toBeInTheDocument();

      await act(async () => {
        resolveSecondCopy?.();
        await Promise.resolve();
      });
      expect(screen.getByText("Prompt copied")).toHaveAttribute("aria-live", "polite");

      await act(async () => {
        await vi.advanceTimersByTimeAsync(2000);
      });
      expect(screen.queryByText("Prompt copied")).not.toBeInTheDocument();
      expect(within(request).getByRole("button", { name: "Copy prompt" })).toHaveTextContent("Copy");
    } finally {
      vi.useRealTimers();
    }
  });

  it("does not announce success when copying the prompt fails", async () => {
    const prompt = "Keep 100 rows";
    const writeText = vi.fn().mockRejectedValue(new Error("Clipboard unavailable"));
    vi.stubGlobal("navigator", Object.assign(Object.create(navigator), {
      clipboard: { writeText },
    }));
    routes["POST /api/assistant/flows/f1/turn"] = () => ({ message: "Answer" });
    setup();
    await ask(prompt);
    await screen.findByText("Answer");

    const request = within(screen.getByRole("list", { name: "Conversation" })).getAllByRole("listitem")[0];
    fireEvent.click(within(request).getByRole("button", { name: "Copy prompt" }));

    await waitFor(() => expect(writeText).toHaveBeenCalledWith(prompt));
    expect(within(request).getByRole("button", { name: "Copy prompt" })).toHaveTextContent("Copy");
    expect(screen.queryByText("Prompt copied")).not.toBeInTheDocument();
  });
});

describe("proposal card (AC-U3, AC-U6)", () => {
  it("compares drafts without saving, applies the chosen earlier draft and retires its alternatives", async () => {
    const first = proposal({ message: "Keep a sample", proposal: "first" });
    const second = proposal({
      message: "Keep fewer rows", proposal: "second",
      delta: { ...first.delta, changed: [{ ...base.nodes[1], data: { label: "Limit", config: { n: 5 } } }] },
    });
    routes["POST /api/assistant/flows/f1/turn"] = () => turns().length === 1 ? first : second;
    routes["POST /api/assistant/flows/f1/apply"] = () => ({ revision: "r2" });
    const { saved } = setup();
    await ask("Sample the orders");
    await screen.findByRole("button", { name: "Apply and save" });
    await ask("Sample fewer orders");
    const options = await screen.findByRole("group", { name: "Compare proposals" });
    expect(within(options).getByRole("radio", { name: /Option 2.*Keep fewer rows.*5 rows/ })).toBeChecked();
    fireEvent.click(within(options).getByRole("radio", { name: /Option 1.*Keep a sample/ }));
    expect(saved).not.toHaveBeenCalled();
    expect(calls.filter((c) => c.path.endsWith("/apply"))).toEqual([]);
    fireEvent.click(screen.getByRole("button", { name: "Apply and save" }));
    await waitFor(() => expect(saved).toHaveBeenCalledTimes(1));
    expect(calls.filter((c) => c.path.endsWith("/apply")).map((c) => c.body)).toEqual([{ proposal: "first" }]);
    expect(saved.mock.calls[0][1].nodes.find((n) => n.id === "l1")?.data.config.n).toBe(100);
    expect(screen.queryByRole("button", { name: "Apply and save" })).not.toBeInTheDocument();
  });

  it("retires open options after a revision-only save", async () => {
    routes["POST /api/assistant/flows/f1/turn"] = () => proposal();
    const view = setup();
    await ask("Keep 100 rows");
    await screen.findByRole("button", { name: "Apply and save" });
    view.rerender(datasets, "2026-01-01T00:00:02");
    expect(screen.getByText("Earlier flow revision")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Apply and save" })).not.toBeInTheDocument();
  });

  it("distinguishes sum and mean when regenerating the same request", async () => {
    routes["POST /api/assistant/flows/f1/turn"] = () => proposal({
      delta: {
        added: [{
          id: "g1", type: "groupByAggregate", position: { x: 400, y: 0 },
          data: { label: "Group By", config: {
            group_by: ["city"], aggregations: { units: turns().length === 1 ? "sum" : "mean" },
          } },
        }],
        changed: [], connected: [], disconnected: [],
      },
    });
    setup();
    await ask("Summarize units by city");
    fireEvent.click(await screen.findByRole("button", { name: "Regenerate" }));
    const options = await screen.findByRole("group", { name: "Compare proposals" });
    expect(within(options).getByRole("radio", { name: /Option 1.*sum\(units\)/ })).toBeInTheDocument();
    expect(within(options).getByRole("radio", { name: /Option 2.*mean\(units\)/ })).toBeChecked();
    expect(within(options).queryByText("Review the proposed canvas changes.")).not.toBeInTheDocument();
  });

  it("uses each option's expiry and leaves the other draft available after discarding one", async () => {
    routes["POST /api/assistant/flows/f1/turn"] = () =>
      proposal({ expires_in: turns().length === 1 ? 0 : 180 });
    setup();
    await ask("Keep ten rows");
    await screen.findByText("Proposal expired");
    await ask("Try twenty");
    const options = await screen.findByRole("group", { name: "Compare proposals" });
    expect(screen.getByRole("button", { name: "Apply and save" })).toBeEnabled();
    fireEvent.click(within(options).getByRole("radio", { name: /Option 1/ }));
    expect(screen.getByText("Proposal expired")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Apply and save" })).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Discard" }));
    expect(screen.getByRole("button", { name: "Apply and save" })).toBeEnabled();
    expect(screen.queryByRole("group", { name: "Compare proposals" })).not.toBeInTheDocument();
  });

  it("keeps a proposal available when the next request fails", async () => {
    routes["POST /api/assistant/flows/f1/turn"] = () =>
      turns().length === 1 ? proposal() : new Response(null, { status: 503 });
    setup();
    await ask("Keep 100 rows");
    await screen.findByRole("button", { name: "Apply and save" });
    await ask("Try another approach");
    await screen.findByRole("button", { name: "Retry" });
    expect(screen.getByRole("button", { name: "Apply and save" })).toBeEnabled();
  });

  it("summarises the proposal, focuses its heading and announces it", async () => {
    routes["POST /api/assistant/flows/f1/turn"] = () => proposal();
    setup();
    await ask("Keep 100 rows");
    const heading = await screen.findByRole("heading", { name: "Proposed changes" });
    await waitFor(() => expect(heading).toHaveFocus());
    expect(screen.getByText("1 new node · 1 updated setting · 1 connection")).toBeInTheDocument();
    expect(screen.getByText("Proposal ready: 1 new node, 1 updated setting, 1 connection")).toBeInTheDocument();
    expect(screen.getByText(/Expires in 3:00/)).toBeInTheDocument();
    const actions = within(screen.getByRole("group", { name: "Proposal actions" })).getAllByRole("button");
    expect(actions.map((b) => b.textContent)).toEqual(["Apply and save", "Regenerate", "Edit request", "Discard"]);
    for (const action of actions) expect(action).toBeEnabled();
  });

  it("uses the server expiry and turns Apply into Regenerate when expired", async () => {
    routes["POST /api/assistant/flows/f1/turn"] = () => proposal({ expires_in: 0 });
    setup();
    await ask("Keep 100 rows");
    expect(await screen.findByText("Proposal expired")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Apply and save" })).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Regenerate" }));
    await waitFor(() => expect(turns()).toHaveLength(2));
    expect(turns()[1].body?.question).toBe("Keep 100 rows");
  });

  it.each(["step_limit", "timeout", "provider_error"])(
    "flags a %s draft as unchecked before it can be applied",
    async (reason) => {
      routes["POST /api/assistant/flows/f1/turn"] = () =>
        proposal({ reason, message: "Review this unvalidated draft carefully." });
      setup();
      await ask("Keep 100 rows");
      const note = await screen.findByRole("note");
      expect(note).toHaveTextContent(/not checked/i);
      expect(note).toHaveTextContent("Review this unvalidated draft carefully.");
      expect(screen.getByRole("button", { name: "Apply and save" })).toBeInTheDocument();
    },
  );

  it("shows the assistant's summary of a checked proposal", async () => {
    routes["POST /api/assistant/flows/f1/turn"] = () =>
      proposal({ message: "Sorted by amount, then kept 100 rows." });
    setup();
    await ask("Keep 100 rows");
    expect(await screen.findByText("Sorted by amount, then kept 100 rows.")).toBeInTheDocument();
    expect(screen.queryByRole("note")).not.toBeInTheDocument();
  });

  it("does not apply a proposal whose time ran out while the tab was hidden", async () => {
    routes["POST /api/assistant/flows/f1/turn"] = () => proposal();
    setup();
    await ask("Keep 100 rows");
    const apply = await screen.findByRole("button", { name: "Apply and save" });
    // A hidden tab throttles the countdown timer, so the clock moves without a tick.
    const now = Date.now();
    vi.spyOn(Date, "now").mockReturnValue(now + 181_000);
    fireEvent.click(apply);
    expect(await screen.findByText("Proposal expired")).toBeInTheDocument();
    expect(calls.filter((c) => c.path.endsWith("/apply"))).toHaveLength(0);
    vi.restoreAllMocks();
  });

  it("lists the notes under a proposal's one-line summary", async () => {
    routes["POST /api/assistant/flows/f1/turn"] = () =>
      proposal({ message: "Sorts and keeps rows.", notes: ["Sorted by amount", "Keeps 100 rows"] });
    setup();
    await ask("Keep 100 rows");
    const notes = await screen.findByRole("list", { name: "Details" });
    expect(within(notes).getAllByRole("listitem").map((li) => li.textContent)).toEqual([
      "Sorted by amount",
      "Keeps 100 rows",
    ]);
  });

  it("offers the assistant's question as choices and sends the pick back", async () => {
    const asked = {
      message: "Which column is the target?",
      reason: "needs_choice",
      ask: "Which column of d0 is the target?",
      choices: [
        { label: "churn (two values)", reply: "c2: c2 (two values)" },
        { label: "plan", reply: "c0: c0" },
      ],
    };
    routes["POST /api/assistant/flows/f1/turn"] = () => asked;
    setup();
    await ask("Train a model");
    const choices = await screen.findByRole("group", { name: "Which column is the target?" });
    expect(screen.getByText("The assistant asks: Which column is the target?")).toBeInTheDocument();
    expect(within(choices).getAllByRole("button").map((b) => b.textContent)).toEqual([
      "churn (two values)",
      "plan",
    ]);
    routes["POST /api/assistant/flows/f1/turn"] = () => proposal();
    fireEvent.click(within(choices).getByRole("button", { name: "churn (two values)" }));
    await waitFor(() => expect(turns()).toHaveLength(2));
    expect(turns()[1].body?.question).toBe("Train a model");
    expect(turns()[1].body?.clarifications).toEqual([
      { question: "Which column of d0 is the target?", answer: "c2: c2 (two values)" },
    ]);
    // The thread shows the pick, and a pick cannot be sent twice.
    expect(await screen.findByText("churn (two values)", { selector: ".assistant-request *" })).toBeInTheDocument();
    expect(within(choices).getByRole("button", { name: "churn (two values)" })).toBeDisabled();
    expect(turns()[0].body?.clarifications).toBeUndefined();
  });

  it("puts the request back in the composer on Edit request and drops the proposal on Discard", async () => {
    routes["POST /api/assistant/flows/f1/turn"] = () => proposal();
    setup();
    await ask("Keep 100 rows");
    fireEvent.click(await screen.findByRole("button", { name: "Edit request" }));
    const textarea = screen.getByRole("textbox", { name: "Request" });
    expect(textarea).toHaveValue("Keep 100 rows");
    expect(textarea).toHaveFocus();
    fireEvent.click(screen.getByRole("button", { name: "Discard" }));
    expect(screen.queryByRole("button", { name: "Apply and save" })).not.toBeInTheDocument();
    expect(screen.getByText("Discarded")).toBeInTheDocument();
  });
});

describe("guidance card (AC-U4, F2)", () => {
  it.each([
    ["unsupported_node", "This step is not available yet"],
    ["locked_node", "This node is locked"],
    ["multiple_inputs", "Several inputs on the canvas"],
    ["no_dataset", "Choose a dataset first"],
    ["ml_disabled", "Machine learning is turned off"],
    ["no_failed_run", "No failed run to diagnose"],
    ["budget_exhausted", "Request budget used up"],
    ["provider_no_tools", "This model cannot edit flows"],
    ["abstained", "The assistant was not confident"],
    ["no_change", "Nothing to change"],
    ["validation_failed", "The proposal did not pass checks"],
    ["step_limit", "Too many steps for one request"],
    ["timeout", "The request took too long"],
    ["provider_error", "The provider stopped responding"],
    ["canvas_limit", "The canvas is too large"],
  ])("explains %s in plain copy with the server message as support", async (reason, title) => {
    routes["POST /api/assistant/flows/f1/turn"] = () => ({ message: `Server detail for ${reason}.`, reason });
    setup();
    await ask("Pivot by month");
    const heading = await screen.findByRole("heading", { name: title });
    const card = within(heading.closest("article")!);
    expect(card.getByText(`Server detail for ${reason}.`)).toBeInTheDocument();
    expect(card.getByTestId("guidance-explanation").textContent).toMatch(/^[A-Z].+\.$/);
    expect(card.queryByText("Supported")).not.toBeInTheDocument();
  });

  it("lists supported capabilities only when the server sends them", async () => {
    routes["POST /api/assistant/flows/f1/turn"] = () => ({
      message: "Pivoting is not available.",
      reason: "unsupported_node",
      supported: ["Limit rows", "Sort rows"],
    });
    setup();
    await ask("Pivot by month");
    await screen.findByRole("heading", { name: "This step is not available yet" });
    expect(screen.getByText("Supported")).toBeInTheDocument();
    expect(screen.getByText("Sort rows")).toBeInTheDocument();
  });

  it("falls back to a generic title without a hardcoded capability list", async () => {
    routes["POST /api/assistant/flows/f1/turn"] = () => ({ message: "No supported change was identified." });
    setup();
    await ask("Pivot by month");
    expect(await screen.findByRole("heading", { name: "No change proposed" })).toBeInTheDocument();
    expect(screen.getByText("No supported change was identified.")).toBeInTheDocument();
    expect(screen.queryByText("Supported")).not.toBeInTheDocument();
    expect(screen.queryByText(/edits file flows/)).not.toBeInTheDocument();
  });

  const refusal = (action: string, target?: string) => ({
    message: "The assistant stopped.",
    reason: "abstained",
    suggestions: [{ label: `Do ${action}`, action, ...(target && { target }) }],
  });

  it.each([
    ["retry", false],
    ["share_names", true],
  ])("%s regenerates the request", async (action, shareNames) => {
    routes["POST /api/assistant/flows/f1/turn"] = () => refusal(action);
    setup();
    await ask("Pivot by month");
    fireEvent.click(await screen.findByRole("button", { name: `Do ${action}` }));
    await waitFor(() => expect(turns()).toHaveLength(2));
    expect(turns()[1].body).toMatchObject({ question: "Pivot by month", share_names: shareNames });
  });

  it("switch_mode switches to the target mode", async () => {
    routes["POST /api/assistant/flows/f1/turn"] = () => refusal("switch_mode", "docs");
    setup();
    await ask("Pivot by month");
    fireEvent.click(await screen.findByRole("button", { name: "Do switch_mode" }));
    expect(screen.getByRole("button", { name: "Guides" })).toHaveAttribute("aria-pressed", "true");
    expect(turns()).toHaveLength(1);
  });

  it.each([
    ["open_docs", "https://ciaren.com/docs/stable/guide/scheduling", "https://ciaren.com/docs/stable/guide/scheduling"],
    ["open_docs", undefined, "https://ciaren.com/docs/stable/guide/flow-assistant"],
    ["open_docs", "javascript:alert(1)", "https://ciaren.com/docs/stable/guide/flow-assistant"],
    ["enable_ml", undefined, "/settings"],
  ])("%s with target %s links to %s", async (action, target, href) => {
    routes["POST /api/assistant/flows/f1/turn"] = () => refusal(action, target);
    setup();
    await ask("Pivot by month");
    expect(await screen.findByRole("link", { name: `Do ${action}` })).toHaveAttribute("href", href);
  });

  it("manual_edit closes the panel and focuses the palette", async () => {
    routes["POST /api/assistant/flows/f1/turn"] = () => refusal("manual_edit");
    const { focusPalette } = setup();
    await ask("Pivot by month");
    fireEvent.click(await screen.findByRole("button", { name: "Do manual_edit" }));
    expect(screen.queryByRole("dialog", { name: /Flow assistant/ })).not.toBeInTheDocument();
    await waitFor(() => expect(focusPalette).toHaveBeenCalled());
  });

  it("save saves through the editor and regenerates on the new revision", async () => {
    routes["POST /api/assistant/flows/f1/turn"] = () => refusal("save");
    const { save } = setup({ save: async () => "2026-01-01T00:00:05" });
    await ask("Pivot by month");
    fireEvent.click(await screen.findByRole("button", { name: "Do save" }));
    await waitFor(() => expect(turns()).toHaveLength(2));
    expect(save).toHaveBeenCalledTimes(1);
    expect(turns()[1].body).toMatchObject({ question: "Pivot by month", revision: "2026-01-01T00:00:05" });
  });

  it("does not regenerate when the save fails", async () => {
    routes["POST /api/assistant/flows/f1/turn"] = () => refusal("save");
    const { save } = setup({ save: async () => null });
    await ask("Pivot by month");
    fireEvent.click(await screen.findByRole("button", { name: "Do save" }));
    await waitFor(() => expect(save).toHaveBeenCalled());
    await act(async () => {});
    expect(turns()).toHaveLength(1);
  });
});

describe("diagnosis card", () => {
  const fix = 'In the Filter Rows node "Completed orders", change the column status to order_status. Change no other node.';
  const diagnosis = (extra: Record<string, unknown> = {}) => ({
    message: "Completed orders failed. The column status is not in the input of this step.",
    diagnosis: {
      kind: "missing_column",
      summary: "The column status is not in the input of this step.",
      next_step: "Change the Filter Rows column from status to order_status.",
      node_id: "l1",
      node_label: "Completed orders",
      node_type: "Filter Rows",
      missing_column: "status",
      columns: ["order_id", "order_status", "revenue"],
      closest_column: "order_status",
      advice: "Inspect the upstream column types in the local preview.",
      ...extra,
    },
    suggestions: [{ label: "Use order_status", action: "build_request", target: fix }],
  });

  async function diagnose() {
    setup();
    const { panel } = await openPanel();
    fireEvent.click(within(panel).getByRole("button", { name: "Diagnose" }));
    await ask("Why did the last run fail?", "Diagnose flow");
    const heading = await screen.findByRole("heading", { name: "Completed orders failed" });
    return within(heading.closest("article")!);
  }

  it("names the failing node, the missing column, the closest one and the next step", async () => {
    routes["POST /api/assistant/flows/f1/turn"] = () => diagnosis();
    const card = await diagnose();
    expect(card.getByText("Filter Rows")).toBeInTheDocument();
    expect(card.getByText("Missing").nextElementSibling).toHaveTextContent("status");
    expect(card.getByText("Closest").nextElementSibling).toHaveTextContent("order_status");
    expect(within(card.getByRole("list", { name: "Input columns" })).getAllByRole("listitem").map((li) => li.textContent)).toEqual([
      "order_id",
      "order_status",
      "revenue",
    ]);
    expect(card.getByText("Next step").nextElementSibling).toHaveTextContent(
      "Change the Filter Rows column from status to order_status.",
    );
    expect(card.getByText("Inspect the upstream column types in the local preview.")).toBeInTheDocument();
    // The card replaces the generic guidance; the combined message is not repeated.
    expect(card.queryByText(/^Completed orders failed\. /)).not.toBeInTheDocument();
    fireEvent.click(card.getByRole("button", { name: "Inspect node" }));
    expect(useFlowEditorStore.getState().selectedNodeId).toBe("l1");
  });

  it("fills in a Build request scoped to the node without sending it", async () => {
    routes["POST /api/assistant/flows/f1/turn"] = () => diagnosis();
    const card = await diagnose();
    fireEvent.click(card.getByRole("button", { name: "Use order_status" }));
    expect(screen.getByRole("button", { name: "Build" })).toHaveAttribute("aria-pressed", "true");
    expect(screen.getByRole("textbox", { name: "Request" })).toHaveValue(fix);
    expect(turns()).toHaveLength(1);
  });

  it("omits the inspector link and column details the server did not send", async () => {
    routes["POST /api/assistant/flows/f1/turn"] = () => ({
      message: "The run exceeded its time limit or stopped before it finished.",
      diagnosis: {
        kind: "timeout",
        summary: "The run exceeded its time limit or stopped before it finished.",
        next_step: "Run the flow again, or reduce the input with Limit Rows before the slow step.",
      },
    });
    setup();
    const { panel } = await openPanel();
    fireEvent.click(within(panel).getByRole("button", { name: "Diagnose" }));
    await ask("Why?", "Diagnose flow");
    const card = within((await screen.findByRole("heading", { name: "The run failed" })).closest("article")!);
    expect(card.queryByRole("button", { name: "Inspect node" })).not.toBeInTheDocument();
    expect(card.queryByText("Missing")).not.toBeInTheDocument();
    expect(card.queryByRole("button")).not.toBeInTheDocument();
  });
});

describe("conflicts and unsaved canvas (F3)", () => {
  it("shows a 409 disabled_flow as guidance, not a failure", async () => {
    routes["POST /api/assistant/flows/f1/turn"] = () =>
      conflict({ detail: "Server conflict detail.", reason: "disabled_flow" });
    setup();
    await ask("Keep 100 rows");
    expect(await screen.findByRole("heading", { name: "This flow is disabled" })).toBeInTheDocument();
    expect(screen.getByText("Server conflict detail.")).toBeInTheDocument();
    expect(screen.queryByText("Request failed")).not.toBeInTheDocument();
  });

  it("keeps other 409 responses as failures", async () => {
    routes["POST /api/assistant/flows/f1/turn"] = () => conflict({ detail: "Stale revision." });
    setup();
    await ask("Keep 100 rows");
    expect(await screen.findByRole("heading", { name: "Request failed" })).toBeInTheDocument();
    expect(screen.getByText("Stale revision.")).toBeInTheDocument();
  });

  it("offers Retry and Edit request on the latest failed or cancelled request only", async () => {
    let n = 0;
    routes["POST /api/assistant/flows/f1/turn"] = () =>
      ++n === 1 ? conflict({ detail: "Stale revision." }) : new Promise(() => {});
    setup();
    await ask("Keep 100 rows");
    const failed = (await screen.findByRole("heading", { name: "Request failed" })).closest("article")!;
    fireEvent.click(within(failed).getByRole("button", { name: "Retry" }));
    await waitFor(() => expect(turns()).toHaveLength(2));
    expect(turns()[1].body?.question).toBe("Keep 100 rows");
    // The older failure is history now; only the newest request offers actions.
    expect(within(failed).queryByRole("button", { name: "Retry" })).not.toBeInTheDocument();
    fireEvent.click(await screen.findByRole("button", { name: "Cancel request" }));
    const cancelled = screen.getByRole("heading", { name: "Request cancelled" }).closest("article")!;
    fireEvent.click(within(cancelled).getByRole("button", { name: "Edit request" }));
    expect(screen.getByRole("textbox", { name: "Request" })).toHaveValue("Keep 100 rows");
  });

  it("keeps a server unsaved_changes conflict out of the conversation", async () => {
    routes["POST /api/assistant/flows/f1/turn"] = () =>
      conflict({ detail: "Save the canvas first.", reason: "unsaved_changes" });
    setup();
    await ask("Keep 100 rows");
    expect(await screen.findByRole("button", { name: "Save and send" })).toBeInTheDocument();
    expect(screen.queryByRole("list", { name: "Conversation" })).not.toBeInTheDocument();
    expect(screen.getByRole("textbox", { name: "Request" })).toHaveValue("Keep 100 rows");
  });

  it.each([
    ["Build", "Create proposal"],
    ["Diagnose", "Diagnose flow"],
  ])("sends no %s request while the canvas has unsaved edits", async (mode, submit) => {
    routes["POST /api/assistant/flows/f1/turn"] = () => ({ message: "ok" });
    const { save } = setup({
      save: async () => {
        useFlowEditorStore.setState({ dirty: false });
        return "2026-01-01T00:00:05";
      },
    });
    await openPanel();
    fireEvent.click(screen.getByRole("button", { name: mode }));
    act(() => useFlowEditorStore.setState({ dirty: true }));
    const nudges = useFlowEditorStore.getState().saveNudge;
    await ask("Keep 100 rows", submit);
    // No card: the request stays in the composer and the toolbar Save button pulses.
    expect(await screen.findByText(/Unsaved canvas changes/)).toBeInTheDocument();
    expect(screen.queryByRole("list", { name: "Conversation" })).not.toBeInTheDocument();
    expect(useFlowEditorStore.getState().saveNudge).toBe(nudges + 1);
    expect(turns()).toHaveLength(0);
    fireEvent.click(screen.getByRole("button", { name: "Save and send" }));
    await waitFor(() => expect(turns()).toHaveLength(1));
    expect(save).toHaveBeenCalledTimes(1);
    expect(turns()[0].body?.revision).toBe("2026-01-01T00:00:05");
  });

  it("still answers guide questions with unsaved edits", async () => {
    routes["POST /api/assistant/flows/f1/turn"] = () => ({ message: "Use the export dialog." });
    setup();
    await openPanel();
    fireEvent.click(screen.getByRole("button", { name: "Guides" }));
    act(() => useFlowEditorStore.setState({ dirty: true }));
    await ask("How do I export?", "Ask the guides");
    await waitFor(() => expect(turns()).toHaveLength(1));
    expect(turns()[0].body?.graph).toBeUndefined();
  });
});

describe("proposal trace, removals and server graph (F4, F5)", () => {
  it("shows the step trace and usage when present", async () => {
    routes["POST /api/assistant/flows/f1/turn"] = () =>
      proposal({
        steps: [
          { tool: "get_dataset_schema", ok: true },
          { tool: "propose_edit", ok: false },
          { tool: "future_tool", ok: true },
        ],
        usage: { calls: 3, input_tokens: 1200, output_tokens: 340 },
      });
    setup();
    await ask("Keep 100 rows");
    const summary = await screen.findByText("Steps (3)");
    const trace = summary.closest("details")!;
    expect(trace).not.toHaveAttribute("open");
    // Steps read as actions; a tool without a label keeps its name.
    expect(within(trace).getByText("Read dataset columns").closest("li")).toHaveTextContent(/done/);
    expect(within(trace).getByText("Drafted a change").closest("li")).toHaveTextContent(/did not pass/);
    expect(within(trace).getByText("future_tool")).toBeInTheDocument();
    expect(screen.getByText("3 calls · 1,200 input tokens · 340 output tokens")).toBeInTheDocument();
  });

  it("shows what every turn spent, abstained ones too, and a conversation total", async () => {
    let n = 0;
    routes["POST /api/assistant/flows/f1/turn"] = () =>
      ++n === 1
        ? {
            message: "Not sure.",
            reason: "abstained",
            usage: { calls: 4, input_tokens: 9000, output_tokens: 500, cached_input_tokens: 6000 },
          }
        : proposal({ usage: { calls: 2, input_tokens: 3000, output_tokens: 200, reasoning_tokens: 120 } });
    setup();
    await ask("Pivot by month");
    const heading = await screen.findByRole("heading", { name: "The assistant was not confident" });
    expect(within(heading.closest("article")!).getByTestId("assistant-usage")).toHaveTextContent(
      "4 calls · 9,000 input tokens, 6,000 cached · 500 output tokens",
    );
    expect(screen.queryByText(/This conversation/)).not.toBeInTheDocument();
    await ask("Keep 100 rows");
    await screen.findByRole("heading", { name: "Proposed changes" });
    expect(screen.getByText(/200 output tokens, 120 reasoning/)).toBeInTheDocument();
    expect(screen.getByText(/This conversation/).closest("p")).toHaveTextContent(
      "This conversation: 6 calls · 12,000 input tokens, 6,000 cached · 700 output tokens, 120 reasoning",
    );
  });

  it("omits trace and usage when the server sends neither", async () => {
    routes["POST /api/assistant/flows/f1/turn"] = () => proposal();
    setup();
    await ask("Keep 100 rows");
    await screen.findByRole("heading", { name: "Proposed changes" });
    expect(screen.queryByText(/^Steps \(/)).not.toBeInTheDocument();
    expect(screen.queryByText(/tokens/)).not.toBeInTheDocument();
  });

  const removal = () => ({
    message: "Remove the limit.",
    proposal: "c".repeat(32),
    delta: { added: [], changed: [], connected: [], disconnected: [], removed: ["l1"] },
  });

  it("summarises removed nodes and marks them on the map", async () => {
    routes["POST /api/assistant/flows/f1/turn"] = removal;
    setup();
    await ask("Remove the limit");
    expect(await screen.findByText("1 removed node")).toBeInTheDocument();
    expect(screen.getByText("Remove Limit")).toBeInTheDocument();
    expect(document.querySelector('.assistant-map [data-removed="l1"]')).not.toBeNull();
  });

  it("drops removed nodes and their edges when the server returns no graph", async () => {
    routes["POST /api/assistant/flows/f1/turn"] = removal;
    routes["POST /api/assistant/flows/f1/apply"] = () => ({ revision: "2026-01-01T00:00:01" });
    const { canvas } = setup();
    await ask("Remove the limit");
    fireEvent.click(await screen.findByRole("button", { name: "Apply and save" }));
    await screen.findByRole("status", { name: "Saved" });
    expect(canvas().nodes.map((n) => n.id)).toEqual(["i1"]);
    expect(canvas().edges).toEqual([]);
  });

  it("loads the graph the server saved instead of the local delta", async () => {
    const server = { nodes: [{ ...base.nodes[0], position: { x: 9, y: 9 } }], edges: [] };
    routes["POST /api/assistant/flows/f1/turn"] = () => proposal();
    routes["POST /api/assistant/flows/f1/apply"] = () => ({ revision: "2026-01-01T00:00:01", graph: server });
    const { saved } = setup();
    await ask("Keep 100 rows");
    fireEvent.click(await screen.findByRole("button", { name: "Apply and save" }));
    await screen.findByRole("status", { name: "Saved" });
    expect(saved).toHaveBeenCalledWith("2026-01-01T00:00:01", server);
  });
});

describe("empty state (AC-U5)", () => {
  it("builds suggested prompts from the selected dataset schema", async () => {
    setup({ graph: { nodes: [], edges: [] } as never });
    await openPanel();
    fireEvent.change(screen.getByLabelText("Input dataset"), { target: { value: "d1" } });
    expect(within(screen.getByRole("region", { name: "Get started" })).getByText("orders")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Remove rows where email is empty" }));
    expect(screen.getByRole("textbox", { name: "Request" })).toHaveValue("Remove rows where email is empty");
    expect(screen.getByRole("button", { name: "Sort by shipping_cost" })).toBeInTheDocument();
    expect(screen.getByRole("region", { name: "Canvas tools" })).toBeInTheDocument();
  });

  it("suggests general capabilities instead of a fixed step list", async () => {
    setup({ graph: { nodes: [], edges: [] } as never });
    await openPanel();
    fireEvent.change(screen.getByLabelText("Input dataset"), { target: { value: "d1" } });
    for (const name of [
      "Join orders with customers and aggregate revenue by month",
      "Encode categories and scale numeric features",
    ])
      expect(screen.getByRole("button", { name })).toBeInTheDocument();
  });
});

describe("request lifecycle (AC-U6)", () => {
  it("submits with Ctrl+Enter, focuses Cancel and shows cancellation as neutral status", async () => {
    routes["POST /api/assistant/flows/f1/turn"] = () => new Promise(() => {});
    setup();
    const { textarea } = await openPanel();
    fireEvent.change(textarea, { target: { value: "Keep 100 rows" } });
    fireEvent.keyDown(textarea, { key: "Enter", ctrlKey: true });
    const cancel = await screen.findByRole("button", { name: "Cancel request" });
    await waitFor(() => expect(cancel).toHaveFocus());
    expect(screen.getByText("Reading schema")).toBeInTheDocument();
    fireEvent.click(cancel);
    expect(screen.getByText(/Request cancelled/)).toBeInTheDocument();
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    await waitFor(() => expect(calls.some((c) => c.method === "DELETE")).toBe(true));
  });
});

describe("progress steps", () => {
  const state = (li: HTMLElement) =>
    li.getAttribute("aria-current") === "step" ? "active" : /done/.test(li.textContent ?? "") ? "done" : "pending";

  it("marks finished, current and pending steps in one progress list", () => {
    vi.useFakeTimers();
    try {
      render(<Thinking mode="build" cancel={() => {}} cancelRef={() => {}} />);
      const steps = () =>
        within(screen.getByRole("list", { name: "Assistant progress" })).getAllByRole("listitem");
      expect(steps().map(state)).toEqual(["active", "pending", "pending"]);
      act(() => void vi.advanceTimersByTime(2600));
      expect(steps().map(state)).toEqual(["done", "active", "pending"]);
      act(() => void vi.advanceTimersByTime(4000));
      expect(steps().map(state)).toEqual(["done", "done", "active"]);
      expect(screen.getByRole("button", { name: "Cancel request" })).toBeEnabled();
    } finally {
      vi.useRealTimers();
    }
  });
});

describe("apply, undo and activity (AC-U7)", () => {
  it("shows a saved toast whose Undo reverts through the activity API", async () => {
    const revision = "2026-01-01T00:00:01";
    routes["POST /api/assistant/flows/f1/turn"] = () => proposal();
    routes["POST /api/assistant/flows/f1/apply"] = () => ({ revision });
    routes["GET /api/assistant/flows/f1/activity"] = () => ({
      entries: [{ id: "ev1", date: `${revision}Z`, source: "build", state: "available", reverses: null, details: [] }],
      next: null,
    });
    routes["POST /api/assistant/flows/f1/activity/ev1/preview"] = () => ({ confirmation: "b".repeat(32), details: [] });
    routes["POST /api/assistant/flows/f1/activity/ev1/revert"] = () => ({ revision: "r3", activity: "ev2" });
    routes["GET /api/flows/f1"] = () => ({ id: "f1", updated_at: "r3", graph_json: base });
    const { restored } = setup();
    await ask("Keep 100 rows");
    fireEvent.click(await screen.findByRole("button", { name: "Apply and save" }));
    const toast = await screen.findByRole("status", { name: "Saved" });
    expect(within(toast).getByRole("button", { name: "View in Activity" })).toBeInTheDocument();
    fireEvent.click(within(toast).getByRole("button", { name: "Undo" }));
    await waitFor(() => expect(restored).toHaveBeenCalled());
    expect(calls.find((c) => c.path.endsWith("/revert"))?.body).toEqual({ proposal: "b".repeat(32) });
  });

  it("moves focus to the request after Apply and keeps toasts auto-dismissing after a click", async () => {
    let n = 0;
    routes["POST /api/assistant/flows/f1/turn"] = () => proposal();
    routes["POST /api/assistant/flows/f1/apply"] = () => ({ revision: `2026-01-01T00:00:0${++n}` });
    setup();
    await ask("Keep 100 rows");
    fireEvent.click(await screen.findByRole("button", { name: "Apply and save" }));
    const toast = await screen.findByRole("status", { name: "Saved" });
    await waitFor(() => expect(screen.getByRole("textbox", { name: "Request" })).toHaveFocus());
    // Hover pauses the toast; dismissing it by click fires no mouseleave.
    fireEvent.mouseEnter(toast);
    fireEvent.click(within(toast).getByRole("button", { name: "Dismiss" }));
    await ask("Keep 100 rows");
    vi.useFakeTimers({ shouldAdvanceTime: true });
    try {
      fireEvent.click(await screen.findByRole("button", { name: "Apply and save" }));
      await screen.findByRole("status", { name: "Saved" });
      await act(async () => vi.advanceTimersByTime(15_000));
      expect(screen.queryByRole("status", { name: "Saved" })).not.toBeInTheDocument();
    } finally {
      vi.useRealTimers();
    }
  });

  it("reports a save made while the canvas changed without a failure alert", async () => {
    let canvasEdited = false;
    routes["POST /api/assistant/flows/f1/turn"] = () => proposal();
    routes["POST /api/assistant/flows/f1/apply"] = () => {
      canvasEdited = true;
      return { revision: "2026-01-01T00:00:01" };
    };
    const edited = { ...base, nodes: [...base.nodes, { ...base.nodes[1], id: "l2" }] } as never;
    let canvas: GraphJson = base;
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={client}>
        <MemoryRouter>
          <ReactFlowProvider>
            <TooltipProvider>
              <AssistantPanel
                flowId="f1"
                flowName="Orders"
                projectId="p1"
                revision="2026-01-01T00:00:00"
                disabled={false}
                datasets={datasets as never}
                validation={{ errors: [], warnings: [] } as never}
                restored={() => {}}
                current={() => (canvasEdited ? edited : canvas)}
                saved={(_, graph) => {
                  canvas = graph;
                }}
                save={async () => null}
                focusPalette={() => {}}
              />
            </TooltipProvider>
          </ReactFlowProvider>
        </MemoryRouter>
      </QueryClientProvider>,
    );
    await ask("Keep 100 rows");
    fireEvent.click(await screen.findByRole("button", { name: "Apply and save" }));
    expect(await screen.findByText(/Saved on the server while the canvas changed/)).toBeInTheDocument();
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("does not mark a reply as unread when it arrived while the panel was open", async () => {
    routes["POST /api/assistant/flows/f1/turn"] = () => ({ message: "Answer" });
    setup();
    await ask("What does this flow do?");
    await screen.findByText("Answer");
    fireEvent.click(screen.getByRole("button", { name: "Close assistant" }));
    expect(screen.getByRole("button", { name: "Assistant" })).not.toHaveAccessibleName(/unread|new/i);
    expect(document.querySelector("[data-unseen]")).toBeNull();
  });

  it("explains inline why a disabled flow cannot change", async () => {
    setup({ disabled: true });
    await openPanel();
    expect(screen.getByText(/This flow is disabled/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Create proposal" })).toBeDisabled();
  });

  it("summarizes a saved change and exposes its ordered steps and the linked reversal", async () => {
    routes["GET /api/assistant/flows/f1/activity"] = () => ({
      entries: [
        {
          id: "ev2",
          date: "2026-01-01T00:00:02Z",
          source: "revert",
          state: "recorded",
          reverses: "ev1",
          details: [{ action: "remove_node", kind: "sortRows" }],
        },
        {
          id: "ev1",
          date: "2026-01-01T00:00:01Z",
          source: "build",
          state: "reverted",
          reverses: null,
          details: [
            { action: "add_node", kind: "sortRows" },
            { action: "edit_field", kind: "limitRows", field: "n", before: 10, after: 100 },
            { action: "connect", from: "trainTestSplit", to: "join", source_port: "train", port: "left" },
          ],
        },
      ],
      next: null,
    });
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={client}>
        <Activity flowId="f1" projectId="p1" revision="r" disabled={false} current={() => base} restored={() => {}} locking={() => {}} />
      </QueryClientProvider>,
    );
    const heading = await screen.findByRole("heading", { name: "1 new node · 1 updated setting · 1 connection" });
    const entry = within(heading.closest("li")!);
    expect(screen.getByText(/Reverses “1 new node · 1 updated setting · 1 connection”/)).toBeInTheDocument();
    const disclosure = entry.getByText("View steps (3)", { selector: "summary" });
    expect(entry.getByText("Number of rows")).not.toBeVisible();
    fireEvent.click(disclosure);
    const steps = entry.getByRole("list", { name: "Saved change steps" });
    const [added, edited, connected] = within(steps).getAllByRole("listitem");
    expect(added).toHaveTextContent(/Add.*Sort Rows/);
    expect(edited).toHaveTextContent(/Update setting.*Limit Rows.*Number of rows.*Before\s*10.*After\s*100/);
    expect(connected).toHaveTextContent(/Connect.*Train \/ Test Split.*Train output.*Join.*Left input/);
    fireEvent.click(disclosure);
    expect(steps).not.toBeVisible();
  });

  it("previews inverse steps without saving and returns focus to the expanded entry on cancel", async () => {
    routes["GET /api/assistant/flows/f1/activity"] = () => ({
      entries: [
        {
          id: "ev1",
          date: "2026-01-01T00:00:01Z",
          source: "diagnose",
          state: "available",
          reverses: null,
          details: [
            { action: "add_node", kind: "sortRows" },
            { action: "edit_field", kind: "limitRows", field: "offset", before: 0 },
            { action: "edit_field", kind: "sortRows", field: "columns" },
            { action: "connect", from: "limitRows", to: "sortRows" },
          ],
        },
      ],
      next: null,
    });
    routes["POST /api/assistant/flows/f1/activity/ev1/preview"] = () => ({
      confirmation: "short-lived-reference",
      details: [
        { action: "remove_node", kind: "sortRows" },
        { action: "edit_field", kind: "limitRows", field: "offset", after: 0 },
        { action: "edit_field", kind: "sortRows", field: "columns" },
        { action: "disconnect", from: "limitRows", to: "sortRows" },
      ],
    });
    setup();
    await openPanel();
    fireEvent.mouseDown(screen.getByRole("tab", { name: "Activity" }), { button: 0 });
    const disclosure = await screen.findByText("View steps (4)", { selector: "summary" });
    fireEvent.click(disclosure);
    const trigger = screen.getByRole("button", { name: "Preview reversal" });
    fireEvent.click(trigger);

    const preview = within(await screen.findByRole("region", { name: "Reversal preview" }));
    expect(preview.getByRole("heading", { name: "Review reversal" })).toHaveFocus();
    const steps = preview.getByRole("list", { name: "Reversal steps" });
    const [removed, edited, privateEdit, disconnected] = within(steps).getAllByRole("listitem");
    expect(removed).toHaveTextContent(/Remove.*Sort Rows/);
    expect(edited).toHaveTextContent(/Offset.*Before\s*Value not recorded.*After\s*0/);
    expect(privateEdit).toHaveTextContent(/Columns.*Values not recorded/);
    expect(disconnected).toHaveTextContent(/Disconnect.*Limit Rows.*Sort Rows/);

    fireEvent.click(preview.getByRole("button", { name: "Cancel reversal" }));
    expect(screen.queryByRole("region", { name: "Reversal preview" })).not.toBeInTheDocument();
    expect(trigger).toHaveFocus();
    expect(screen.getByRole("list", { name: "Saved change steps" })).toBeVisible();
    expect(calls.some((call) => call.path.endsWith("/revert"))).toBe(false);
  });
});

describe("request payload fixes (AC-U10)", () => {
  it("sends the dataset chosen for Diagnose on an empty canvas (VER-006)", async () => {
    routes["POST /api/assistant/flows/f1/turn"] = () => ({ message: "No failure." });
    setup({ graph: { nodes: [], edges: [] } as never });
    await openPanel();
    fireEvent.click(screen.getByRole("button", { name: "Diagnose" }));
    fireEvent.change(screen.getByLabelText("Input dataset"), { target: { value: "d1" } });
    await ask("Why did it fail?", "Diagnose flow");
    await waitFor(() => expect(turns()).toHaveLength(1));
    expect(turns()[0].body?.dataset_id).toBe("d1");
  });

  it("does not send version 0 when a training input is no longer known (VER-007)", async () => {
    routes["GET /api/transformations"] = () => ["mlTrainClassifier"];
    routes["POST /api/assistant/flows/f1/turn"] = () => ({ message: "ok" });
    const { rerender } = setup({ graph: { nodes: [], edges: [] } as never });
    await openPanel();
    fireEvent.change(screen.getByLabelText("Input dataset"), { target: { value: "d1" } });
    fireEvent.change(screen.getByLabelText("Right input for Join"), { target: { value: "d2" } });
    fireEvent.change(await screen.findByLabelText("Second lookup for regression"), { target: { value: "d3" } });
    fireEvent.change(screen.getByLabelText("Regression target"), { target: { value: "shipping_cost" } });
    rerender(datasets.slice(0, 2));
    fireEvent.change(screen.getByRole("textbox", { name: "Request" }), { target: { value: "Predict cost" } });
    const submit = screen.getByRole("button", { name: "Create proposal" });
    fireEvent.click(submit);
    expect(submit).toBeDisabled();
    expect(turns().some((c) => JSON.stringify(c.body?.training ?? {}).includes('"versions":[2,1,0]'))).toBe(false);
    expect(turns()).toHaveLength(0);
  });
});
