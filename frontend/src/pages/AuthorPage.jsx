import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import api, { errorText } from "../api";
import { useAuth } from "../AuthContext";
import { formatDate } from "../utils";
import AuthorCard from "../components/AuthorCard";
import StoryList from "../components/StoryList";
import Pager from "../components/Pager";

export default function AuthorPage() {
  const { username } = useParams();
  const [author, setAuthor] = useState(null);
  const [error, setError] = useState("");
  const [followError, setFollowError] = useState("");
  const { user, can } = useAuth();
  const [at, setAt] = useState({ username, page: 1 }); // which page of the stories
  const page = at.username === username ? at.page : 1;

  useEffect(() => {
    api
      .get(`/authors/${username}/`, { params: { page } })
      .then((res) => setAuthor(res.data))
      .catch(() => setError("Author not found."));
  }, [username, user, page]);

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
      <AuthorCard author={author}>
        <p className="meta">Member since {formatDate(author.date_joined)}</p>
        {user === author.username && <Link className="button" to="/profile">Edit profile</Link>}
        {can("author.follow") && user !== author.username && (
          <button className={author.following ? "secondary" : ""} onClick={toggleFollow}>
            {author.following ? "Unfollow" : "Follow"}
          </button>
        )}
        {followError && <p className="error">{followError}</p>}
      </AuthorCard>
      <h2>Stories</h2>
      {author.stories.count === 0 && <p>No stories yet.</p>}
      <StoryList stories={author.stories.results} />
      <Pager data={author.stories} onPage={(next) => setAt({ username, page: next })} />
    </div>
  );
}
