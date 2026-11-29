import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import type { Dataset } from "@/features/datasets/types";
import type { GraphNode } from "@/features/flows/types";
import { ProposalReview } from "../ProposalReview";

const node = (
  id: string,
  type: string,
  label: string,
  config: Record<string, unknown>,
) =>
  ({
    id,
    type,
    position: { x: 0, y: 0 },
    data: { label, config },
  }) as GraphNode;

describe("ProposalReview", () => {
  it("describes every proposed node in words, never as raw settings", () => {
    const added = [
      node("in", "fileInput", "File Input", {
        dataset_id: "d1",
        dataset_version: null,
      }),
      node("calc", "calculatedColumn", "Calculated Column", {
        column_name: "revenue",
        expression: "price * qty",
      }),
      node("big", "filterExpression", "Filter by Expression", {
        expression: "revenue > 100",
      }),
      node("enc", "encodeCategories", "Encode Categories", {
        columns: ["contract"],
      }),
      node("cv", "mlCrossValidate", "Cross Validate", { n_splits: 5 }),
    ];
    render(
      <ProposalReview
        delta={{ added, changed: [], connected: [], disconnected: [] }}
        base={{ nodes: [], edges: [] }}
        datasets={[{ id: "d1", name: "orders.csv" } as Dataset]}
        inspectNode={() => {}}
        compact={false}
      />,
    );
    const list = screen.getByRole("list", { name: "Proposed nodes" });
    // The one-line summaries are words; the full field lists sit in collapsed details.
    list.querySelectorAll("details").forEach((d) => d.remove());
    expect(list.textContent).not.toMatch(/[{}]|null|undefined/);
    // Expressions are shown in full so they can be read before saving.
    expect(list.textContent).toContain("revenue = price * qty");
    expect(list.textContent).toContain("Keep rows where revenue > 100");
    expect(list.textContent).toContain("orders.csv");
  });

  it("lists every changed field of an update and every field of a new node", () => {
    const input = node("in", "fileInput", "File Input", { dataset_id: null });
    const bound = node("in", "fileInput", "File Input", { dataset_id: "d1" });
    const before = node("cast", "castDtypes", "Cast", {
      casts: { amount: "float" },
      errors: "raise",
    });
    const after = node("cast", "castDtypes", "Cast", {
      casts: { amount: "integer" },
      errors: "coerce",
    });
    const model = node("rf", "mlClassifierModel", "Classifier Model", {
      model_type: "random_forest",
      hyperparameters: { n_estimators: 200, max_depth: 8 },
      a: 1,
      b: 2,
      class_weight: "balanced",
    });
    render(
      <ProposalReview
        delta={{ added: [model], changed: [after, bound], connected: [], disconnected: [] }}
        base={{ nodes: [before, input], edges: [] }}
        datasets={[{ id: "d1", name: "orders.csv" } as Dataset]}
        inspectNode={() => {}}
        compact={false}
      />,
    );
    const changes = screen.getByRole("list", { name: "Changed settings of Cast" });
    expect(changes).toHaveTextContent("errors: raise → coerce");
    expect(changes).toHaveTextContent('casts: {"amount":"float"} → {"amount":"integer"}');
    // A dataset id reads as its name.
    expect(screen.getByRole("list", { name: "Changed settings of File Input" })).toHaveTextContent(
      "dataset id: not set → orders.csv",
    );
    const all = screen.getByRole("list", { name: "All settings of Classifier Model" });
    expect(all).toHaveTextContent('hyperparameters: {"n_estimators":200,"max_depth":8}');
    expect(all).toHaveTextContent("class weight: balanced");
  });

  it("titles every map caption with its full name, since narrow columns clip long names", () => {
    const added = [
      node("in", "fileInput", "File Input", { dataset_id: "d1" }),
      node("big", "filterExpression", "Filter by Expression", { expression: "revenue > 100" }),
      node("agg", "groupByAggregate", "Group By Aggregate", {}),
    ];
    render(
      <ProposalReview
        delta={{
          added,
          changed: [],
          connected: [
            { id: "e1", source: "in", target: "big" },
            { id: "e2", source: "big", target: "agg" },
          ],
          disconnected: [],
        }}
        base={{ nodes: [], edges: [] }}
        datasets={[]}
        inspectNode={() => {}}
      />,
    );
    const captions = [...document.querySelectorAll<HTMLElement>(".assistant-map [data-map-label]")];
    expect(captions.map((c) => [c.textContent, c.title])).toEqual([
      ["Input", "Input"],
      ["Filter by Expression", "Filter by Expression"],
      ["Group By Aggregate", "Group By Aggregate"],
    ]);
  });
});
