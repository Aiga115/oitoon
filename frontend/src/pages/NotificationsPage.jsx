import { useEffect } from "react";
import { Link } from "react-router-dom";
import api from "../api";
import { formatDate } from "../utils";
import Pager from "../components/Pager";
import usePaged from "../usePaged";

export default function NotificationsPage() {
  const { data, error, setPage } = usePaged("/notifications/");

  // Mark all as read. The page on screen is not loaded again, so it keeps its "new" marks.
  useEffect(() => {
    if (data?.unread) {
      api.post("/notifications/").then(() => window.dispatchEvent(new Event("notifications-read"))).catch(() => {});
    }
  }, [data]);

  if (!data) return error ? <p className="error">{error}</p> : <p>Loading...</p>;
  const items = data.results;

  return (
    <div>
      <h1>Notifications</h1>
      {error && <p className="error">{error}</p>}
      {items.length === 0 && <p>No notifications yet.</p>}
      {items.map((n) => (
        <p key={n.id} className={n.is_read ? "notification" : "notification unread"}>
          <Link to={`/stories/${n.story}`}>{n.text}</Link> <span className="meta">{formatDate(n.created_at)}</span>
        </p>
      ))}
      <Pager data={data} onPage={setPage} />
    </div>
  );
}
