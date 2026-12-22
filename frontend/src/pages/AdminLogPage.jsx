import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import api, { errorText } from "../api";
import { formatDate } from "../utils";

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
          <tr><th>Date</th><th>Story</th><th>Author</th><th>Rule</th><th>Action</th><th>Facts at that moment</th><th>Review</th></tr>
        </thead>
        <tbody>
          {entries.map((e) => (
            <tr key={e.id}>
              <td>{formatDate(e.created_at)}</td>
              <td><Link to={`/admin/stories/${e.story}`}>{e.story_title}</Link></td>
              <td>{e.author_username}</td>
              <td>
                {e.winner}
                {e.matched.length > 1 && <div>Also true: {e.matched.filter((m) => m !== e.winner).join(", ")}</div>}
              </td>
              <td>{e.actions.join(", ")}</td>
              <td>
                {Object.entries(e.facts).map(([name, value]) => (
                  <div key={name}>{name}: {value === null ? "none" : [].concat(value).join(", ")}</div>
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
