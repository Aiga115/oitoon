import AuthorCard from "../components/AuthorCard";
import StoryList from "../components/StoryList";
import Pager from "../components/Pager";
import usePaged from "../usePaged";

export default function FollowingPage() {
  const { data, error, setPage } = usePaged("/following/");

  if (!data) return error ? <p className="error">{error}</p> : <p>Loading...</p>;
  const authors = data.results;

  return (
    <div>
      <h1>Following</h1>
      {authors.length === 0 && <p>You follow nobody yet. Open an author's page and press Follow.</p>}
      {authors.map((author) => (
        <section className="followed" key={author.username}>
          <AuthorCard author={author}>
            <StoryList stories={author.stories} />
          </AuthorCard>
        </section>
      ))}
      <Pager data={data} onPage={setPage} />
    </div>
  );
}
