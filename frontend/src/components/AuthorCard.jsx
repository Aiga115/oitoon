import { Link } from "react-router-dom";

// Avatar, names, description and numbers of one author. "children" holds buttons.
export default function AuthorCard({ author, children }) {
  const name = author.nickname || author.username;
  return (
    <div className="author-card">
      {author.avatar ? (
        <img className="avatar" src={author.avatar} alt="" />
      ) : (
        <svg className="avatar avatar-placeholder" viewBox="0 0 64 64" fill="currentColor" aria-hidden="true">
          <circle cx="32" cy="24" r="12" />
          <path d="M10 60c0-14 10-22 22-22s22 8 22 22z" />
        </svg>
      )}
      <div>
        <h2><Link to={`/authors/${author.username}`}>{name}</Link></h2>
        <p className="meta">
          @{author.username} · {author.followers} {author.followers === 1 ? "follower" : "followers"} ·{" "}
          {author.stories.length} {author.stories.length === 1 ? "story" : "stories"}
        </p>
        {author.bio && <p className="bio">{author.bio}</p>}
        {children}
      </div>
    </div>
  );
}
