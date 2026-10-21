import { NavLink, Navigate, Route, Routes } from "react-router-dom";

import { ErrorBox } from "./components/ui";
import { useApp } from "./context";
import AlertsPage from "./pages/AlertsPage";
import BriefPage from "./pages/BriefPage";
import EventPage from "./pages/EventPage";
import ExplorerPage from "./pages/ExplorerPage";
import ProfilePage from "./pages/ProfilePage";
import ReportCardPage from "./pages/ReportCardPage";

const NAV = [
  { to: "/brief", label: "Brief" },
  { to: "/alerts", label: "Alerts" },
  { to: "/explorer", label: "Explorer" },
  { to: "/report-card", label: "Report card" },
  { to: "/profile", label: "Profile" },
];

function AsOf() {
  const { asOf, setAsOf, resetAsOf, vocab } = useApp();
  if (!asOf) return null;
  return (
    <div className="asof">
      <label htmlFor="asof">As of</label>
      <input
        id="asof"
        type="date"
        value={asOf}
        onChange={(e) => e.target.value && setAsOf(e.target.value)}
        title="Replay every view as it looked on this date"
      />
      {vocab && asOf !== vocab.default_as_of && (
        <button className="link-btn" onClick={resetAsOf}>
          Reset
        </button>
      )}
    </div>
  );
}

export default function App() {
  const { profile, vocabError, label } = useApp();
  return (
    <>
      <header className="topbar">
        <div className="topbar-inner">
          <NavLink to="/" className="brand">
            Trade Risk Weekly
          </NavLink>
          <nav aria-label="Main">
            {NAV.map((n) => (
              <NavLink key={n.to} to={n.to} className={({ isActive }) => (isActive ? "on" : "")}>
                {n.label}
              </NavLink>
            ))}
          </nav>
          <div className="topbar-right">
            <span className="who small">
              {profile
                ? `${label("role", profile.role)} · ${profile.home_market} · ${profile.counterpart_countries.join(", ") || "no partners"}`
                : "No profile yet"}
            </span>
            <AsOf />
          </div>
        </div>
      </header>
      <main className="main">
        {vocabError && <ErrorBox error={vocabError} />}
        <Routes>
          <Route path="/" element={<Navigate to={profile ? "/brief" : "/profile"} replace />} />
          <Route path="/profile" element={<ProfilePage />} />
          <Route path="/brief" element={<BriefPage />} />
          <Route path="/alerts" element={<AlertsPage />} />
          <Route path="/explorer" element={<ExplorerPage />} />
          <Route path="/events/:id" element={<EventPage />} />
          <Route path="/report-card" element={<ReportCardPage />} />
          <Route path="*" element={<p className="status">Page not found.</p>} />
        </Routes>
      </main>
      <footer className="footer small muted">
        App skeleton for AC215. Latest event versions and sources come from the 2026-10-18 baseline run; earlier
        versions and the report card are demo data.
      </footer>
    </>
  );
}
