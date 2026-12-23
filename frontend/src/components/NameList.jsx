import { useEffect, useState } from "react";
import api, { errorText } from "../api";

// A list of names an administrator can add to, rename and delete: genres and languages.
export default function NameList({ title, one, url, onChange }) {
  const [items, setItems] = useState([]);
  const [names, setNames] = useState({}); // id -> the new name being typed
  const [newName, setNewName] = useState("");
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");

  const load = () => api.get(url).then((res) => {
    setItems(res.data);
    setNames({});
  });

  useEffect(() => {
    load().catch((err) => setError(errorText(err)));
  }, [url]);

  async function run(action, done) {
    setMessage("");
    setError("");
    try {
      await action();
      await load();
      setMessage(done);
      onChange();
    } catch (err) {
      setError(errorText(err));
    }
  }

  const add = (e) => {
    e.preventDefault();
    run(async () => {
      await api.post(url, { name: newName });
      setNewName("");
    }, `Added the ${one}.`);
  };

  const remove = (item) => {
    if (!window.confirm(`Delete the ${one} ${item.name}?`)) return;
    run(() => api.delete(`${url}${item.id}/`), `Deleted the ${one}.`);
  };

  return (
    <>
      <h2>{title}</h2>
      {error && <p className="error">{error}</p>}
      {message && <p>{message}</p>}
      <table>
        <tbody>
          {items.map((item) => (
            <tr key={item.id}>
              <td>
                <input aria-label={`Name of ${item.name}`} maxLength="30" value={names[item.id] ?? item.name}
                  onChange={(e) => setNames({ ...names, [item.id]: e.target.value })} />
              </td>
              <td>{item.story_count} {item.story_count === 1 ? "story" : "stories"}</td>
              <td>
                <button disabled={!names[item.id] || names[item.id] === item.name}
                  onClick={() => run(() => api.patch(`${url}${item.id}/`, { name: names[item.id] }), `Renamed the ${one}.`)}>
                  Rename
                </button>{" "}
                <button className="secondary" onClick={() => remove(item)}>Delete</button>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      <form onSubmit={add}>
        <input placeholder={`New ${one}`} maxLength="30" value={newName}
          onChange={(e) => setNewName(e.target.value)} required />
        <button type="submit">Add {one}</button>
      </form>
    </>
  );
}
