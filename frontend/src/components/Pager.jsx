// The Previous and Next buttons under a long list. Hidden when there is only one page.
export default function Pager({ data, onPage }) {
  if (!data || data.pages < 2) return null;
  return (
    <nav className="pager" aria-label="Pages">
      <button className="secondary" disabled={data.page === 1} onClick={() => onPage(data.page - 1)}>
        Previous
      </button>
      <span>Page {data.page} of {data.pages}</span>
      <button className="secondary" disabled={data.page === data.pages} onClick={() => onPage(data.page + 1)}>
        Next
      </button>
    </nav>
  );
}
