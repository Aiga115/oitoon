import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import api, { errorText } from "../api";
import CompareStories from "../components/CompareStories";
import { factRows, REASONS, reasonsOf, ruleName } from "../moderation";
import { formatDate } from "../utils";

const STEPS = { hold: "Held for review", hide: "Hidden", approve: "Approved", reject: "Rejected",
  resubmit: "Sent back for review", restore: "Published again" };

function historyLine(e) {
  return `${STEPS[e.action] ?? e.action} ${e.actor ? `by ${e.actor}` : "automatically by the rules"}`;
}

const waitingSince = (item) => item.history.at(-1)?.created_at ?? item.created_at;

// One thing to decide: a story or a comment.
function Card({ item, onDecide }) {
  const [note, setNote] = useState("");
  const [comparing, setComparing] = useState(false);
  const isStory = item.kind === "story";
  const held = item.held_by;
  const sentBack = item.history.at(-1)?.action === "resubmit";

  return (
    <section className="review-card">
      <div className="badges">
        <span className="badge what">{isStory ? "Story" : "Comment"}</span>
        {item.reasons.map((r) => <span key={r} className={`badge ${r}`}>{REASONS[r].label}</span>)}
        {sentBack && <span className="badge resubmitted">Sent back by the author</span>}
      </div>
      <h3>
        {isStory
          ? <><Link to={`/admin/stories/${item.id}`}>{item.title}</Link> by {item.author_username}</>
          : <>By {item.author_username}, under <Link to={`/admin/stories/${item.story}`}>{item.story_title}</Link></>}
      </h3>
      <p className="meta">Waiting since {formatDate(waitingSince(item))}</p>
      {item.reasons.map((r) => (
        <p key={r} className="hint"><strong>What to check:</strong> {REASONS[r].check}</p>
      ))}
      {sentBack && item.history.at(-1).note && <p className="hint">The author says: {item.history.at(-1).note}</p>}
      <blockquote>{isStory ? item.excerpt : item.text}</blockquote>

      {isStory && held?.source && (
        <>
          <p>Looks like <strong>{held.source.title}</strong> by {held.source.author}
            {" "}({held.facts["story.copy_percent"]}% when it was held).</p>
          <button className="secondary" onClick={() => setComparing(!comparing)}>
            {comparing ? "Close the comparison" : "Compare the two stories"}
          </button>
          {comparing && <CompareStories storyId={item.id} />}
        </>
      )}

      <details>
        <summary>Details and history</summary>
        {held && (
          <div className="why">
            <div>Rules that were true: {held.matched.map(ruleName).join(", ")}</div>
            <dl>
              {factRows(held.facts).map(([label, value]) => (
                <div key={label}><dt>{label}:</dt> <dd>{value}</dd></div>
              ))}
            </dl>
          </div>
        )}
        <ul className="meta">
          {item.history.map((e) => <li key={e.id}>{historyLine(e)}{e.note && `: ${e.note}`}</li>)}
        </ul>
      </details>

      <div className="decide">
        <input placeholder="Reason (needed to reject, the author sees it)" maxLength="500" value={note}
          onChange={(e) => setNote(e.target.value)} />
        <button onClick={() => onDecide(item, "approve", note)}>Approve and publish</button>
        <button className="secondary" onClick={() => onDecide(item, "reject", note)}>Reject</button>
      </div>
    </section>
  );
}

export default function AdminReviewPage() {
  const [items, setItems] = useState(null);
  const [filter, setFilter] = useState("all");
  const [error, setError] = useState("");

  useEffect(() => {
    Promise.all([api.get("/admin/reviews/"), api.get("/admin/comments/reviews/")])
      .then(([stories, comments]) => {
        const all = [
          ...stories.data.map((s) => ({ ...s, kind: "story" })),
          ...comments.data.map((c) => ({ ...c, kind: "comment" })),
        ].map((item) => ({ ...item, reasons: reasonsOf(item.held_by) }));
        setItems(all.sort((a, b) => waitingSince(a).localeCompare(waitingSince(b)))); // the oldest first
      })
      .catch((err) => setError(errorText(err)));
  }, []);

  async function decide(item, action, note) {
    const path = item.kind === "story" ? "stories" : "comments";
    try {
      await api.post(`/admin/${path}/${item.id}/${action}/`, { note });
      setItems((all) => all.filter((x) => x !== item));
      setError("");
    } catch (err) {
      setError(errorText(err));
    }
  }

  const count = (reason) => (items ?? []).filter((i) => i.reasons.includes(reason)).length;
  const tabs = Object.keys(REASONS).filter((r) => count(r) > 0);
  const chosen = tabs.includes(filter) ? filter : "all";
  const shown = (items ?? []).filter((i) => chosen === "all" || i.reasons.includes(chosen));

  return (
    <div>
      <h1>Moderation dashboard</h1>
      <ol className="steps">
        <li>Choose a type of problem, or look at everything.</li>
        <li>Read the card: it says why it is here and what to check.</li>
        <li>Approve to publish it, or write a reason and reject it.</li>
      </ol>
      {error && <p className="error" role="alert">{error}</p>}
      {items && (
        <div className="tabs">
          {["all", ...tabs].map((r) => (
            <button key={r} className={r === chosen ? "" : "secondary"} aria-pressed={r === chosen}
              onClick={() => setFilter(r)}>
              {r === "all" ? "Everything" : REASONS[r].label} ({r === "all" ? items.length : count(r)})
            </button>
          ))}
        </div>
      )}
      {items?.length === 0 && <p>Nothing is waiting. Well done!</p>}
      {shown.map((item) => <Card key={item.kind + item.id} item={item} onDecide={decide} />)}
    </div>
  );
}
