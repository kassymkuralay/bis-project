import { useEffect, useRef, useState } from "react";
import { ApiError, api } from "./api";
import type { Language, ReviewableClass } from "./types";
import type { messages } from "./i18n";
import "./reviews.css";
import { formatLocalizedDate } from "./dateFormat";
import ActionIcon from "./ActionIcon";

type Translations = typeof messages.en;

function reviewError(reason: unknown, t: Translations): string {
  if (!(reason instanceof ApiError)) return t.networkError;
  if (reason.message === "This feature is unavailable until its approved additive database migration is applied.") return t.featureMigrationRequired;
  if (reason.message === "A class can be reviewed after it has finished.") return t.reviewAfterClass;
  if (reason.message === "Only a confirmed booking can be reviewed.") return t.reviewConfirmedOnly;
  if (reason.message === "Only members who attended this class can leave a review.") return t.reviewAttendedOnly;
  return t.errorGeneric;
}

export default function ReviewsPage(props: { token: string; language: Language; t: Translations; onSaved?: () => void }) {
  const translationsRef = useRef(props.t);
  translationsRef.current = props.t;
  const [items, setItems] = useState<ReviewableClass[]>([]);
  const [ratings, setRatings] = useState<Record<number, number>>({});
  const [comments, setComments] = useState<Record<number, string>>({});
  const [loading, setLoading] = useState(true);
  const [busyId, setBusyId] = useState<number | null>(null);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  useEffect(() => {
    let active = true;
    setLoading(true); setError(""); setNotice(""); setItems([]);
    api.reviewableClasses(props.token).then((rows) => {
      if (!active) return;
      setItems(rows);
      setRatings(Object.fromEntries(rows.map((row) => [row.booking_id, row.review?.rating ?? 5])));
      setComments(Object.fromEntries(rows.map((row) => [row.booking_id, row.review?.comment ?? ""])));
    }).catch((reason) => {
      if (active) setError(reviewError(reason, translationsRef.current));
    }).finally(() => {
      if (active) setLoading(false);
    });
    return () => { active = false; };
  }, [props.token]);

  async function save(item: ReviewableClass) {
    if (busyId !== null) return;
    setBusyId(item.booking_id);
    setError("");
    setNotice("");
    try {
      const review = await api.saveClassReview(props.token, item.booking_id, ratings[item.booking_id] ?? 5, comments[item.booking_id] ?? "");
      setItems((current) => current.map((row) => row.booking_id === item.booking_id ? { ...row, review } : row));
      setNotice(props.t.reviewSaved);
      props.onSaved?.();
    } catch (reason) {
      setError(reviewError(reason, props.t));
    } finally {
      setBusyId(null);
    }
  }

  return <section className="reviews-page" aria-labelledby="reviews-page-title">
    <div className="page-section-heading"><div><div className="section-kicker">{props.t.classReviews}</div>
      <h2 id="reviews-page-title">{props.t.classReviews}<span className="heading-period">.</span></h2><p>{props.t.reviewsIntro}</p>
    </div></div>
    {error && <div className="message message-error" role="alert">{error}</div>}
    {notice && <div className="message message-success" role="status" aria-live="polite">{notice}</div>}
    {loading ? <div className="dashboard-empty" role="status">{props.t.loading}</div>
      : items.length === 0 ? <div className="dashboard-empty"><strong>{props.t.noReviewableClasses}</strong><span>{props.t.noReviewableClassesHint}</span></div>
        : <div className="reviewable-class-list">{items.map((item) => {
          const start = new Date(item.gym_class.starts_at);
          const date = formatLocalizedDate(start, props.language, { dateStyle: "medium" });
          return <article className="reviewable-class-card" key={item.booking_id}>
            <div className="reviewable-class-heading"><div><span>{date}</span><h3>{item.gym_class.title}</h3><small>{props.t.trainer}: {item.gym_class.trainer || props.t.notAvailable}</small></div>
              {item.review && <span className="review-rating" aria-label={`${item.review.rating} / 5`}>{"★".repeat(item.review.rating)}{"☆".repeat(5 - item.review.rating)}</span>}
            </div>
            <fieldset className="review-stars" disabled={busyId !== null}>
              <legend>{props.t.reviewRating}</legend>
              <div className="review-stars-options">
                {[1, 2, 3, 4, 5].map((rating) => <label key={rating} className="review-star-option">
                  <input type="radio" name={`rating-${item.booking_id}`} value={rating}
                    checked={(ratings[item.booking_id] ?? 5) === rating}
                    onChange={() => setRatings((current) => ({ ...current, [item.booking_id]: rating }))}
                    aria-label={`${rating} / 5`} />
                  <span aria-hidden="true" className={rating <= (ratings[item.booking_id] ?? 5) ? "is-selected" : ""}>★</span>
                </label>)}
                <output aria-live="polite">{ratings[item.booking_id] ?? 5} / 5</output>
              </div>
            </fieldset>
            <label>{props.t.reviewComment}<textarea maxLength={2000} rows={3} value={comments[item.booking_id] ?? ""} onChange={(event) => setComments((current) => ({ ...current, [item.booking_id]: event.target.value }))} disabled={busyId !== null} /></label>
            <button className="outline-button" type="button" onClick={() => void save(item)} disabled={busyId !== null}>{busyId === item.booking_id ? props.t.saving : item.review ? props.t.reviewUpdate : props.t.reviewSubmit}<ActionIcon name="open" /></button>
          </article>;
        })}</div>}
  </section>;
}
