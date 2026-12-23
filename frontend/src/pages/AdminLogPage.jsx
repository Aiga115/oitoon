import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import api, { errorText } from "../api";
import { formatDate } from "../utils";
import { ACTIONS, factRows, headline, ruleName } from "../moderation";

export default function AdminLogPage() {
  const [entries, setEntries] = useState([]);
  const [error, setError] = useState("");

  useEffect(() => {
    api.get("/admin/decisions/").then((res) => setEntries(res.data)).catch((err) => setError(errorText(err)));
  }, []);

  return (
    <div>
      <h1>Rule log</h1>
      {error && <p className="error">{error}</p>}
      <table>
        <thead>
          <tr><th>Date</th><th>Story</th><th>Author</th><th>Why</th><th>Action</th><th>Facts at that moment</th><th>Review</th></tr>
        </thead>
        <tbody>
          {entries.map((e) => (
            <tr key={e.id}>
              <td>{formatDate(e.created_at)}</td>
              <td>
                <Link to={`/admin/stories/${e.story}`}>{e.story_title}</Link>
                {e.comment_text && <div>Comment: "{e.comment_text.slice(0, 80)}"</div>}
              </td>
              <td>{e.comment_author ?? e.author_username}</td>
              <td>
                <strong>{headline({ rule: e.winner, facts: e.facts, actions: e.actions, byAi: e.by_ai })}</strong>
                {e.by_ai && <div>Rule: {ruleName(e.winner)}</div>}
                {e.matched.length > 1 && <div>Also true: {e.matched.filter((m) => m !== e.winner).map(ruleName).join(", ")}</div>}
              </td>
              <td>{e.actions.map((a) => ACTIONS[a] ?? a).join(", ")}</td>
              <td>
                {factRows(e.facts).map(([label, value]) => (
                  <div key={label}>{label}: {value}</div>
                ))}
              </td>
              <td>{e.outcome ? `${e.outcome} by ${e.reviewed_by ?? "a deleted admin"}` : ""}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
