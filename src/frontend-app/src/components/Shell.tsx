import { useEffect, useRef, useState, type ReactNode } from "react";
import { NavLink, useLocation } from "react-router-dom";

import { fmt, fmtDay, fmtLong, mondayOf } from "../format";
import { useApp, type Theme } from "../state";
import { Clock, Logo } from "./icons";

export function Shell({ children }: { children: ReactNode }) {
  const { inPast, asOf, setAsOf } = useApp();
  return (
    <>
      <a className="skip" href="#main">Skip to content</a>
      {inPast && (
        <div role="status" className="banner">
          <div className="banner-in">
            <div className="row" style={{ alignItems: "center", gap: 10, fontWeight: 600 }}>
              <Clock />
              <span>You are looking at the past: {fmtLong(asOf)}. Nothing that happened later is shown.</span>
            </div>
            <button type="button" onClick={() => setAsOf(null)}>Back to today</button>
          </div>
        </div>
      )}
      <div className="page">
        <Header />
        <main id="main" className="stack" style={{ gap: 24 }}>
          {children}
        </main>
        <Footer />
      </div>
    </>
  );
}

/** The duty-case pages: a second line of the product, with its own navigation and its date. */
const DUTY = /^\/(explore|brief|alerts|track-record|measures)(\/|$)/;

function Header() {
  const { profile, link, meta } = useApp();
  const { pathname } = useLocation();
  const duty = DUTY.test(pathname);
  const sub: [string, string][] = [["/explore", "All cases"], ...(profile ? ([["/brief", "For your goods"], ["/alerts", "Alerts"]] as [string, string][]) : []),
    ["/track-record", "Track record"]];
  return (
    <>
      <header className="header">
        <NavLink to={link("/")} className="brand">
          <Logo />
          <span>Trade Risk</span>
        </NavLink>
        <nav aria-label="Main" className="nav">
          <NavLink to={link("/")} end>News</NavLink>
          <NavLink to={link("/how")}>How it works</NavLink>
          {profile && <NavLink to={link("/profile")}>Your trade</NavLink>}
        </nav>
        <NavLink to={link("/explore")} className="nav-side" aria-current={duty ? "page" : undefined}>US duty cases, to {fmt(meta.data_ends).slice(-4)}</NavLink>
      </header>
      {duty && (
        <div className="subbar">
          <nav aria-label="Duty cases" className="subnav">
            {sub.map(([to, label]) => <NavLink key={to} to={link(to)}>{label}</NavLink>)}
          </nav>
          <span className="small muted">
            US anti-dumping and countervailing duty cases, from official notices. This data ends on {fmt(meta.data_ends)}:
            dates and chances on these pages are as of the date on the right, not today.
          </span>
          <AsOfPicker />
        </div>
      )}
    </>
  );
}

export function AsOfPicker() {
  const { asOf, setAsOf, meta } = useApp();
  const [open, setOpen] = useState(false);
  const [value, setValue] = useState(asOf);
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => setValue(asOf), [asOf]);
  useEffect(() => {
    if (!open) return;
    const close = (e: MouseEvent | KeyboardEvent) => {
      if (e instanceof KeyboardEvent ? e.key === "Escape" : !ref.current?.contains(e.target as Node)) setOpen(false);
    };
    document.addEventListener("mousedown", close);
    document.addEventListener("keydown", close);
    return () => {
      document.removeEventListener("mousedown", close);
      document.removeEventListener("keydown", close);
    };
  }, [open]);
  const go = (d: string | null) => {
    setAsOf(d);
    setOpen(false);
  };
  return (
    <div className="asof" ref={ref}>
      <button type="button" className="btn-outline" aria-expanded={open} aria-haspopup="dialog" onClick={() => setOpen(!open)}>
        <span className="muted">As of</span>
        <span>{fmtDay(mondayOf(asOf))}</span>
      </button>
      {open && (
        <div className="asof-panel" role="dialog" aria-label="Show the app as of a date">
          <div className="semibold">Show everything as it was known on a date</div>
          <form
            className="row"
            style={{ gap: 8 }}
            onSubmit={(e) => {
              e.preventDefault();
              if (value) go(value);
            }}
          >
            <label className="sr-only" htmlFor="asof-date">As-of date</label>
            <input id="asof-date" type="date" value={value} min={meta.data_starts} max={meta.data_ends}
              onChange={(e) => setValue(e.target.value)} className="grow" />
            <button type="submit" className="btn-ink">Show</button>
          </form>
          <div className="row" style={{ gap: 8 }}>
            {meta.example.as_of && (
              <button type="button" className="btn-outline sm" onClick={() => go(meta.example.as_of)}>
                Worked example, {fmt(meta.example.as_of)}
              </button>
            )}
            <button type="button" className="btn-outline sm" onClick={() => go(null)}>Latest, {fmt(meta.data_ends)}</button>
          </div>
          <p className="small muted" style={{ margin: 0 }}>
            Data runs from {fmt(meta.data_starts)} to {fmt(meta.data_ends)}. 2025 is sealed for the evaluation, so later
            dates cannot be shown. The brief is published on Mondays.
          </p>
        </div>
      )}
    </div>
  );
}

function Footer() {
  const { theme, setTheme, meta, profile } = useApp();
  // the duty cases are US ones: of no use to a reader whose trade does not touch the US
  const m = profile?.matching;
  const us = !profile || (m ? [m.home, ...m.buys.flatMap((x) => x.from), ...m.sells.flatMap((x) => x.to)] : [profile.home]).includes("US");
  return (
    <footer className="footer">
      <span>
        News from the GDELT index of online news, read every 15 minutes when the feed is live.{us ? ` Duty cases from the US Federal Register (${meta.cases} cases, to ${fmt(meta.data_ends)}).` : ""}
      </span>
      <label className="row" style={{ alignItems: "center", gap: 8 }}>
        Theme
        <select className="input sm" style={{ width: "auto", minHeight: 36 }} value={theme} onChange={(e) => setTheme(e.target.value as Theme)}>
          <option value="system">System</option>
          <option value="light">Light</option>
          <option value="dark">Dark</option>
        </select>
      </label>
    </footer>
  );
}

export function Loading({ label = "Loading" }: { label?: string }) {
  return <div className="skeleton" aria-busy="true" aria-label={label} />;
}

export function Problem({ message }: { message: string }) {
  return <p className="error" role="alert">{message}</p>;
}
