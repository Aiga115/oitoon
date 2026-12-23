import { useEffect, useState } from "react";
import api from "./api";

export default function useLanguages() {
  const [languages, setLanguages] = useState([]);
  useEffect(() => {
    api.get("/languages/").then((res) => setLanguages(res.data)).catch(() => {});
  }, []);
  return languages;
}
