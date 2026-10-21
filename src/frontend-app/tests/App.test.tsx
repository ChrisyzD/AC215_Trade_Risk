import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { expect, it, vi } from "vitest";

import App from "../src/App";
import { AppProvider } from "../src/context";
import { eventList, fakeFetch, vocab } from "./fixtures";

function renderAt(path: string) {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <AppProvider initialVocab={vocab}>
        <App />
      </AppProvider>
    </MemoryRouter>,
  );
}

it("renders the navigation and the as-of date", () => {
  vi.stubGlobal("fetch", fakeFetch([]).fn);
  renderAt("/profile");
  for (const name of ["Brief", "Alerts", "Explorer", "Report card", "Profile"]) {
    expect(screen.getByRole("link", { name })).toBeInTheDocument();
  }
  expect(screen.getByLabelText("As of")).toHaveValue("2026-10-19");
  expect(screen.getByRole("heading", { name: "Set up your profile" })).toBeInTheDocument();
});

it("asks for a profile before showing the brief", () => {
  vi.stubGlobal("fetch", fakeFetch([]).fn);
  renderAt("/brief");
  expect(screen.getByRole("heading", { name: "Set up your profile first" })).toBeInTheDocument();
});

it("loads events in the explorer with the as-of date", async () => {
  const f = fakeFetch([["GET", /\/events\?/, eventList]]);
  vi.stubGlobal("fetch", f.fn);
  renderAt("/explorer?stage=in_force");
  expect(await screen.findByRole("link", { name: eventList.items[0].title })).toBeInTheDocument();
  expect(screen.getByText("1 event as of 2026-10-19")).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Remove Stage filter" })).toBeInTheDocument();
  const url = f.calls.find((c) => c.url.includes("/events?"))!.url;
  expect(url).toContain("as_of=2026-10-19");
  expect(url).toContain("stage=in_force");
});
