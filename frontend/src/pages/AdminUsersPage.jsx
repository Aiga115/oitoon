import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import api, { errorText } from "../api";
import { useAuth } from "../AuthContext";
import { formatDate } from "../utils";
import Pager from "../components/Pager";
import usePaged from "../usePaged";

export default function AdminUsersPage() {
  const { admin, can } = useAuth();
  const { data, setData, error: loadError, setPage, reload } = usePaged("/admin/users/");
  const users = data?.results ?? [];
  const [error, setError] = useState("");
  const [roles, setRoles] = useState([]);

  useEffect(() => {
    if (can("role.manage")) api.get("/admin/roles/").then((res) => setRoles(res.data)).catch(() => {});
  }, [can("role.manage")]);

  async function changeRole(u, id) {
    try {
      const res = await api.put(`/admin/users/${u.id}/role/`, { role: id });
      setData({ ...data, results: users.map((x) => (x.id === u.id ? res.data : x)) });
      setError("");
    } catch (err) {
      setError(errorText(err));
    }
  }

  async function remove(u) {
    if (!window.confirm(`Delete ${u.username} and all their stories and ratings?`)) return;
    try {
      await api.delete(`/admin/users/${u.id}/`);
      reload();
      setError("");
    } catch (err) {
      setError(errorText(err));
    }
  }

  return (
    <div>
      <h1>Users</h1>
      {(error || loadError) && <p className="error">{error || loadError}</p>}
      <table>
        <thead>
          <tr><th>ID</th><th>Username</th><th>Role</th><th>Staff</th><th>Superuser</th><th>Joined</th><th>Stories</th><th>Ratings</th><th></th></tr>
        </thead>
        <tbody>
          {users.map((u) => (
            <tr key={u.id}>
              <td>{u.id}</td>
              <td><Link to={`/admin/users/${u.id}`}>{u.username}</Link></td>
              <td>
                {roles.length > 0 && !u.is_superuser && u.username !== admin ? (
                  <select aria-label={`Role of ${u.username}`}
                    value={roles.find((r) => r.name === u.role)?.id ?? ""}
                    onChange={(e) => changeRole(u, e.target.value)}>
                    {roles.map((r) => <option key={r.id} value={r.id}>{r.name}</option>)}
                  </select>
                ) : u.role}
              </td>
              <td>{u.is_staff ? "Yes" : "No"}</td>
              <td>{u.is_superuser ? "Yes" : "No"}</td>
              <td>{formatDate(u.date_joined)}</td>
              <td>{u.story_count}</td>
              <td>{u.rating_count}</td>
              <td>
                {/* The backend refuses these two cases anyway; the button is hidden for clarity. */}
                {!u.is_superuser && u.username !== admin && <button onClick={() => remove(u)}>Delete</button>}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      <Pager data={data} onPage={setPage} />
    </div>
  );
}