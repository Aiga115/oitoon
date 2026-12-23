export function ratingText(story) {
  return story.average_rating
    ? `★ ${story.average_rating} (${story.rating_count} ratings)`
    : "No ratings yet";
}

export function formatDate(iso) {
  return new Date(iso).toLocaleDateString();
}

// A date without a time, such as "2027-01-05", kept on the same day in every time zone.
export function formatDay(day) {
  return new Date(`${day}T00:00:00`).toLocaleDateString();
}

export function storyFormData({ title, cover, removeCover = false, chapters, ...extra }) {
  const data = new FormData();
  data.append("title", title);
  data.append("chapters", JSON.stringify(chapters.map(({ title, content }) => ({ title, content }))));
  if (cover) data.append("cover", cover);             // a new file was chosen
  else if (removeCover) data.append("cover", "");     // an empty value tells the backend to remove it
  Object.entries(extra).forEach(([key, value]) => {
    if (value === undefined) return;
    if (Array.isArray(value)) value.forEach((v) => data.append(key, v));   // repeated key: genres
    else data.append(key, value);
  });
  return data;
}