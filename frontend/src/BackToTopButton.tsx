import { useEffect, useState } from "react";
import type { Language } from "./types";

const labels: Record<Language, string> = { en: "Back to top", ru: "Наверх", kk: "Жоғарыға" };

export default function BackToTopButton(props: { language: Language }) {
  const [visible, setVisible] = useState(false);

  useEffect(() => {
    const update = () => setVisible(window.scrollY > 500);
    update();
    window.addEventListener("scroll", update, { passive: true });
    return () => window.removeEventListener("scroll", update);
  }, []);

  if (!visible) return null;
  return (
    <button
      className="back-to-top"
      type="button"
      aria-label={labels[props.language]}
      title={labels[props.language]}
      onClick={() => {
        const reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
        window.scrollTo({ top: 0, behavior: reduced ? "auto" : "smooth" });
      }}
    ><span aria-hidden="true">↑</span></button>
  );
}
