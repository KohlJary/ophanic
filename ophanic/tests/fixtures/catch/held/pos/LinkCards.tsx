interface Preview { url: string; title: string; image?: string; site: string }

export function LinkCards({ previews }: { previews: Preview[] }) {
  return (
    <div className="link-cards">
      {previews.map((p) => (
        <a key={p.url} href={p.url} target="_blank" rel="noreferrer">
          {p.image && <img src={p.image} alt="" />}
          <span>{p.site}</span>
          <span>{p.title}</span>
        </a>
      ))}
    </div>
  );
}
