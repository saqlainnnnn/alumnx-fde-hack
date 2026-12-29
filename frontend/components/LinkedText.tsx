// The capture group makes split() keep the links, so every second part is a link.
const LINKS = /(https?:\/\/[^\s<>"]*[^\s<>".,;:!?)\]])/;

/** Plain text with its web addresses made clickable. */
export default function LinkedText({ text }: { text: string }) {
  return text.split(LINKS).map((part, index) => {
    const isLink = index % 2 === 1;
    if (!isLink) return part;
    return (
      <a
        key={index}
        href={part}
        target="_blank"
        rel="noopener noreferrer"
        className="text-action underline"
      >
        {part}
      </a>
    );
  });
}
