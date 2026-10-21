import { api } from "../api";
import { EventCard } from "../components/EventCard";
import { DemoBanner, Empty, ErrorBox, Loading, Section } from "../components/ui";
import { useApp } from "../context";
import { fmtDate, fmtDateLong } from "../format";
import { useAsync } from "../useAsync";
import { NeedProfile } from "./NeedProfile";

export default function BriefPage() {
  const { profile, asOf, label } = useApp();
  const { data: b, error, loading } = useAsync(
    () => (profile && asOf ? api.brief(profile.profile_id, asOf) : null),
    [profile?.profile_id, profile?.updated_at, asOf],
  );

  if (!profile) return <NeedProfile what="weekly brief" />;
  return (
    <div className="page">
      <header className="page-head">
        <p className="eyebrow">Weekly brief</p>
        <h1>{b ? `Week of ${fmtDateLong(b.brief_date)}` : "Weekly brief"}</h1>
        {b && (
          <p className="muted">
            News from {fmtDate(b.window_start)} to {fmtDate(b.window_end)} · {b.counts.matched}{" "}
            {b.counts.matched === 1 ? "event matches" : "events match"} your profile: {label("role", profile.role).toLowerCase()} in{" "}
            {label("country", profile.home_market)}, partners{" "}
            {profile.counterpart_countries.join(", ") || "none"}.
          </p>
        )}
      </header>
      {loading && <Loading what="Building your brief" />}
      {error && <ErrorBox error={error} />}
      {b && (
        <>
          <DemoBanner meta={b.meta} />
          {!b.profile_confirmed && <div className="banner">This profile is not confirmed yet.</div>}
          <Section title="New this week or changed" count={b.new_or_changed.length}>
            {b.new_or_changed.length === 0 ? (
              <Empty>Nothing new or changed for your products and countries this week.</Empty>
            ) : (
              <div className="stack">
                {b.new_or_changed.map((i) => (
                  <EventCard key={i.event.event_id} item={i} />
                ))}
              </div>
            )}
          </Section>
          <Section title="Still watching" count={b.still_watching.length}>
            {b.still_watching.length === 0 ? (
              <Empty>No other open events match your profile.</Empty>
            ) : (
              <div className="stack">
                {b.still_watching.map((i) => (
                  <EventCard key={i.event.event_id} item={i} />
                ))}
              </div>
            )}
          </Section>
        </>
      )}
    </div>
  );
}
