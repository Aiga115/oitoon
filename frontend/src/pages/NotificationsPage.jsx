import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import api, { errorText } from "../api";
import { formatDate } from "../utils";

export default function NotificationsPage() {
  const [items, setItems] = useState(null);
  const [error, setError] = useState("");

  useEffect(() => {
    api
      .get("/notifications/")
      .then((res) => {
        setItems(res.data.items); // keeps the "new" marks on screen
        if (res.data.unread) {
          return api.post("/notifications/").then(() => window.dispatchEvent(new Event("notifications-read")));
        }
      })
      .catch((err) => setError(errorText(err)));
  }, []);

  if (items === null) return error ? <p className="error">{error}</p> : <p>Loading...</p>;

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
    </div>
  );
}
