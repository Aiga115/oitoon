import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import api, { errorText } from "../api";
import { useAuth } from "../AuthContext";

export default function ProfilePage() {
  const { user } = useAuth();
  const [profile, setProfile] = useState(null);
  const [file, setFile] = useState(null);
  const [remove, setRemove] = useState(false);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");

  useEffect(() => {
    api.get("/profile/").then((res) => setProfile(res.data)).catch((err) => setError(errorText(err)));
  }, []);

  async function save(event) {
    event.preventDefault();
    const data = new FormData();
    data.append("nickname", profile.nickname);
    data.append("bio", profile.bio);
    if (file) data.append("avatar", file);
    else if (remove) data.append("avatar", "");
    try {
      const res = await api.put("/profile/", data);
      setProfile(res.data);
      setFile(null);
      setRemove(false);
      setError("");
      setMessage("Saved.");
    } catch (err) {
      setMessage("");
      setError(errorText(err));
    }
  }

  if (!profile) return error ? <p className="error">{error}</p> : <p>Loading...</p>;

  const change = (field) => (e) => setProfile({ ...profile, [field]: e.target.value });

  return (
    <form className="profile-form" onSubmit={save}>
      <h1>Edit profile</h1>
      <label>Nickname
        <input maxLength="30" value={profile.nickname} onChange={change("nickname")} />
      </label>
      <label>About you
        <textarea rows="4" maxLength="300" value={profile.bio} onChange={change("bio")} />
      </label>
      <label>Avatar (JPEG, PNG or WEBP, at most 2 MB)
        <input type="file" accept="image/jpeg,image/png,image/webp"
          onChange={(e) => setFile(e.target.files[0] ?? null)} />
      </label>
      {profile.avatar && !file && (
        <p>
          <img className="avatar" src={profile.avatar} alt="Your avatar" />{" "}
          <label><input type="checkbox" checked={remove} onChange={(e) => setRemove(e.target.checked)} /> Remove it</label>
        </p>
      )}
      <button>Save</button> <Link to={`/authors/${user}`}>View my page</Link>
      {message && <p>{message}</p>}
      {error && <p className="error">{error}</p>}
    </form>
  );
}
