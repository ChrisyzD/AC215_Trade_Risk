import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { expect, it, vi } from "vitest";

import { AppProvider } from "../src/context";
import BriefPage from "../src/pages/BriefPage";
import ProfilePage from "../src/pages/ProfilePage";
import { brief, draft, fakeFetch, profile, vocab } from "./fixtures";

it("parses a description, lets the user edit it, confirms, and opens the brief", async () => {
  const user = userEvent.setup();
  const f = fakeFetch([
    ["POST", /\/profiles\/parse$/, draft],
    ["POST", /\/profiles$/, profile, 201],
    ["GET", /\/profiles\/pf-abc\/brief/, brief],
  ]);
  vi.stubGlobal("fetch", f.fn);
  render(
    <MemoryRouter initialEntries={["/profile"]}>
      <AppProvider initialVocab={vocab}>
        <Routes>
          <Route path="/profile" element={<ProfilePage />} />
          <Route path="/brief" element={<BriefPage />} />
        </Routes>
      </AppProvider>
    </MemoryRouter>,
  );

  await user.type(screen.getByLabelText("Describe your business"), "We import leather footwear from Brazil");
  await user.click(screen.getByRole("button", { name: "Read my description" }));

  expect(await screen.findByText("What we understood")).toBeInTheDocument();
  expect(screen.getByText(/keyword parser/)).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Remove Brazil" })).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Remove HS 6403" })).toBeInTheDocument();

  // add a partner country and a product code
  await user.type(screen.getByLabelText("Add a country code"), "ca");
  await user.click(screen.getAllByRole("button", { name: "Add" })[0]);
  expect(screen.getByRole("button", { name: "Remove Canada" })).toBeInTheDocument();
  await user.type(screen.getByLabelText("Add an HS code"), "7013");
  await user.click(screen.getAllByRole("button", { name: "Add" })[1]);
  expect(screen.getByRole("button", { name: "Remove HS 7013" })).toBeInTheDocument();

  await user.click(screen.getByRole("button", { name: "Confirm profile" }));
  expect(await screen.findByText(/Week of Monday 19 October 2026/)).toBeInTheDocument();

  const created = f.calls.find((c) => c.method === "POST" && c.url.endsWith("/profiles"))!;
  expect(created.body).toMatchObject({
    role: "importer",
    home_market: "US",
    counterpart_countries: ["BR", "CA"],
    confirmed: true,
  });
  expect((created.body as { hs_codes: { code: string }[] }).hs_codes.map((h) => h.code)).toEqual(["6403", "7013"]);
  expect(localStorage.getItem("trw.profile_id")).toBe("pf-abc");
});

it("shows the API's error message when parsing fails", async () => {
  const user = userEvent.setup();
  vi.stubGlobal("fetch", fakeFetch([["POST", /\/profiles\/parse$/, { detail: "Text too long" }, 422]]).fn);
  render(
    <MemoryRouter>
      <AppProvider initialVocab={vocab}>
        <ProfilePage />
      </AppProvider>
    </MemoryRouter>,
  );
  await user.type(screen.getByLabelText("Describe your business"), "x");
  await user.click(screen.getByRole("button", { name: "Read my description" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("Text too long");
});
