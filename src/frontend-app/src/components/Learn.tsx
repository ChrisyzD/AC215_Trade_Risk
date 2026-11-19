import { useEffect, useState } from "react";

import { useApp } from "../state";
import type { Measure, Profile } from "../types";

/** The profile keeps growing: follow or mute a measure, and an offer to add goods the user keeps looking at. */

const OPENED_KEY = "trw.opened";
const DECLINED_KEY = "trw.suggest.declined";
const SUGGEST_AFTER = 3;

interface Opened { id: string; product: string; hs: string[]; matched: boolean }

function read<T>(key: string, fallback: T): T {
  try {
    const raw = localStorage.getItem(key);
    return raw ? (JSON.parse(raw) as T) : fallback;
  } catch {
    return fallback;
  }
}

/** Remember that this measure was opened (most recent first, at most 30). */
export function useRemember(m: Measure) {
  useEffect(() => {
    const list = read<Opened[]>(OPENED_KEY, []).filter((o) => o.id !== m.id);
    list.unshift({ id: m.id, product: m.product, hs: m.hs, matched: m.touches_you });
    localStorage.setItem(OPENED_KEY, JSON.stringify(list.slice(0, 30)));
  }, [m.id, m.product, m.hs, m.touches_you]);
}

/** An HS heading the user opened at least three unmatched measures on, and has not declined. */
export function suggestion(profile: Profile, opened: Opened[], declined: string[]): { hs: string; label: string; n: number } | null {
  const mine = profile.products.flatMap((p) => p.hs);
  const skip = new Set([...(profile.follow ?? []), ...(profile.mute ?? [])]);
  const by = new Map<string, Opened[]>();
  for (const o of opened) {
    if (o.matched || skip.has(o.id)) continue;
    for (const h of new Set(o.hs)) {
      if (declined.includes(h) || mine.some((x) => x.startsWith(h) || h.startsWith(x))) continue;
      by.set(h, [...(by.get(h) ?? []), o]);
    }
  }
  let best: { hs: string; label: string; n: number } | null = null;
  for (const [hs, os] of by) {
    if (os.length >= SUGGEST_AFTER && (!best || os.length > best.n)) best = { hs, label: os[0].product.toLowerCase(), n: os.length };
  }
  return best;
}

export function Suggestion() {
  const { profile, setProfile } = useApp();
  const [declined, setDeclined] = useState<string[]>(() => read(DECLINED_KEY, []));
  if (!profile) return null;
  const s = suggestion(profile, read<Opened[]>(OPENED_KEY, []), declined);
  if (!s) return null;
  const decline = () => {
    const next = [...declined, s.hs];
    localStorage.setItem(DECLINED_KEY, JSON.stringify(next));
    setDeclined(next);
  };
  return (
    <aside className="card suggest" aria-label="Suggestion">
      <p style={{ margin: 0 }}>
        <span className="semibold">You have opened {s.n} measures on HS {s.hs}</span>, such as {s.label}. Add it to your goods, so it reaches your brief?
      </p>
      <div className="row" style={{ gap: 10 }}>
        <button type="button" className="btn-ink" onClick={() => setProfile({ ...profile, products: [...profile.products, { label: s.label, hs: [s.hs], from: null }] })}>
          Add {s.label}
        </button>
        <button type="button" className="btn-outline" onClick={decline}>No thanks</button>
      </div>
    </aside>
  );
}

/** Follow a measure that does not match, or say one that matches does not touch you. Both undo. */
export function FollowButtons({ m }: { m: Measure }) {
  const { profile, setProfile } = useApp();
  if (!profile) return null;
  const follow = profile.follow ?? [];
  const mute = profile.mute ?? [];
  const set = (f: string[], u: string[]) => setProfile({ ...profile, follow: f, mute: u });
  if (mute.includes(m.id))
    return (
      <p className="s15 muted row" style={{ margin: 0, gap: 12, alignItems: "center" }}>
        You said this does not touch you, so it stays off your brief.
        <button type="button" className="linkish" onClick={() => set(follow, mute.filter((x) => x !== m.id))}>Undo</button>
      </p>
    );
  if (follow.includes(m.id))
    return (
      <p className="s15 row" style={{ margin: 0, gap: 12, alignItems: "center" }}>
        <span className="chip ink">Following</span> It is on your brief whatever your goods.
        <button type="button" className="linkish" onClick={() => set(follow.filter((x) => x !== m.id), mute)}>Unfollow</button>
      </p>
    );
  return m.touches_you ? (
    <button type="button" className="btn-ghost" style={{ alignSelf: "flex-start" }} onClick={() => set(follow, [...mute, m.id])}>
      Not relevant to me
    </button>
  ) : (
    <button type="button" className="btn-outline" style={{ alignSelf: "flex-start" }} onClick={() => set([...follow, m.id], mute)}>
      Follow this measure
    </button>
  );
}
