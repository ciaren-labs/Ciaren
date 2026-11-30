import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it } from "vitest";
import { LandingPage } from "../LandingPage";

function renderPage() {
  return render(
    <MemoryRouter>
      <LandingPage />
    </MemoryRouter>,
  );
}

describe("LandingPage", () => {
  it("presents the Flow assistant and where to add its key", () => {
    renderPage();
    expect(
      screen.getByRole("heading", { name: "Flow assistant" }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("link", { name: /add an assistant key/i }),
    ).toHaveAttribute("href", "/connections");
  });

  it("links the released docs, not the main-tracking ones", () => {
    renderPage();
    const docs = [
      screen.getByRole("link", { name: /^docs$/i }),
      screen.getByRole("link", { name: /ai quick start/i }),
    ];
    for (const link of docs) {
      expect(link.getAttribute("href")).toMatch(
        /^https:\/\/ciaren\.com\/docs\/stable(\/|$)/,
      );
    }
  });
});
