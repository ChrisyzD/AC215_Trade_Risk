import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";

import { api, ApiError } from "./api";
import type { Profile, Vocab } from "./types";

const PROFILE_KEY = "trw.profile_id";

function readStored(): string | null {
  try {
    return localStorage.getItem(PROFILE_KEY);
  } catch {
    return null;
  }
}

function writeStored(id: string | null) {
  try {
    if (id) localStorage.setItem(PROFILE_KEY, id);
    else localStorage.removeItem(PROFILE_KEY);
  } catch {
    /* storage blocked: the profile lasts for this page load */
  }
}

interface AppState {
  vocab: Vocab | undefined;
  vocabError: Error | undefined;
  /** The date every view is replayed at. Undefined until the API says what the default is. */
  asOf: string | undefined;
  setAsOf: (d: string) => void;
  resetAsOf: () => void;
  profile: Profile | null;
  profileLost: boolean;
  setProfile: (p: Profile | null) => void;
  label: (kind: string, code: string | null | undefined) => string;
}

const Ctx = createContext<AppState | null>(null);

export function AppProvider({ children, initialVocab }: { children: ReactNode; initialVocab?: Vocab }) {
  const [vocab, setVocab] = useState<Vocab | undefined>(initialVocab);
  const [vocabError, setVocabError] = useState<Error>();
  const [asOf, setAsOfState] = useState<string | undefined>(initialVocab?.default_as_of);
  const [profile, setProfileState] = useState<Profile | null>(null);
  const [profileLost, setProfileLost] = useState(false);

  useEffect(() => {
    if (initialVocab) return;
    api.vocab().then(
      (v) => {
        setVocab(v);
        setAsOfState((cur) => cur ?? v.default_as_of);
      },
      (e: Error) => setVocabError(e),
    );
  }, [initialVocab]);

  useEffect(() => {
    const id = readStored();
    if (!id) return;
    api.getProfile(id).then(setProfileState, (e: unknown) => {
      if (e instanceof ApiError && e.status === 404) {
        writeStored(null);
        setProfileLost(true); // the API restarted: profiles live in its memory
      }
    });
  }, []);

  const setProfile = useCallback((p: Profile | null) => {
    setProfileState(p);
    setProfileLost(false);
    writeStored(p?.profile_id ?? null);
  }, []);

  const value = useMemo<AppState>(
    () => ({
      vocab,
      vocabError,
      asOf,
      setAsOf: setAsOfState,
      resetAsOf: () => vocab && setAsOfState(vocab.default_as_of),
      profile,
      profileLost,
      setProfile,
      label: (kind, code) => (code ? (vocab?.labels[kind]?.[code] ?? code) : "—"),
    }),
    [vocab, vocabError, asOf, profile, profileLost, setProfile],
  );
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export function useApp(): AppState {
  const v = useContext(Ctx);
  if (!v) throw new Error("useApp outside AppProvider");
  return v;
}
