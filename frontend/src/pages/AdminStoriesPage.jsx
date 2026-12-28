import { useState } from "react";
import { Link } from "react-router-dom";
import api, { errorText } from "../api";
import { formatDate } from "../utils";
import Pager from "../components/Pager";
import usePaged from "../usePaged";

export default function AdminStoriesPage() {
  const { data, setData, error: loadError, setPage, reload } = usePaged("/admin/stories/");
  const stories = data?.results ?? [];
  const [error, setError] = useState("");

  async function togglePublished(s) {
    try {
      const res = await api.patch(`/admin/stories/${s.id}/`, { is_published: !s.is_published });
      setData({ ...data, results: stories.map((x) => (x.id === s.id ? res.data : x)) });
      setError("");
    } catch (err) {
      setError(errorText(err));
    }
  }

  async function remove(s) {
    if (!window.confirm(`Delete "${s.title}"?`)) return;
    try {
      await api.delete(`/admin/stories/${s.id}/`);
      reload();
      setError("");
    } catch (err) {
      setError(errorText(err));
    }
  }

  return (
    <div>
      <h1>Stories</h1>
      {(error || loadError) && <p className="error">{error || loadError}</p>}
      <table>
        <thead>
          <tr><th>ID</th><th>Title</th><th>Author</th><th>Created</th><th>Status</th><th>Ratings</th><th></th></tr>
        </thead>
        <tbody>
          {stories.map((s) => (
            <tr key={s.id}>
              <td>{s.id}</td>
              <td><Link to={`/admin/stories/${s.id}`}>{s.title}</Link></td>
              <td>{s.author_username}</td>
              <td>{formatDate(s.created_at)}</td>
              <td>{{ public: "Published", in_review: "In review", rejected: "Rejected", hidden: "Unpublished" }[s.state]}</td>
              <td>{s.rating_count}</td>
              <td>
                {s.state === "in_review" ? (
                  <><Link to="/admin/reviews">Review</Link>{" "}</>
                ) : (
                  <>
                    <button onClick={() => togglePublished(s)}>{s.is_published ? "Unpublish" : "Publish"}</button>{" "}
                  </>
                )}
                <button onClick={() => remove(s)}>Delete</button>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      <Pager data={data} onPage={setPage} />
    </div>
  );
}