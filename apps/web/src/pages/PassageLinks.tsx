export default function PassageLinks({urls}: {urls?: string[]}) {
  if (!urls?.length) return null;
  return <ul aria-label="本段原文链接">{urls.map(url =>
    <li key={url}><a href={url} target="_blank" rel="noreferrer">{url}</a></li>
  )}</ul>;
}
