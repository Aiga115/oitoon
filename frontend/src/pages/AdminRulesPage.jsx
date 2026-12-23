import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import api, { errorText } from "../api";
import { ruleName } from "../moderation";
import { formatDate } from "../utils";

const EXAMPLE = `RULE long_first_story PRIORITY 10 ON story.publish
WHEN author.story_count == 0 AND story.words > 5000
THEN HOLD_FOR_REVIEW`;

function TestResult({ result }) {
  const things = result.event === "story.publish" ? "stories" : "comments";
  const action = result.actions.includes("HIDE") ? "hidden" : "held for review";
  return (
    <div className="why">
      <strong>
        {result.matched} of {result.checked} published {things} match. They would be {action}.
      </strong>
      <div className="meta">This is a test run. Nothing was saved or changed.</div>
      {result.overruled > 0 && <div>For {result.overruled} of them another rule would decide instead.</div>}
      {result.not_rated > 0 && (
        <div>{result.not_rated} have no saved AI score, so AI conditions could not be fully tried on them.</div>
      )}
      <ul>
        {result.matches.map((m, i) => (
          <li key={i}>
            <Link to={`/stories/${m.story}`}>{m.title}</Link> by {m.author}
            {m.decided_by !== result.name && ` (decided by ${ruleName(m.decided_by)})`}
          </li>
        ))}
      </ul>
      {result.matched > result.matches.length && <div className="meta">Only the newest {result.matches.length} are listed.</div>}
    </div>
  );
}

export default function AdminRulesPage() {
  const [rules, setRules] = useState([]);
  const [words, setWords] = useState(null);
  const [text, setText] = useState(EXAMPLE);
  const [editing, setEditing] = useState(null); // the saved rule in the box, or null for a new one
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const [result, setResult] = useState(null); // what a test run found
  const [versions, setVersions] = useState([]);

  const load = () => api.get("/admin/rules/").then((res) => setRules(res.data));

  useEffect(() => {
    load().catch((err) => setError(errorText(err)));
    api.get("/admin/rules/words/").then((res) => setWords(res.data)).catch((err) => setError(errorText(err)));
  }, []);

  // Runs one request, then shows either the success message or the mistake.
  async function run(action) {
    setMessage("");
    setError("");
    try {
      setMessage(await action());
    } catch (err) {
      setError(errorText(err));
    }
  }

  const loadVersions = (id) =>
    api.get(`/admin/rules/${id}/versions/`).then((res) => setVersions(res.data))
      .catch((err) => setError(errorText(err)));

  const test = () =>
    run(async () => {
      setResult(null);
      const res = await api.post("/admin/rules/test/", { text, id: editing?.id });
      setResult(res.data);
      return "";
    });

  function open(rule) {
    setEditing(rule);
    setText(rule ? rule.text : "");
    setResult(null);
    setVersions([]);
    if (rule) loadVersions(rule.id);
    setMessage("");
    setError("");
  }

  const check = () =>
    run(async () => {
      await api.post("/admin/rules/check/", { text, id: editing?.id });
      return "The rule is correct. It is not saved yet.";
    });

  const save = () =>
    run(async () => {
      const res = editing
        ? await api.patch(`/admin/rules/${editing.id}/`, { text })
        : await api.post("/admin/rules/", { text });
      setEditing(res.data);
      await load();
      await loadVersions(res.data.id);
      return `Saved ${res.data.name}.`;
    });

  const toggle = (rule) =>
    run(async () => {
      await api.patch(`/admin/rules/${rule.id}/`, { is_active: !rule.is_active });
      await load();
      return `${rule.name} is now ${rule.is_active ? "off" : "on"}.`;
    });

  function remove(rule) {
    if (!window.confirm(`Delete the rule ${rule.name}?`)) return;
    run(async () => {
      await api.delete(`/admin/rules/${rule.id}/`);
      if (editing?.id === rule.id) open(null);
      await load();
      return `Deleted ${rule.name}.`;
    });
  }

  return (
    <div>
      <h1>Rules</h1>
      <p>{editing ? `Editing ${editing.name}` : "New rule"}</p>
      <textarea className="rule-box" rows="6" spellCheck="false" value={text}
        onChange={(e) => setText(e.target.value)} />
      <p>
        <button onClick={check}>Check</button> <button onClick={test}>Test</button>{" "}
        <button onClick={save}>Save</button>{" "}
        <button className="secondary" onClick={() => open(null)}>New rule</button>
      </p>
      {error && <p className="error">{error}</p>}
      {message && <p>{message}</p>}
      {result && <TestResult result={result} />}
      {versions.length > 0 && (
        <details>
          <summary>History of {editing.name} ({versions.length})</summary>
          {versions.map((v) => (
            <div key={v.id}>
              <p className="meta">
                Version {v.number}, {formatDate(v.created_at)}{v.actor && `, by ${v.actor}`}{" "}
                {v.text !== text && (
                  <button className="secondary" onClick={() => { setText(v.text); setResult(null); }}>
                    Put in the box
                  </button>
                )}
              </p>
              <pre className="rule-text">{v.text}</pre>
            </div>
          ))}
        </details>
      )}
      {words && (
        <p className="meta">
          Events: {words.events.join(", ")}. Facts: {Object.entries(words.facts)
            .map(([name, type]) => `${name} (${type})`).join(", ")}. Actions: {words.actions.join(", ")}.
        </p>
      )}
      <table>
        <thead>
          <tr><th>Rule</th><th>Text</th><th>On</th><th></th></tr>
        </thead>
        <tbody>
          {rules.map((r) => (
            <tr key={r.id}>
              <td>{r.name}</td>
              <td><pre className="rule-text">{r.text}</pre></td>
              <td>{r.is_active ? "Yes" : "No"}</td>
              <td>
                <button onClick={() => open(r)}>Edit</button>{" "}
                <button onClick={() => toggle(r)}>{r.is_active ? "Turn off" : "Turn on"}</button>{" "}
                <button onClick={() => remove(r)}>Delete</button>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
