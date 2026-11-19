import { useEffect } from "react";
import type { GymClass, Language, User } from "./types";
import type { messages } from "./i18n";

type Translations = typeof messages.en;

function localeFor(language: Language) {
  return language === "en" ? "en-US" : language === "ru" ? "ru-RU" : "kk-KZ";
}

export default function ClassDetailsModal(props: {
  gymClass: GymClass;
  language: Language;
  t: Translations;
  user: User | null;
  booked: boolean;
  busy: boolean;
  loading: boolean;
  error: string;
  onClose: () => void;
  onBook: (gymClass: GymClass) => void;
}) {
  const { gymClass, language, t } = props;
  const start = new Date(gymClass.starts_at);
  const dateText = Number.isNaN(start.getTime())
    ? t.notAvailable
    : new Intl.DateTimeFormat(localeFor(language), { dateStyle: "full" }).format(start);
  const startText = Number.isNaN(start.getTime())
    ? t.notAvailable
    : new Intl.DateTimeFormat(localeFor(language), { hour: "2-digit", minute: "2-digit" }).format(start);
  const end = gymClass.ends_at ? new Date(gymClass.ends_at) : null;
  const endText = end && !Number.isNaN(end.getTime())
    ? new Intl.DateTimeFormat(localeFor(language), { hour: "2-digit", minute: "2-digit" }).format(end)
    : t.notAvailable;
  const amount = gymClass.price == null ? null : Number(gymClass.price);
  const priceText = amount !== null && Number.isFinite(amount)
    ? new Intl.NumberFormat(localeFor(language), { style: "currency", currency: "KZT", maximumFractionDigits: 2 }).format(amount)
    : t.notAvailable;
  const canBook = !props.user || props.user.role === "member";
  const full = gymClass.remaining_capacity <= 0;

  useEffect(() => {
    const closeOnEscape = (event: KeyboardEvent) => {
      if (event.key === "Escape") props.onClose();
    };
    window.addEventListener("keydown", closeOnEscape);
    return () => window.removeEventListener("keydown", closeOnEscape);
  }, [props.onClose]);

  return (
    <div className="class-details-backdrop" onMouseDown={(event) => { if (event.target === event.currentTarget) props.onClose(); }}>
      <section className="class-details-modal" role="dialog" aria-modal="true" aria-labelledby="class-details-title">
        <div className="class-details-heading">
          <div>
            <span className="section-kicker">{t.classIndex} / {String(gymClass.id).padStart(2, "0")}</span>
            <h2 id="class-details-title">{gymClass.title}</h2>
          </div>
          <button className="close-button" type="button" onClick={props.onClose} aria-label={t.close}>×</button>
        </div>
        {props.loading && <div className="class-details-loading" role="status" aria-live="polite">{t.loading}</div>}
        {props.error && <div className="message message-error" role="alert">{props.error}</div>}
        <dl className="class-details-grid">
          <div><dt>{t.className}</dt><dd>{gymClass.title || t.notAvailable}</dd></div>
          <div><dt>{t.filterByDate}</dt><dd>{dateText}</dd></div>
          <div><dt>{t.startTime}</dt><dd>{startText}</dd></div>
          <div><dt>{t.endTime}</dt><dd>{endText}</dd></div>
          <div><dt>{t.trainer}</dt><dd>{gymClass.trainer?.trim() || t.notAvailable}</dd></div>
          <div><dt>{t.availableSeats}</dt><dd>{gymClass.remaining_capacity} / {gymClass.capacity}</dd></div>
          <div><dt>{t.price}</dt><dd>{priceText}</dd></div>
          {gymClass.class_type?.trim() && <div><dt>{t.classType}</dt><dd>{gymClass.class_type}</dd></div>}
          {gymClass.description?.trim() && <div className="class-details-description"><dt>{t.description}</dt><dd>{gymClass.description}</dd></div>}
        </dl>
        <div className="class-details-actions">
          {canBook && <button
            type="button"
            className={`book-button ${props.booked ? "is-booked" : ""}`}
            onClick={() => props.onBook(gymClass)}
            disabled={props.loading || props.busy || (full && !props.booked)}
          >{props.booked ? t.cancel : props.user ? t.book : t.signInToBook}<span aria-hidden="true">{props.booked ? "×" : "↗"}</span></button>}
          <button type="button" className="outline-button" onClick={props.onClose}>{t.close}</button>
        </div>
      </section>
    </div>
  );
}
