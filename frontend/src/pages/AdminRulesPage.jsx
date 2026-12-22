import { useEffect, useState } from "react";
import api, { errorText } from "../api";

const EXAMPLE = `RULE long_first_story PRIORITY 10 ON story.publish
WHEN author.story_count == 0 AND story.words > 5000
THEN HOLD_FOR_REVIEW`;

export default function AdminRulesPage() {
  const [rules, setRules] = useState([]);
  const [words, setWords] = useState(null);
  const [text, setText] = useState(EXAMPLE);
  const [editing, setEditing] = useState(null); // the saved rule in the box, or null for a new one
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");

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

  function open(rule) {
    setEditing(rule);
    setText(rule ? rule.text : "");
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
        <button onClick={check}>Check</button> <button onClick={save}>Save</button>{" "}
        <button className="secondary" onClick={() => open(null)}>New rule</button>
      </p>
      {error && <p className="error">{error}</p>}
      {message && <p>{message}</p>}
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
