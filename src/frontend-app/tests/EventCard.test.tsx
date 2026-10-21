import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { expect, it } from "vitest";

import { EventCard } from "../src/components/EventCard";
import { AppProvider } from "../src/context";
import { briefItem, vocab } from "./fixtures";

it("shows stage, probability, change, action and evidence", () => {
  render(
    <MemoryRouter>
      <AppProvider initialVocab={vocab}>
        <EventCard item={briefItem} />
      </AppProvider>
    </MemoryRouter>,
  );
  expect(screen.getByRole("link", { name: briefItem.event.title })).toHaveAttribute("href", "/events/ev-1");
  expect(screen.getByText("In force")).toHaveAttribute("aria-current", "step");
  expect(screen.getByText("95%")).toBeInTheDocument();
  expect(screen.getByText("Stage ↑ Passed → In force")).toBeInTheDocument();
  expect(screen.getByText(/Suggested action: Check landed cost/)).toBeInTheDocument();
  expect(screen.getByText("Medium severity")).toBeInTheDocument();
  expect(screen.getByText("Landed cost")).toBeInTheDocument();
  expect(screen.getByText("Demo data")).toBeInTheDocument();
  expect(screen.getByRole("link", { name: /Tariffs on Brazil take effect/ })).toHaveAttribute("href", "https://example.com/a");
});
