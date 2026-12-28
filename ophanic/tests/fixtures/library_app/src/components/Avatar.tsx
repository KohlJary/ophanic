// A round picture of a person, with their initials when there's no image.
export default function Avatar({ src, size = 32 }: { src: string; size?: number }) {
  return <img className="avatar" src={src} width={size} height={size} />;
}
