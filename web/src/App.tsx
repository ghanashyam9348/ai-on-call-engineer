import { type FormEvent, useCallback, useEffect, useState } from "react";
import { api, type ApiError, type Listed } from "./api";
import { IncidentView } from "./IncidentView";
import { Overview } from "./Overview";

export function App() {
  const [user, setUser] = useState<string | null>();
  const [error, setError] = useState("");

  useEffect(() => {
    api<{ name: string }>("/me").then(
      (me) => setUser(me.name),
      (e: ApiError) => (e.status === 401 ? setUser(null) : setError(e.message)),
    );
  }, []);

  if (error) return <p role="alert" className="notice bad">{error}</p>;
  if (user === undefined) return <p className="loading">Loading…</p>;
  if (user === null) return <SignIn onDone={setUser} />;
  return <Incidents user={user} onSignedOut={() => setUser(null)} />;
}

function Brand() {
  return (
    <>
      <svg viewBox="0 0 24 24" aria-hidden="true">
        <path d="M2 13h5l3-8 4 14 3-6h5" />
      </svg>
      On-call engineer
    </>
  );
}

function SignIn({ onDone }: { onDone: (name: string) => void }) {
  const [error, setError] = useState("");
  const [sending, setSending] = useState(false);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    setSending(true);
    setError("");
    try {
      const me = await api<{ name: string }>("/login", {
        name: form.get("name"),
        password: form.get("password"),
      });
      onDone(me.name);
    } catch (e) {
      setError((e as ApiError).message);
      setSending(false);
    }
  }

  return (
    <main className="sign-in">
      <h1 className="brand"><Brand /></h1>
      <p>Finds the cause of an incident and prepares a fix. A person decides.</p>
      <form onSubmit={submit}>
        <label>
          Name
          <input name="name" autoComplete="username" required autoFocus />
        </label>
        <label>
          Password
          <input name="password" type="password" autoComplete="current-password" required />
        </label>
        {error && <p role="alert" className="notice bad">{error}</p>}
        <button className="primary" disabled={sending}>{sending ? "Signing in…" : "Sign in"}</button>
      </form>
    </main>
  );
}

function Incidents({ user, onSignedOut }: { user: string; onSignedOut: () => void }) {
  const [incidents, setIncidents] = useState<Listed[]>();
  const [error, setError] = useState("");
  const [selected, setSelected] = useState(location.hash.slice(1));

  const refresh = useCallback(() => {
    api<Listed[]>("/incidents").then(
      (found) => {
        setIncidents(found);
        setError("");
      },
      (e: ApiError) => (e.status === 401 ? onSignedOut() : setError(e.message)),
    );
  }, [onSignedOut]);

  useEffect(() => {
    refresh();
    // Not from a hidden tab: that would keep the server and its database awake for nobody.
    const timer = setInterval(() => document.hidden || refresh(), 5000);
    const follow = () => {
      setSelected(location.hash.slice(1));
      scrollTo(0, 0);
    };
    addEventListener("hashchange", follow);
    return () => {
      clearInterval(timer);
      removeEventListener("hashchange", follow);
    };
  }, [refresh]);

  const waiting = incidents?.filter((i) => i.status === "awaiting_approval").length ?? 0;
  useEffect(() => {
    document.title = `${waiting ? `(${waiting}) ` : ""}On-call engineer`;
  }, [waiting]);

  return (
    <>
      <header className="top">
        <a href="#" className="brand"><Brand /></a>
        {selected && waiting > 0 && (
          <a href="#" className="waiting">{waiting} waiting for approval</a>
        )}
        <span className="user">{user}</span>
        <button onClick={() => api("/logout", {}).then(onSignedOut, onSignedOut)}>Sign out</button>
      </header>
      <main>
        {error && <p role="alert" className="notice bad">{error}</p>}
        {selected ? (
          <IncidentView
            key={selected}
            id={selected}
            listed={incidents?.find((i) => i.id === selected)?.status}
            onChange={refresh}
          />
        ) : (
          <Overview incidents={incidents} onStarted={refresh} />
        )}
      </main>
    </>
  );
}
