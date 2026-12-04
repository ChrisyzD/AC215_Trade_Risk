import { useApp } from "../state";
import { Onboarding } from "./Onboarding";

/** Changing the trade is the same box as stating it: the sentence is the profile. */
export function ProfilePage() {
  const { profile } = useApp();
  return <Onboarding key={profile?.raw_text ?? ""} initial={profile?.raw_text ?? ""} />;
}
