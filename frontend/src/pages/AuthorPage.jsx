import { useEffect, useState } from "react";
import { useParams } from "react-router-dom";
import api, { errorText } from "../api";
import { useAuth } from "../AuthContext";
import { formatDate } from "../utils";
import Hero from "../components/Hero";
import StoryTile from "../components/StoryTile";

export default function AuthorPage() {
  const { username } = useParams();
  const [author, setAuthor] = useState(null);
  const [error, setError] = useState("");
  const [followError, setFollowError] = useState("");
  const { user } = useAuth();

  useEffect(() => {
    api
      .get(`/authors/${username}/`)
      .then((res) => setAuthor(res.data))
      .catch(() => setError("Author not found."));
  }, [username, user]);

  async function toggleFollow() {
    const address = `/authors/${username}/follow/`;
    try {
      const res = author.following ? await api.delete(address) : await api.put(address);
      setAuthor({ ...author, ...res.data });
      setFollowError("");
    } catch (err) {
      setFollowError(errorText(err));
    }
  }

  if (!author)
    return error ? <p className="error">{error}</p> : <p>Loading...</p>;

  return (
    <div>
      <Hero
        title={author.username}
        subtitle={`Member since ${formatDate(author.date_joined)} · ${author.stories.length} stories · ${author.followers} followers`}
      />
      {user && user !== author.username && (
        <p>
          <button className={author.following ? "secondary" : ""} onClick={toggleFollow}>
            {author.following ? "Unfollow" : "Follow"}
          </button>
        </p>
      )}
      {followError && <p className="error">{followError}</p>}
      <div className="grid">
        {author.stories.map((s) => (
          <StoryTile key={s.id} story={s} />
        ))}
      </div>
    </div>
  );
}
