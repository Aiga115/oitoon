import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import api, { errorText } from "../api";

export default function AdminReviewPage() {
  const [stories, setStories] = useState([]);
  const [notes, setNotes] = useState({}); // story id -> the reason being typed
  const [error, setError] = useState("");

  useEffect(() => {
    api.get("/admin/reviews/").then((res) => setStories(res.data)).catch((err) => setError(errorText(err)));
  }, []);

  async function decide(s, action) {
    try {
      await api.post(`/admin/stories/${s.id}/${action}/`, { note: notes[s.id] ?? "" });
      setStories((all) => all.filter((x) => x.id !== s.id));
      setError("");
    } catch (err) {
      setError(errorText(err));
    }
  }

  return (
    <div>
      <h1>Review queue</h1>
      {error && <p className="error">{error}</p>}
      {stories.length === 0 && !error && <p>No story is waiting.</p>}
      {stories.map((s) => (
        <section className="review" key={s.id}>
          <h3><Link to={`/admin/stories/${s.id}`}>{s.title}</Link> by {s.author_username}</h3>
          {s.held_by && (
            <p className="meta">
              Held by rule {s.held_by.rule} ({Object.entries(s.held_by.facts)
                .map(([name, value]) => `${name}: ${value === null ? "none" : [].concat(value).join(", ")}`)
                .join("; ")})
            </p>
          )}
          <p className="excerpt">{s.excerpt}</p>
          <ul className="meta">
            {s.history.map((e) => (
              <li key={e.id}>{e.action} by {e.actor ?? "the rules"}{e.note && `: ${e.note}`}</li>
            ))}
          </ul>
          <input placeholder="Reason (needed to reject)" maxLength="500" value={notes[s.id] ?? ""}
            onChange={(e) => setNotes({ ...notes, [s.id]: e.target.value })} />{" "}
          <button onClick={() => decide(s, "approve")}>Approve</button>{" "}
          <button onClick={() => decide(s, "reject")}>Reject</button>
        </section>
      ))}
    </div>
  );
}
