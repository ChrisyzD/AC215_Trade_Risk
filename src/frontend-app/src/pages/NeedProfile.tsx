import { Link } from "react-router-dom";

import { useApp } from "../context";

export function NeedProfile({ what }: { what: string }) {
  const { profileLost } = useApp();
  return (
    <div className="card stack">
      <h2 className="h3">Set up your profile first</h2>
      <p className="muted">
        {profileLost
          ? "Your saved profile is gone because the API restarted. Profiles live in its memory in this skeleton."
          : `Your ${what} depends on what you trade and where.`}{" "}
        It takes a sentence.
      </p>
      <div>
        <Link className="btn primary" to="/profile">
          Set up profile
        </Link>
      </div>
    </div>
  );
}
