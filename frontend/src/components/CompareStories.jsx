import { useEffect, useState } from "react";
import api, { errorText } from "../api";
import { formatDate } from "../utils";

function Side({ label, story }) {
  return (
    <div className="side">
      <h4>{label}: {story.title}</h4>
      <p className="meta">{story.author}, written {formatDate(story.created_at)}</p>
      {story.paragraphs.map((pieces, i) => (
        <p key={i}>{pieces.map(([text, same], j) => (same ? <mark key={j}>{text}</mark> : text))}</p>
      ))}
    </div>
  );
}

// The held story next to the earlier one, with the passages they share marked.
export default function CompareStories({ storyId }) {
  const [data, setData] = useState(null);
  const [error, setError] = useState("");

  useEffect(() => {
    api.get(`/admin/stories/${storyId}/compare/`)
      .then((res) => setData(res.data))
      .catch((err) => setError(errorText(err)));
  }, [storyId]);

  if (error) return <p className="error">{error}</p>;
  if (!data) return <p>Loading…</p>;
  return (
    <>
      <p><strong>{data.percent}% alike now.</strong> <mark>Marked text</mark> is in both stories.</p>
      <div className="compare">
        <Side label="Held story" story={data.story} />
        <Side label="Earlier story" story={data.source} />
      </div>
    </>
  );
}
