import type { Source } from "./api";
import Icon from "./Icon";

export default function Sources({ items }: { items: Source[] }) {
  if (items.length === 0) return null;
  return (
    <section className="sources" aria-label="근거 문서">
      <h3>근거 문서 {items.length}곳</h3>
      <ul>
        {items.map((s) => (
          <li key={`${s.source}#${s.chunk}`}>
            <details>
              <summary>
                <Icon name="file" />
                <span>{s.source}</span>
                <small>#{s.chunk + 1}</small>
              </summary>
              <blockquote>{s.text}</blockquote>
            </details>
          </li>
        ))}
      </ul>
    </section>
  );
}
