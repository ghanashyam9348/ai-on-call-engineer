import { useCallback, useEffect, useState } from "react";
import { api, type ApiError, type Incident, type Report, type Step } from "./api";
import { Diff, visible } from "./Diff";
import { actionName, causeName, clock, dateTime, describe, sourceKind, STATUS } from "./words";

type Props = { id: string; listed?: string; onChange: () => void };

/** listed is the status in the list, which also changes when someone else decides. */
export function IncidentView({ id, listed, onChange }: Props) {
  const [incident, setIncident] = useState<Incident>();
  const [steps, setSteps] = useState<Step[]>([]);
  const [error, setError] = useState("");

  const load = useCallback(() => {
    api<Incident>(`/incidents/${encodeURIComponent(id)}`).then(
      (found) => {
        setIncident(found);
        setError("");
      },
      (e: ApiError) => setError(e.message),
    );
    onChange();
  }, [id, onChange]);

  useEffect(load, [load, listed]);

  // Also opened for a finished incident, to show its steps. The server sends the past ones and ends
  // the stream when it has nothing left to do, so an open page lets it sleep.
  const busy = !!incident && ["investigating", "opening"].includes(incident.status);
  useEffect(() => {
    const source = new EventSource(`/api/incidents/${encodeURIComponent(id)}/events`);
    source.onmessage = (message) => {
      const step: Step = { id: Number(message.lastEventId), ...JSON.parse(message.data) };
      setSteps((known) => (known.some((s) => s.id === step.id) ? known : [...known, step]));
      if (busy && step.kind !== "tool") load();
    };
    source.addEventListener("end", () => {
      source.close();
      if (busy) load();
    });
    return () => source.close();
  }, [id, load, busy]);

  if (!incident) {
    return error ? (
      <p role="alert" className="notice bad">{error} <a href="#">Back to all incidents</a></p>
    ) : (
      <p className="muted">Loading the incident…</p>
    );
  }
  const { alert, recording, report, status } = incident;
  return (
    <article>
      <a href="#" className="back">All incidents</a>
      <header className="title">
        <h1>{alert.title}</h1>
        <span className={`status ${status}`}>{STATUS[status]}</span>
      </header>
      <p className="muted">
        {alert.service}
        {recording && `, recording ${recording}`}, started by {incident.created_by} on{" "}
        {dateTime(incident.created_at)}
      </p>
      <Progress incident={incident} />
      {error && <p role="alert" className="notice bad">{error}</p>}
      <div className="columns">
        <div>
          {status === "investigating" && <Working steps={steps} />}
          {report && <Findings incident={incident} report={report} />}
          <Outcome incident={incident} reload={load} />
        </div>
        <aside>
          {incident.usage && (
            <dl className="facts">
              <div><dt>Time</dt><dd>{incident.usage.seconds.toFixed(0)} s</dd></div>
              <div><dt>Cost</dt><dd>${incident.usage.cost.toFixed(3)}</dd></div>
              <div><dt>Lookups</dt><dd>{incident.usage.tool_calls}</dd></div>
              <div><dt>Model</dt><dd>{incident.usage.model}</dd></div>
            </dl>
          )}
          <Steps steps={steps} busy={busy} />
        </aside>
      </div>
    </article>
  );
}

/** Where the incident stands on its way to a pull request. */
function Progress({ incident }: { incident: Incident }) {
  const { change, decision, report, status } = incident;
  if (status === "closed" || (status === "failed" && !change)) return null; // it left this way
  const stages = [
    { name: "Investigate", done: !!report },
    { name: "Prepare the fix", done: !!change },
    { name: decision ? (decision.approved ? "Approved" : "Rejected") : "Approve", done: !!decision },
    { name: "Open pull request", done: status === "opened" },
  ];
  const now = status === "rejected" ? -1 : stages.findIndex((s) => !s.done);
  return (
    <ol className="progress" aria-label="Progress">
      {stages.map((s, i) => (
        <li
          key={s.name}
          className={s.done ? "done" : i === now ? status : ""}
          aria-current={i === now ? "step" : undefined}
        >
          {s.name}
        </li>
      ))}
    </ol>
  );
}

function Working({ steps }: { steps: Step[] }) {
  const last = steps.at(-1);
  return (
    <section className="panel working">
      <h2>Looking for the cause</h2>
      <p>{last ? describe(last) : "Starting"}. This usually takes about half a minute.</p>
    </section>
  );
}

