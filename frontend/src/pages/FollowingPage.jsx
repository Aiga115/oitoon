import { useEffect, useState } from "react";
import api, { errorText } from "../api";
import Hero from "../components/Hero";
import StoryTile from "../components/StoryTile";

export default function FollowingPage() {
  const [stories, setStories] = useState(null);
  const [error, setError] = useState("");

  useEffect(() => {
    api.get("/feed/").then((res) => setStories(res.data)).catch((err) => setError(errorText(err)));
  }, []);

  if (stories === null) return error ? <p className="error">{error}</p> : <p>Loading...</p>;

  return (
    <div>
      <Hero title="Following" subtitle="New stories from the authors you follow" />
      {stories.length === 0 && <p>Nothing yet. Follow an author from their page.</p>}
      <div className="grid">
        {stories.map((s) => (
          <StoryTile key={s.id} story={s} />
        ))}
      </div>
    </div>
  );
}
