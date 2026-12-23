import { useEffect, useState } from "react";
import api, { errorText } from "../api";
import AuthorCard from "../components/AuthorCard";
import StoryList from "../components/StoryList";

const SHOWN = 3; // newest stories under each author

export default function FollowingPage() {
  const [authors, setAuthors] = useState(null);
  const [error, setError] = useState("");

  useEffect(() => {
    api.get("/following/").then((res) => setAuthors(res.data)).catch((err) => setError(errorText(err)));
  }, []);

  if (authors === null) return error ? <p className="error">{error}</p> : <p>Loading...</p>;

  return (
    <div>
      <h1>Following</h1>
      {authors.length === 0 && <p>You follow nobody yet. Open an author's page and press Follow.</p>}
      {authors.map((author) => (
        <section className="followed" key={author.username}>
          <AuthorCard author={author}>
            <StoryList stories={author.stories.slice(0, SHOWN)} />
          </AuthorCard>
        </section>
      ))}
    </div>
  );
}
