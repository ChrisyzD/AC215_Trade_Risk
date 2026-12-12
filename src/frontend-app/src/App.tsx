import { useEffect } from "react";
import { Link, Route, Routes, useLocation } from "react-router-dom";

import { Shell } from "./components/Shell";
import { notePage } from "./motion";
import { AlertsPage } from "./pages/AlertsPage";
import { BriefPage, DutyBriefPage } from "./pages/BriefPage";
import { ExplorePage } from "./pages/ExplorePage";
import { HowPage } from "./pages/HowPage";
import { MeasurePage } from "./pages/MeasurePage";
import { ProfilePage } from "./pages/ProfilePage";
import { TrackRecordPage } from "./pages/TrackRecordPage";
import { VerifyPage } from "./pages/VerifyPage";
import { AppProvider, useApp } from "./state";
import type { Meta } from "./types";

const TITLES: [RegExp, string][] = [
  [/^\/$/, "News"], [/^\/brief/, "Duty cases for your goods"], [/^\/alerts/, "Alerts"], [/^\/explore/, "US measures"], [/^\/track-record/, "Track record"],
  [/^\/measures\//, "Measure"], [/^\/profile/, "Your profile"], [/^\/how/, "How it works"], [/^\/verify/, "Check a report"],
];

function ScrollAndTitle() {
  const { pathname, hash } = useLocation();
  useEffect(() => {
    const t = TITLES.find(([rx]) => rx.test(pathname))?.[1];
    document.title = t ? `${t} · Trade Risk` : "Trade Risk";
    if (!hash) window.scrollTo?.(0, 0);
    notePage();      // what the reader presses from here on is pressed on this page (motion.ts, opening)
  }, [pathname, hash]);
  return null;
}

function NotFound() {
  const { link } = useApp();
  return (
    <section className="stack" style={{ gap: 16, paddingTop: 16 }}>
      <h1 className="h1">Nothing here.</h1>
      <p><Link to={link("/")}>Back to the news</Link></p>
    </section>
  );
}

export function App({ meta }: { meta?: Meta }) {
  return (
    <AppProvider metaOverride={meta}>
      <ScrollAndTitle />
      <Shell>
        <Routes>
          <Route path="/" element={<BriefPage />} />
          <Route path="/brief" element={<DutyBriefPage />} />
          <Route path="/measures/:id" element={<MeasurePage />} />
          <Route path="/alerts" element={<AlertsPage />} />
          <Route path="/explore" element={<ExplorePage />} />
          <Route path="/track-record" element={<TrackRecordPage />} />
          <Route path="/profile" element={<ProfilePage />} />
          <Route path="/how" element={<HowPage />} />
          <Route path="/verify" element={<VerifyPage />} />
          <Route path="*" element={<NotFound />} />
        </Routes>
      </Shell>
    </AppProvider>
  );
}
