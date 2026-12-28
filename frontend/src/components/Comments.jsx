import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import api, { errorText } from "../api";
import { useAuth } from "../AuthContext";
import useSettings from "../useSettings";
import { formatDate } from "../utils";
import Pager from "./Pager";
import usePaged from "../usePaged";

const LABELS = {
  checking: "Being checked. Only you can see it for a moment.",
  in_review: "Waiting for review. Only you can see it.",
  hidden: "Hidden. Only you can see it.",
  rejected: "Rejected.",
};

export default function Comments({ storyId, canWrite }) {
  const { user, admin, can } = useAuth();
  const maxLength = useSettings()["comment.max_length"];
  const [text, setText] = useState("");
  const [editing, setEditing] = useState(null); // { id, text }
  const [replying, setReplying] = useState(null); // { id, text }
  const [reported, setReported] = useState([]);
  const [error, setError] = useState("");
  const url = `/stories/${storyId}/comments/`;
  // "as" is only there so that logging in or out loads the comments again.
  const { data, setData, error: loadError, setPage, reload } = usePaged(url, { as: user ?? "" });
  const comments = data?.results ?? [];

  // While one of your comments is being checked, look again every few seconds.
  useEffect(() => {
    if (!comments.some((c) => c.state === "checking")) return;
    const timer = setTimeout(reload, 3000);
    return () => clearTimeout(timer);
  }, [data, reload]);

  // Changes one comment on the page without loading the page again.
  const replace = (fresh) => setData({ ...data, results: comments.map((c) => (c.id === fresh.id ? fresh : c)) });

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
    await api.post(url, { text });
    setText("");
    setPage("last"); // comments are oldest first, so the new one is on the last page
  });

  const reply = () => run(async () => {
    await api.post(url, { text: replying.text, reply_to: replying.id });
    setReplying(null);
    reload();
  });

  const save = () => run(async () => {
    const res = await api.put(`/comments/${editing.id}/`, { text: editing.text });
    replace(res.data);
    setEditing(null);
  });

  const remove = (id) => run(async () => {
    const answered = comments.some((c) => c.parent === id);
    if (!window.confirm(answered ? "Delete this comment and the replies to it?" : "Delete this comment?")) return;
    // Admin addresses get the admin token in api.js.
    await api.delete(user ? `/comments/${id}/` : `/admin/comments/${id}/`);
    reload();
  });

  // Pressing the same thumb again takes the vote back.
  const vote = (c, value) => run(async () => {
    const address = `/comments/${c.id}/vote/`;
    const res = c.my_vote === value ? await api.delete(address) : await api.put(address, { value });
    replace(res.data);
  });

  const report = (id) => run(async () => {
    await api.post(`/comments/${id}/report/`);
    setReported((all) => [...all, id]);
  });

  function show(c) {
    return (
      <article className={c.parent ? "comment reply" : "comment"} key={c.id}>
        <p className="meta">
          <Link to={`/authors/${c.author_username}`}>{c.author_username}</Link> · {formatDate(c.created_at)}
          {c.reply_to_username && ` · reply to ${c.reply_to_username}`}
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
            {canWrite && can("comment.write") && c.state === "public" && (
              <button className="secondary" onClick={() => setReplying({ id: c.id, text: "" })}>Reply</button>
            )}{" "}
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
        {replying?.id === c.id && (
          <div>
            <textarea rows="2" maxLength={maxLength} placeholder={`Reply to ${c.author_username}`} autoFocus
              value={replying.text} onChange={(e) => setReplying({ id: c.id, text: e.target.value })} />
            <button onClick={reply} disabled={!replying.text.trim()}>Send reply</button>{" "}
            <button className="secondary" onClick={() => setReplying(null)}>Cancel</button>
          </div>
        )}
      </article>
    );
  }

  // Each comment is followed by its replies. A reply whose comment we may not see stands alone.
  const shown = new Set(comments.map((c) => c.id));
  const threads = comments
    .filter((c) => !shown.has(c.parent))
    .flatMap((top) => [top, ...comments.filter((c) => c.parent === top.id)]);

  return (
    <section className="comments">
      <h2>Comments</h2>
      {data?.count === 0 && <p>No comments yet.</p>}
      {threads.map(show)}
      <Pager data={data} onPage={setPage} />
      {(error || loadError) && <p className="error">{error || loadError}</p>}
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
