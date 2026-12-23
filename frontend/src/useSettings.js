import { useEffect, useState } from "react";
import api from "./api";

// The admin's limits. The defaults are shown until the server answers; the server checks anyway.
export default function useSettings() {
  const [settings, setSettings] = useState({
    "recommend.min_ratings": 3, "upload.max_image_mb": 2, "comment.max_length": 2000,
  });
  useEffect(() => {
    api.get("/settings/").then((res) => setSettings(res.data)).catch(() => {});
  }, []);
  return settings;
}
