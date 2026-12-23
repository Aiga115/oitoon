import { Link } from "react-router-dom";
import { formatDate } from "../utils";

// Stories as short lines, one each.
export default function StoryList({ stories }) {
  return (
    <ul className="story-list">
      {stories.map((s) => (
        <li key={s.id}>
          <Link to={`/stories/${s.id}`}>{s.title}</Link>
          <span className="meta">{s.status_label} · {formatDate(s.created_at)}</span>
        </li>
      ))}
    </ul>
  );
}
