import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { useFlowEditorStore } from "@/stores/flowEditorStore";
import { Activity } from "../Activity";
import type { ActivityEntry, ActivityPage } from "../api";

let pages: Record<string, ActivityPage> = {};

function respond(body: unknown) {
  return {
    ok: true,
    status: 200,
    headers: new Headers({ "content-type": "application/json" }),
    json: async () => body,
    text: async () => JSON.stringify(body),
  };
}

beforeEach(() => {
  pages = {};
  useFlowEditorStore.setState({ dirty: false });
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string) => {
      const parsed = new URL(url, "http://localhost");
      const cursor = parsed.searchParams.get("cursor") ?? "";
      return respond(pages[cursor] ?? { entries: [], next: null });
    }),
  );
});

afterEach(() => {
  vi.unstubAllGlobals();
});

function entry(over: Partial<ActivityEntry> & Pick<ActivityEntry, "id" | "source">): ActivityEntry {
  return {
    date: "2026-12-01T10:00:00Z",
    state: "available",
    reverses: null,
    details: [{ action: "add_node", kind: "sortRows" }],
    ...over,
  };
}

function renderActivity() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <Activity
        flowId="f1"
        projectId="p1"
        revision="2026-12-01T10:00:00Z"
        disabled={false}
        current={() => ({ nodes: [], edges: [] })}
        restored={vi.fn()}
        locking={vi.fn()}
      />
    </QueryClientProvider>,
  );
}

describe("Activity type filter", () => {
  it("filters mixed entries while keeping reversal context from unfiltered rows", async () => {
    const target = entry({ id: "e1", source: "build", state: "reverted", details: [{ action: "add_node", kind: "limitRows" }] });
    const repair = entry({ id: "e2", source: "diagnose", date: "2026-12-01T11:00:00Z" });
    const revert = entry({ id: "e3", source: "revert", reverses: "e1", date: "2026-12-01T12:00:00Z" });
    pages[""] = { entries: [revert, repair, target], next: null };

    renderActivity();
    await screen.findByText(/Proposal saved/);

    const group = screen.getByRole("group", { name: "Filter saved changes" });
    expect(within(group).getByRole("button", { name: "All changes" })).toHaveAttribute("aria-pressed", "true");

    fireEvent.click(within(group).getByRole("button", { name: "Repairs" }));
    expect(document.querySelectorAll("li.assistant-event")).toHaveLength(1);
    expect(screen.getByText(/Repair saved/)).toBeInTheDocument();

    fireEvent.click(within(group).getByRole("button", { name: "Reversals" }));
    expect(document.querySelectorAll("li.assistant-event")).toHaveLength(1);
    expect(screen.getByText(/Reverses “/)).toBeInTheDocument();
    expect(screen.queryByText(/Reverses an earlier change/)).not.toBeInTheDocument();
  });

  it("shows filtered empty state with Load older changes and reveals older matches on load", async () => {
    pages[""] = { entries: [entry({ id: "p1", source: "build" })], next: "page2" };
    pages["page2"] = { entries: [entry({ id: "r1", source: "diagnose", date: "2026-11-30T10:00:00Z" })], next: null };

    renderActivity();
    await screen.findByText(/Proposal saved/);

    const group = screen.getByRole("group", { name: "Filter saved changes" });
    fireEvent.click(within(group).getByRole("button", { name: "Repairs" }));

    expect(screen.getByText("No matching changes loaded")).toBeInTheDocument();
    expect(screen.queryByText("No saved changes yet")).not.toBeInTheDocument();

    const loadOlder = screen.getByRole("button", { name: "Load older changes" });
    expect(loadOlder).toBeVisible();
    fireEvent.click(loadOlder);

    await waitFor(() => expect(screen.getByText(/Repair saved/)).toBeInTheDocument());
    expect(screen.queryByText("No matching changes loaded")).not.toBeInTheDocument();
  });
});
