import { type FormEvent, useEffect, useState } from "react";
import { api, type ApiError, type Listed, type Sources, type Status } from "./api";
import { ago, causeName, dateTime, STATUS } from "./words";

const GROUPS: { name: string; holds: Status[] }[] = [
  { name: "Needs approval", holds: ["awaiting_approval"] },
  { name: "In progress", holds: ["investigating", "opening"] },
  { name: "Pull request open", holds: ["opened"] },
  { name: "No pull request", holds: ["closed", "rejected", "failed"] },
];

type Props = { incidents?: Listed[]; onStarted: () => void };

export function Overview({ incidents, onStarted }: Props) {
  return (
    <div className="overview">
      <History incidents={incidents} />
      <NewIncident onStarted={onStarted} />
    </div>
  );
}

function History({ incidents }: { incidents?: Listed[] }) {
  const [group, setGroup] = useState("");
  const holds = GROUPS.find((g) => g.name === group)?.holds;
  const waits = (i: Listed) => Number(i.status === "awaiting_approval");
  const shown = incidents
    ?.filter((i) => !holds || holds.includes(i.status))
    .sort((a, b) => waits(b) - waits(a)); // the rest stays newest first

  return (
    <section className="history">
      <header>
        <h1>Incidents</h1>
        <button
          className="jump"
          onClick={() => document.querySelector("form.new")?.scrollIntoView()}
        >
          New investigation
        </button>
      </header>
      <div className="filters" role="group" aria-label="Show">
        <button aria-pressed={!group} onClick={() => setGroup("")}>
          <b>{incidents?.length ?? "–"}</b> All
        </button>
        {GROUPS.map(({ name, holds }) => {
          const count = incidents?.filter((i) => holds.includes(i.status)).length;
          return (
            <button
              key={name}
              className={count && name === "Needs approval" ? "attention" : ""}
              aria-pressed={group === name}
              onClick={() => setGroup(group === name ? "" : name)}
            >
              <b>{count ?? "–"}</b> {name}
            </button>
          );
        })}
      </div>
      {!shown && <p className="muted">Loading incidents…</p>}
      {shown?.length === 0 && (
        <p className="empty">
          {group ? "Nothing here right now." : "No incidents yet. Start an investigation to see one."}
        </p>
      )}
      <ul className="incidents">
        {shown?.map((i) => (
          <li key={i.id}>
            <a href={`#${i.id}`} className={i.status}>
              <strong>{i.alert.title}</strong>
              <span className={`status ${i.status}`}>{STATUS[i.status]}</span>
              <span className="muted">
                {i.fault_type && (
                  <b>{causeName({ fault_type: i.fault_type, component: i.component })}</b>
                )}
                {i.alert.service}
                {i.recording && `, recording ${i.recording}`}
              </span>
              <time dateTime={i.created_at} title={dateTime(i.created_at)}>{ago(i.created_at)}</time>
            </a>
          </li>
        ))}
      </ul>
      {incidents?.length === 50 && <p className="muted">Only the 50 newest are shown.</p>}
    </section>
  );
}

function NewIncident({ onStarted }: { onStarted: () => void }) {
  // One ID per form, so sending it twice starts one investigation.
  const [requestId] = useState(() => crypto.randomUUID());
  const [error, setError] = useState("");
  const [sending, setSending] = useState(false);
  const [sources, setSources] = useState<Sources>();
  const [recording, setRecording] = useState("");

  useEffect(() => {
    api<Sources>("/sources").then(
      (found) => {
        setSources(found);
        if (!found.live) setRecording(found.recordings[0]?.id ?? "");
      },
      (e: ApiError) => setError(e.message),
    );
  }, []);

  const recorded = sources?.recordings.find((r) => r.id === recording);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    setSending(true);
    setError("");
    try {
      const { id } = await api<{ id: string }>("/incidents", {
        request_id: requestId,
        title: recorded?.title ?? form.get("title"),
        service: recorded?.service ?? form.get("service"),
        recording: recorded?.id ?? null,
      });
      onStarted();
      location.hash = id;
    } catch (e) {
      setError((e as ApiError).message);
      setSending(false);
    }
  }

  const choice = (id: string, name: string, detail: string) => (
    <label key={id} className="choice">
      <input
        type="radio"
        name="source"
        checked={recording === id}
        onChange={() => setRecording(id)}
      />
      <span>{name}</span>
      <small>{detail}</small>
    </label>
  );

  return (
    <form className="new" onSubmit={submit}>
      <h2>Start an investigation</h2>
      {!sources && !error && <p className="muted">Loading…</p>}
      {sources && (
        <>
          {sources.recordings.length > 0 && (
            <fieldset>
              <legend>Incident to investigate</legend>
              {sources.live && choice("", "The shop now", "Live logs and metrics")}
              {sources.recordings.map((r) =>
                choice(r.id, r.id, `Recorded ${dateTime(r.fired_at)}`),
              )}
            </fieldset>
          )}
          {recorded ? (
            <p className="alert">
              <span className="muted">Alert</span>
              {recorded.title}
            </p>
          ) : (
            <>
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
            </>
          )}
        </>
      )}
      {error && <p role="alert" className="notice bad">{error}</p>}
      <button className="primary" disabled={sending || !sources}>
        {sending ? "Starting…" : "Investigate"}
      </button>
      <p className="muted">
        Takes about half a minute and costs about 2 cents. Nothing is changed without your approval.
      </p>
    </form>
  );
}
