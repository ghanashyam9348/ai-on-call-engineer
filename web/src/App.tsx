import { type FormEvent, useCallback, useEffect, useState } from "react";
import { api, ApiError, type Listed, type Status } from "./api";
import { IncidentView } from "./IncidentView";

export const STATUS: Record<Status, string> = {
  investigating: "Investigating",
  awaiting_approval: "Needs approval",
  opening: "Opening pull request",
  opened: "Pull request open",
  rejected: "Rejected",
  closed: "No code change",
  failed: "Stopped",
};

export function App() {
  const [user, setUser] = useState<string | null>();
  const [error, setError] = useState("");

  useEffect(() => {
    api<{ name: string }>("/me").then(
      (me) => setUser(me.name),
      (e: ApiError) => (e.status === 401 ? setUser(null) : setError(e.message)),
    );
  }, []);

  if (error) return <p className="notice bad">{error}</p>;
  if (user === undefined) return null;
  if (user === null) return <SignIn onDone={setUser} />;
  return <Incidents user={user} onSignedOut={() => setUser(null)} />;
}

function SignIn({ onDone }: { onDone: (name: string) => void }) {
  const [error, setError] = useState("");

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    try {
      const me = await api<{ name: string }>("/login", {
        name: form.get("name"),
        password: form.get("password"),
      });
      onDone(me.name);
    } catch (e) {
      setError((e as ApiError).message);
    }
  }

  return (
    <form className="sign-in" onSubmit={submit}>
      <h1>On-call engineer</h1>
      <label>
        Name
        <input name="name" autoComplete="username" required autoFocus />
      </label>
      <label>
        Password
        <input name="password" type="password" autoComplete="current-password" required />
      </label>
      {error && <p role="alert" className="bad">{error}</p>}
      <button className="primary">Sign in</button>
    </form>
  );
}

function Incidents({ user, onSignedOut }: { user: string; onSignedOut: () => void }) {
  const [incidents, setIncidents] = useState<Listed[]>();
  const [selected, setSelected] = useState(location.hash.slice(1));

  const refresh = useCallback(() => {
    api<Listed[]>("/incidents").then(setIncidents, (e: ApiError) => {
      if (e.status === 401) onSignedOut();
    });
  }, [onSignedOut]);

  useEffect(() => {
    refresh();
    const timer = setInterval(refresh, 5000);
    const follow = () => setSelected(location.hash.slice(1));
    addEventListener("hashchange", follow);
    return () => {
      clearInterval(timer);
      removeEventListener("hashchange", follow);
    };
  }, [refresh]);

  return (
    <div className="layout">
      <aside>
        <header>
          <a href="#" className="brand">On-call engineer</a>
          <button
            className="quiet"
            onClick={() => api("/logout", {}).then(onSignedOut, onSignedOut)}
          >
            Sign out {user}
          </button>
        </header>
        <a className="button" href="#">New investigation</a>
        <nav aria-label="Incidents">
          {incidents?.map((i) => (
            <a key={i.id} href={`#${i.id}`} aria-current={i.id === selected ? "page" : undefined}>
              <strong>{i.alert.title}</strong>
              <span className={`status ${i.status}`}>{STATUS[i.status]}</span>
              <time>{new Date(i.created_at).toLocaleString()}</time>
            </a>
          ))}
          {incidents?.length === 0 && <p className="muted">No incidents yet.</p>}
        </nav>
      </aside>
      <main>
        {selected ? (
          <IncidentView key={selected} id={selected} onChange={refresh} />
        ) : (
          <NewIncident onStarted={refresh} />
        )}
      </main>
    </div>
  );
}

function NewIncident({ onStarted }: { onStarted: () => void }) {
  // One ID per form, so sending it twice starts one investigation.
  const [requestId] = useState(() => crypto.randomUUID());
  const [error, setError] = useState("");
  const [sending, setSending] = useState(false);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    setSending(true);
    try {
      const { id } = await api<{ id: string }>("/incidents", {
        request_id: requestId,
        title: form.get("title"),
        service: form.get("service"),
      });
      onStarted();
      location.hash = id;
    } catch (e) {
      setError((e as ApiError).message);
      setSending(false);
    }
  }

  return (
    <form className="new" onSubmit={submit}>
      <h1>New investigation</h1>
      <p className="muted">
        The agent reads the shop's logs, metrics and deploys. It costs about 2 cents.
      </p>
      <label>
        What is wrong?
        <input
          name="title"
          required
          minLength={3}
          maxLength={200}
          defaultValue="Customers report failed or slow orders"
        />
      </label>
      <label>
        Service that alerted
        <select name="service">
          <option>orders</option>
          <option>inventory</option>
          <option>payments</option>
        </select>
      </label>
      {error && <p role="alert" className="bad">{error}</p>}
      <button className="primary" disabled={sending}>Investigate</button>
    </form>
  );
}
