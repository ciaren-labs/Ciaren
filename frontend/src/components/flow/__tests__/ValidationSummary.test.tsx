import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { TooltipProvider } from "@/components/ui/tooltip";
import { ValidationSummary } from "@/components/flow/ValidationSummary";
import { validateFlow } from "@/features/flows/editor/flowValidation";

function renderSummary(nodes: Parameters<typeof validateFlow>[0]) {
  render(
    <TooltipProvider>
      <ValidationSummary validation={validateFlow(nodes, [], [])} />
    </TooltipProvider>,
  );
}

describe("ValidationSummary", () => {
  it("shows a neutral empty state, not an error count, for an empty flow", () => {
    renderSummary([]);
    expect(screen.getByText("Empty flow")).toBeInTheDocument();
    expect(screen.queryByText(/error/)).not.toBeInTheDocument();
  });

  it("counts real errors once the flow has nodes", () => {
    renderSummary([{ id: "x", type: "wat", data: { config: {} } } as never]);
    expect(screen.getByText(/^\d+ errors?/)).toBeInTheDocument();
  });
});
