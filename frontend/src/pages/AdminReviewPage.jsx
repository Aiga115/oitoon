import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import api, { errorText } from "../api";
import { factRows, headline, ruleName } from "../moderation";

const STEPS = { hold: "Held for review", hide: "Hidden", approve: "Approved", reject: "Rejected",
  resubmit: "Sent back for review", restore: "Published again" };

function historyLine(e) {
  return `${STEPS[e.action] ?? e.action} ${e.actor ? `by ${e.actor}` : "automatically by the rules"}`;
}

function Why({ held }) {
  if (!held) return null;
  return (
    <div className="why">
      <strong>{headline({ ...held, byAi: held.by_ai })}</strong>
      {held.by_ai && <div>Rule: {ruleName(held.rule)}</div>}
      <dl>
        {factRows(held.facts).map(([label, value]) => (
          <div key={label}><dt>{label}:</dt> <dd>{value}</dd></div>
        ))}
      </dl>
    </div>
  );
}

export default function AdminReviewPage() {
  const [stories, setStories] = useState([]);
  const [notes, setNotes] = useState({}); // story id -> the reason being typed
  const [comments, setComments] = useState([]);
  const [error, setError] = useState("");

  useEffect(() => {
    api.get("/admin/reviews/").then((res) => setStories(res.data)).catch((err) => setError(errorText(err)));
    api.get("/admin/comments/reviews/").then((res) => setComments(res.data)).catch((err) => setError(errorText(err)));
  }, []);

  async function decideComment(c, action) {
    try {
      await api.post(`/admin/comments/${c.id}/${action}/`, { note: notes["c" + c.id] ?? "" });
      setComments((all) => all.filter((x) => x.id !== c.id));
      setError("");
    } catch (err) {
      setError(errorText(err));
    }
  }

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
          <Why held={s.held_by} />
          <p className="excerpt">{s.excerpt}</p>
          <ul className="meta">
            {s.history.map((e) => (
              <li key={e.id}>{historyLine(e)}{e.note && `: ${e.note}`}</li>
            ))}
          </ul>
          <input placeholder="Reason (needed to reject)" maxLength="500" value={notes[s.id] ?? ""}
            onChange={(e) => setNotes({ ...notes, [s.id]: e.target.value })} />{" "}
          <button onClick={() => decide(s, "approve")}>Approve</button>{" "}
          <button onClick={() => decide(s, "reject")}>Reject</button>
        </section>
      ))}

      <h2>Comments</h2>
      {comments.length === 0 && !error && <p>No comment is waiting.</p>}
      {comments.map((c) => (
        <section className="review" key={c.id}>
          <h3>Comment by {c.author_username} on <Link to={`/admin/stories/${c.story}`}>{c.story_title}</Link></h3>
          <Why held={c.held_by} />
          <p className="excerpt">{c.text}</p>
          <ul className="meta">
            {c.history.map((e) => (
              <li key={e.id}>{historyLine(e)}{e.note && `: ${e.note}`}</li>
            ))}
          </ul>
          <input placeholder="Reason (needed to reject)" maxLength="500" value={notes["c" + c.id] ?? ""}
            onChange={(e) => setNotes({ ...notes, ["c" + c.id]: e.target.value })} />{" "}
          <button onClick={() => decideComment(c, "approve")}>Approve</button>{" "}
          <button onClick={() => decideComment(c, "reject")}>Reject</button>
        </section>
      ))}
    </div>
  );
}
