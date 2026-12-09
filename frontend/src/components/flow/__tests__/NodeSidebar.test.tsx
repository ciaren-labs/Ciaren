import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { NodeSidebar } from "../NodeSidebar";
import { TooltipProvider } from "@/components/ui/tooltip";
import { useFlowEditorStore } from "@/stores/flowEditorStore";

beforeEach(() => {
  vi.stubGlobal(
    "fetch",
    vi.fn(async () => ({ ok: true, status: 200, json: async () => [] })),
  );
  useFlowEditorStore.getState().reset();
});

afterEach(() => {
  vi.unstubAllGlobals();
  useFlowEditorStore.getState().reset();
});

function renderSidebar() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <TooltipProvider>
        <NodeSidebar />
      </TooltipProvider>
    </QueryClientProvider>,
  );
}

describe("NodeSidebar parameter affordance", () => {
  it("closes the selected node panel using its named button without deleting the node", () => {
    useFlowEditorStore.setState({
      selectedNodeId: "n1",
      nodes: [{
        id: "n1",
        type: "fileOutput",
        position: { x: 0, y: 0 },
        data: { label: "Out", config: { dataset_name: "clean" } },
      }],
    });
    renderSidebar();

    fireEvent.click(screen.getByRole("button", { name: "Close node panel" }));

    expect(useFlowEditorStore.getState().selectedNodeId).toBeNull();
    expect(useFlowEditorStore.getState().nodes).toHaveLength(1);
    expect(screen.getByText("Select a node on the canvas to configure it.")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Close node panel" })).not.toBeInTheDocument();
  });

  it("lists declared parameters and flags unknown references", () => {
    useFlowEditorStore.setState({
      selectedNodeId: "n1",
      nodes: [
        {
          id: "n1",
          type: "fileOutput",
          position: { x: 0, y: 0 },
          data: { label: "Out", config: { dataset_name: "{{ out }}", extra: "{{ missing }}" } },
        },
      ],
      edges: [],
      parameters: [{ name: "out", type: "string", default: "result.csv" }],
    });

    renderSidebar();

    // Declared parameter shown as an insertable chip.
    expect(screen.getByText("{{ out }}")).toBeInTheDocument();
    // Unknown reference is surfaced as a warning.
    expect(screen.getByText(/unknown parameter/i)).toBeInTheDocument();
    expect(screen.getByText(/missing/)).toBeInTheDocument();
  });

  it("shows no parameter hint when the flow declares none", () => {
    useFlowEditorStore.setState({
      selectedNodeId: "n1",
      nodes: [
        {
          id: "n1",
          type: "fileOutput",
          position: { x: 0, y: 0 },
          data: { label: "Out", config: { dataset_name: "clean" } },
        },
      ],
      edges: [],
      parameters: [],
    });

    renderSidebar();
    expect(screen.queryByText(/Flow parameters/)).not.toBeInTheDocument();
    expect(screen.queryByText(/unknown parameter/i)).not.toBeInTheDocument();
  });

  it("flags a parameter referenced inside a pythonTransform script as risky", () => {
    useFlowEditorStore.setState({
      selectedNodeId: "n1",
      nodes: [
        {
          id: "n1",
          type: "pythonTransform",
          position: { x: 0, y: 0 },
          data: { label: "Script", config: { script: "df['x'] = '{{ greeting }}'\nreturn df" } },
        },
      ],
      edges: [],
      parameters: [{ name: "greeting", type: "string", default: "hi" }],
    });

    renderSidebar();
    expect(screen.getByText(/runs as code\/query text/i)).toBeInTheDocument();
    expect(screen.getByText("greeting")).toBeInTheDocument();
  });

  it("does not flag a parameter used in an ordinary (non-code) field", () => {
    useFlowEditorStore.setState({
      selectedNodeId: "n1",
      nodes: [
        {
          id: "n1",
          type: "fileOutput",
          position: { x: 0, y: 0 },
          data: { label: "Out", config: { dataset_name: "{{ out }}" } },
        },
      ],
      edges: [],
      parameters: [{ name: "out", type: "string", default: "result.csv" }],
    });

    renderSidebar();
    expect(screen.queryByText(/runs as code\/query text/i)).not.toBeInTheDocument();
  });

  it("loads datasets scoped to the active flow project", async () => {
    useFlowEditorStore.setState({
      selectedNodeId: "n1",
      flowProjectId: "p1",
      nodes: [
        {
          id: "n1",
          type: "fileInput",
          position: { x: 0, y: 0 },
          data: { label: "Input", config: { dataset_id: "", format: "csv" } },
        },
      ],
      edges: [],
      parameters: [],
    });

    renderSidebar();

    await waitFor(() => {
      const calls = (fetch as unknown as ReturnType<typeof vi.fn>).mock.calls.map(([url]) => String(url));
      expect(calls).toContain("/api/datasets?project_id=p1");
    });
  });
});
