import { fmtDate } from "../format";
import type { EvidenceItem } from "../types";

export function EvidenceList({ items, more }: { items: EvidenceItem[]; more?: number }) {
  if (items.length === 0) return <p className="muted small">No sources yet.</p>;
  return (
    <ul className="evidence-list">
      {items.map((e) => (
        <li key={e.gkg_record_id}>
          <time dateTime={e.available_at}>{fmtDate(e.available_at)}</time>
          {e.synthetic ? (
            <span className="ev-title">
              {e.title ?? e.source} <span className="muted">(demo source)</span>
            </span>
          ) : (
            <a className="ev-title" href={e.url} target="_blank" rel="noreferrer">
              <span className="ev-source">{e.source}</span> {e.title ?? ""}
            </a>
          )}
        </li>
      ))}
      {more !== undefined && more > 0 && <li className="muted small">+ {more} more</li>}
    </ul>
  );
}
