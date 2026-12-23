import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import api, { errorText } from "../api";
import { useAuth } from "../AuthContext";
import useSettings from "../useSettings";
import { formatDate } from "../utils";

const LABELS = {
  checking: "Being checked. Only you can see it for a moment.",
  in_review: "Waiting for review. Only you can see it.",
  hidden: "Hidden. Only you can see it.",
  rejected: "Rejected.",
};

export default function Comments({ storyId, canWrite }) {
  const { user, admin, can } = useAuth();
  const maxLength = useSettings()["comment.max_length"];
  const [comments, setComments] = useState([]);
  const [text, setText] = useState("");
  const [editing, setEditing] = useState(null); // { id, text }
  const [reported, setReported] = useState([]);
  const [error, setError] = useState("");
  const url = `/stories/${storyId}/comments/`;

  useEffect(() => {
    api.get(url).then((res) => setComments(res.data)).catch((err) => setError(errorText(err)));
  }, [url, user]);

  // While one of your comments is being checked, look again every few seconds.
  useEffect(() => {
    if (!comments.some((c) => c.state === "checking")) return;
    const timer = setTimeout(() => {
      api.get(url).then((res) => setComments(res.data)).catch(() => {});
    }, 3000);
    return () => clearTimeout(timer);
  }, [comments, url]);

  // Every change goes through here, so errors are shown in one place.
  async function run(action) {
    try {
      await action();
      setError("");
    } catch (err) {
      setError(errorText(err));
    }
  }

  const add = () => run(async () => {
    const res = await api.post(url, { text });
    setComments((all) => [...all, res.data]);
    setText("");
  });

  const save = () => run(async () => {
    const res = await api.put(`/comments/${editing.id}/`, { text: editing.text });
    setComments((all) => all.map((c) => (c.id === res.data.id ? res.data : c)));
    setEditing(null);
  });

  const remove = (id) => run(async () => {
    if (!window.confirm("Delete this comment?")) return;
    // Admin addresses get the admin token in api.js.
    await api.delete(user ? `/comments/${id}/` : `/admin/comments/${id}/`);
    setComments((all) => all.filter((c) => c.id !== id));
  });

  // Pressing the same thumb again takes the vote back.
  const vote = (c, value) => run(async () => {
    const address = `/comments/${c.id}/vote/`;
    const res = c.my_vote === value ? await api.delete(address) : await api.put(address, { value });
    setComments((all) => all.map((x) => (x.id === c.id ? res.data : x)));
  });

  const report = (id) => run(async () => {
    await api.post(`/comments/${id}/report/`);
    setReported((all) => [...all, id]);
  });

  return (
    <section className="comments">
      <h2>Comments</h2>
      {comments.length === 0 && <p>No comments yet.</p>}
      {comments.map((c) => (
        <article className="comment" key={c.id}>
          <p className="meta">
            <Link to={`/authors/${c.author_username}`}>{c.author_username}</Link> · {formatDate(c.created_at)}
          </p>
          {editing?.id === c.id ? (
            <>
              <textarea rows="3" maxLength={maxLength} value={editing.text}
                onChange={(e) => setEditing({ id: c.id, text: e.target.value })} />
              <button onClick={save}>Save</button>{" "}
              <button className="secondary" onClick={() => setEditing(null)}>Cancel</button>
            </>
          ) : (
            <p className="comment-text">{c.text}</p>
          )}
          {LABELS[c.state] && <p className="error">{LABELS[c.state]} {c.note}</p>}
          {c.state === "public" && (
            <p className="votes">
              {[[1, "👍", "Like", c.likes], [-1, "👎", "Dislike", c.dislikes]].map(([value, icon, label, count]) => (
                <button key={value} className={c.my_vote === value ? "vote chosen" : "vote"}
                  aria-label={label} aria-pressed={c.my_vote === value} title={label}
                  disabled={!can("comment.vote") || user === c.author_username} onClick={() => vote(c, value)}>
                  {icon} {count}
                </button>
              ))}
            </p>
          )}
          {editing?.id !== c.id && (
            <p>
              {user === c.author_username && can("comment.write") && c.state !== "rejected" && (
                <button className="secondary" onClick={() => setEditing({ id: c.id, text: c.text })}>Edit</button>
              )}{" "}
              {(user === c.author_username || (admin && !user && can("comment.delete_any"))) && (
                <button className="secondary" onClick={() => remove(c.id)}>Delete</button>
              )}
              {can("comment.report") && user !== c.author_username && c.state === "public" && (
                reported.includes(c.id)
                  ? <span>Thank you for the report.</span>
                  : <button className="secondary" onClick={() => report(c.id)}>Report</button>
              )}
            </p>
          )}
        </article>
      ))}
      {error && <p className="error">{error}</p>}
      {canWrite && can("comment.write") && (
        <div>
          <textarea rows="3" maxLength={maxLength} placeholder="Write a comment" value={text}
            onChange={(e) => setText(e.target.value)} />
          <button onClick={add} disabled={!text.trim()}>Comment</button>
        </div>
      )}
      {canWrite && !user && <p><Link to="/login">Log in</Link> to comment.</p>}
    </section>
  );
}
