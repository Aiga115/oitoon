import { useCallback, useEffect, useState } from "react";
import api, { errorText } from "./api";

// One page of a long list. The server answers { count, page, pages, results }.
// data is null while the first page is loading. A change of the filters goes back to page 1.
export default function usePaged(url, filters = {}) {
  const key = url + "?" + new URLSearchParams(filters);
  const [wanted, setWanted] = useState({ key, page: 1 });
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  const [version, setVersion] = useState(0);
  const page = wanted.key === key ? wanted.page : 1;

  useEffect(() => {
    let latest = true; // a slow answer to an older request is ignored
    api
      .get(url, { params: { ...filters, page } })
      .then((res) => {
        if (!latest) return;
        setData(res.data);
        setError("");
      })
      .catch((err) => {
        if (!latest) return;
        // The last item of the last page was removed: show the page before it.
        if (err.response?.status === 404 && page > 1) setWanted({ key, page: page - 1 });
        else setError(errorText(err));
      });
    return () => { latest = false; };
  }, [key, page, version]); // key stands for url and filters

  const setPage = useCallback((next) => {
    setWanted({ key, page: next });
    setVersion((v) => v + 1);
  }, [key]);
  const reload = useCallback(() => setVersion((v) => v + 1), []);

  return { data, setData, error, setPage, reload };
}