function Findings({ incident, report }: { incident: Incident; report: Report }) {
  const faults = [report, ...report.other_faults];
  return (
    <>
      <section className="panel cause">
        <p className="label">Likely cause</p>
        <h2>{faults.map(causeName).join(", and ")}</h2>
        <p>{report.summary}</p>
      </section>
      {report.evidence.length > 0 && (
        <section>
          <h2>Evidence</h2>
          <ol className="evidence">
            {report.evidence.map((e) => (
              <li key={e.evidence_id}>
                <details>
                  <summary>
                    <span className="kind">{sourceKind(e.evidence_id)}</span>
                    <span>{e.claim}</span>
                  </summary>
                  <pre tabIndex={0}>{visible(pretty(incident.evidence?.[e.evidence_id]))}</pre>
                </details>
              </li>
            ))}
          </ol>
        </section>
      )}
      <div className="checks">
        <Points title="Ruled out" items={report.ruled_out} />
        <Points title="Not checked" items={report.not_checked} />
      </div>
    </>
  );
}

function pretty(text?: string) {
  if (!text) return "The source was not saved.";
  try {
    return JSON.stringify(JSON.parse(text), null, 2).replaceAll("\\n", "\n");
  } catch {
    return text;
  }
}

function Points({ title, items }: { title: string; items: string[] }) {
  if (!items.length) return null;
  return (
    <section>
      <h2>{title}</h2>
      <ul>{items.map((item) => <li key={item}>{item}</li>)}</ul>
    </section>
  );
}

function Outcome({ incident, reload }: { incident: Incident; reload: () => void }) {
  const [error, setError] = useState("");
  const [sending, setSending] = useState(false);
  const { change, decision, report, status } = incident;

  async function send(path: string, body: object) {
    setSending(true);
    setError("");
    try {
      await api(`/incidents/${incident.id}/${path}`, body);
    } catch (e) {
      setError((e as ApiError).message);
    }
    setSending(false);
    reload();
  }

  if (!report && status !== "failed") return null;
  return (
    <section className={`${report ? "panel" : ""} outcome ${status}`}>
      {report && (
        <>
          <p className="label">{change ? "Proposed fix" : "What a person should do"}</p>
          <h2>{actionName(report.action)}</h2>
          <p>{report.action_detail}</p>
        </>
      )}
      {status === "closed" && incident.note && (
        <p className="notice">No pull request: {incident.note}</p>
      )}
      {change && (
        <>
          <h3>{visible(change.title)}</h3>
          <p className="muted">
            Into <code>{change.base}</code> of <code>{change.repository}</code>, from{" "}
            <code>{change.branch}</code>
          </p>
          <Diff text={change.diff} />
          <details>
            <summary>Pull request description</summary>
            <pre tabIndex={0}>{visible(change.body)}</pre>
          </details>
        </>
      )}
      {status === "awaiting_approval" && change && (
        <div className="decide">
          <p>Read the change above. Approving sends exactly this. It does not merge it.</p>
          <button
            className="primary"
            disabled={sending}
            onClick={() => send("decision", { decision: "approve", digest: change.digest })}
          >
            Approve and open pull request
          </button>
          <button
            disabled={sending}
            onClick={() => send("decision", { decision: "reject", digest: change.digest })}
          >
            Reject
          </button>
        </div>
      )}
      {decision && (
        <p>
          <strong>{decision.approved ? "Approved" : "Rejected"}</strong> by {decision.user_name} on{" "}
          {dateTime(decision.at)}
          {!decision.approved && ". Nothing was sent to GitHub."}
        </p>
      )}
      {status === "opening" && (
        <p className="notice">Opening the pull request. This can take about a minute.</p>
      )}
      {status === "opened" && incident.pull_request_url && (
        <a
          className="button primary"
          href={incident.pull_request_url}
          target="_blank"
          rel="noreferrer"
        >
          View the pull request on GitHub
        </a>
      )}
      {status === "failed" && (
        <div className="notice bad">
          <p>{incident.note}</p>
          <button disabled={sending} onClick={() => send("retry", {})}>Try again</button>
        </div>
      )}
      {error && <p role="alert" className="notice bad">{error}</p>}
    </section>
  );
}

function Steps({ steps, busy }: { steps: Step[]; busy: boolean }) {
  return (
    <section className="steps">
      <h2>What the agent did</h2>
      <ol aria-live="polite">
        {steps.map((s) => {
          const given = Object.entries(s.arguments ?? {});
          return (
            <li key={s.id} className={s.failed || s.status === "failed" ? "bad" : `step-${s.kind}`}>
              <time dateTime={s.at}>{clock(s.at)}</time>
              <span>{describe(s)}</span>
              {given.length > 0 && (
                <details>
                  <summary>Details</summary>
                  <code>{given.map(([k, v]) => `${k}: ${v}`).join("\n")}</code>
                </details>
              )}
            </li>
          );
        })}
        {busy && <li className="now">Working…</li>}
      </ol>
    </section>
  );
}
