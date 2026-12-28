import { useCallback, useEffect, useState } from "react";
import { api, type ApiError, type Incident, type Report, type Step } from "./api";
import { STATUS } from "./App";

const words = (name: string) => name.replaceAll("_", " ");
const time = (iso: string) => new Date(iso).toLocaleTimeString();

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

  // The server ends the stream when it has nothing left to do, so an open page lets it sleep.
  const busy = !incident || ["investigating", "opening"].includes(incident.status);
  useEffect(() => {
    if (!busy) return;
    const source = new EventSource(`/api/incidents/${encodeURIComponent(id)}/events`);
    source.onmessage = (message) => {
      const step: Step = { id: Number(message.lastEventId), ...JSON.parse(message.data) };
      setSteps((known) => (known.some((s) => s.id === step.id) ? known : [...known, step]));
      if (step.kind !== "tool") load();
    };
    source.addEventListener("end", () => {
      source.close();
      load();
    });
    return () => source.close();
  }, [id, load, busy]);

  if (!incident) return error ? <p role="alert" className="bad">{error}</p> : null;
  return (
    <article>
      <h1>{incident.alert.title}</h1>
      <p className="muted">
        <span className={`status ${incident.status}`}>{STATUS[incident.status]}</span>{" "}
        {incident.recording && `Recording ${incident.recording}, `}
        {incident.alert.service}, started by {incident.created_by} at{" "}
        {new Date(incident.created_at).toLocaleString()}
      </p>
      {error && <p role="alert" className="bad">{error}</p>}
      {incident.report && <Findings incident={incident} report={incident.report} />}
      <Outcome incident={incident} reload={load} />
      <Steps steps={steps} busy={incident.status === "investigating"} open={!incident.report} />
    </article>
  );
}

function Findings({ incident, report }: { incident: Incident; report: Report }) {
  const faults = [report, ...report.other_faults];
  return (
    <section>
      <h2>{faults.map((f) => `${words(f.fault_type)} in ${f.component}`).join(", and ")}</h2>
      <p>{report.summary}</p>
      <h3>Evidence</h3>
      <ul className="evidence">
        {report.evidence.map((e) => (
          <li key={e.evidence_id}>
            {e.claim}
            <details>
              <summary>Show the source</summary>
              <pre>{pretty(incident.evidence?.[e.evidence_id])}</pre>
            </details>
          </li>
        ))}
      </ul>
      <Points title="Ruled out" items={report.ruled_out} />
      <Points title="Not checked" items={report.not_checked} />
      {incident.usage && (
        <p className="muted">
          {incident.usage.seconds}s, {incident.usage.tool_calls} tool calls, $
          {incident.usage.cost.toFixed(3)}, {incident.usage.model}
        </p>
      )}
    </section>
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
    <details>
      <summary>{title} ({items.length})</summary>
      <ul>{items.map((item) => <li key={item}>{item}</li>)}</ul>
    </details>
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

  return (
    <section className="outcome">
      {report && (
        <>
          <h2>Proposed action: {words(report.action)}</h2>
          <p>{report.action_detail}</p>
        </>
      )}
      {status === "closed" && <p className="notice">{incident.note}</p>}
      {change && (
        <>
          <p>
            Pull request to <code>{change.repository}</code>, from <code>{change.branch}</code> into{" "}
            <code>{change.base}</code>: <strong>{change.title}</strong>
          </p>
          <Diff text={change.diff} />
          <details>
            <summary>Pull request description</summary>
            <pre>{change.body}</pre>
          </details>
        </>
      )}
      {status === "awaiting_approval" && change && (
        <div className="actions">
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
          <span className="muted">Approving sends exactly this change. It does not merge it.</span>
        </div>
      )}
      {decision && (
        <p className="muted">
          {decision.approved ? "Approved" : "Rejected"} by {decision.user_name} at{" "}
          {new Date(decision.at).toLocaleString()}
        </p>
      )}
      {status === "opening" && <p className="notice">Opening the pull request…</p>}
      {status === "opened" && incident.pull_request_url && (
        <p className="notice good">
          <a href={incident.pull_request_url} target="_blank" rel="noreferrer">
            Open the pull request on GitHub
          </a>
        </p>
      )}
      {status === "failed" && (
        <div className="notice bad">
          <p>{incident.note}</p>
          <button disabled={sending} onClick={() => send("retry", {})}>Try again</button>
        </div>
      )}
      {error && <p role="alert" className="bad">{error}</p>}
    </section>
  );
}

/** Characters that hide or reorder text must not slip past the person who approves. */
function visible(text: string) {
  return text.replace(
    /[\u0000-\u0008\u000b-\u001f\u007f-\u009f\u00ad\u200b-\u200f\u2028-\u202e\u2060-\u2069\ufeff\u{e0000}-\u{e007f}]/gu,
    (c) => `[hidden character U+${c.codePointAt(0)!.toString(16).toUpperCase().padStart(4, "0")}]`,
  );
}

function Diff({ text }: { text: string }) {
  const kind = (line: string) => {
    if (line.startsWith("+++") || line.startsWith("---")) return "file";
    if (line.startsWith("@@")) return "hunk";
    if (line.startsWith("+")) return "added";
    if (line.startsWith("-")) return "removed";
    return "";
  };
  return (
    <pre className="diff" aria-label="The exact change">
      {text.trimEnd().split("\n").map((line, i) => (
        <span key={i} className={kind(line)}>{visible(line) || " "}</span>
      ))}
    </pre>
  );
}

function Steps({ steps, busy, open }: { steps: Step[]; busy: boolean; open: boolean }) {
  return (
    <details className="steps" open={open}>
      <summary>Steps ({steps.length})</summary>
      <ol aria-live="polite">
        {steps.map((s) => (
          <li key={s.id} className={s.failed ? "bad" : ""}>
            <time>{time(s.at)}</time> {describe(s)}
          </li>
        ))}
        {busy && <li className="muted">Working…</li>}
      </ol>
    </details>
  );
}

function describe(step: Step): string {
  switch (step.kind) {
    case "started":
      return `${step.by} started the investigation`;
    case "tool": {
      const given = Object.entries(step.arguments ?? {}).map(([k, v]) => `${k}: ${v}`);
      return `${step.tool} (${given.join(", ")})${step.failed ? " failed" : ""}`;
    }
    case "attempt":
      return "The agent began";
    case "report":
      return "The agent submitted its report";
    case "status":
      return STATUS[step.status!] + (step.note ? `: ${step.note}` : "");
    case "decision":
      return `${step.by} ${step.approved ? "approved" : "rejected"} the change`;
    case "retry":
      return `${step.by} tried again`;
  }
}
