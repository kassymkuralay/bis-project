import { classArtworkPath, classCategory } from "./classTypeLabels";

export default function ClassArtwork(props: {
  classType?: string | null;
  title?: string;
  className?: string;
}) {
  const source = classArtworkPath(props.classType, props.title);
  const category = classCategory(`${props.classType ?? ""} ${props.title ?? ""}`);
  return (
    <div
      className={`class-artwork${category ? ` class-artwork-${category}` : " class-artwork-neutral"}${props.className ? ` ${props.className}` : ""}`}
      aria-hidden="true"
      data-category={category ?? undefined}
    >
      {source && <img src={source} alt="" width="1200" height="800" loading="lazy" decoding="async" />}
    </div>
  );
}
