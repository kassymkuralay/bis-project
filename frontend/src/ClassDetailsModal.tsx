import { useEffect, useMemo, useRef, useState } from "react";
import { ApiError, api } from "./api";
import type { ClassReview, GymClass, Language, Membership, User } from "./types";
import type { messages } from "./i18n";
import { formatLocalizedDate } from "./dateFormat";

type Translations = typeof messages.en;

function localeFor(language: Language) {
  return language === "en" ? "en-US" : language === "ru" ? "ru-RU" : "kk-KZ";
}

export default function ClassDetailsModal(props: {
  gymClass: GymClass;
  language: Language;
  t: Translations;
  user: User | null;
  memberships: Membership[];
  booked: boolean;
  busy: boolean;
  loading: boolean;
  error: string;
  onRetry: () => void;
  onClose: () => void;
  onBook: (gymClass: GymClass, membershipId?: number) => void;
}) {
  const { gymClass, language, t } = props;
  const translationsRef = useRef(t);
  translationsRef.current = t;
  const [confirmingAction, setConfirmingAction] = useState<"book" | "cancel" | null>(null);
  const [reviews, setReviews] = useState<ClassReview[]>([]);
  const [reviewsLoading, setReviewsLoading] = useState(false);
  const [reviewsError, setReviewsError] = useState("");
  const start = new Date(gymClass.starts_at);
  const dateText = Number.isNaN(start.getTime())
    ? t.notAvailable
    : formatLocalizedDate(start, language, { dateStyle: "full" });
  const startText = Number.isNaN(start.getTime())
    ? t.notAvailable
    : formatLocalizedDate(start, language, { hour: "2-digit", minute: "2-digit" });
  const end = gymClass.ends_at ? new Date(gymClass.ends_at) : null;
  const endText = end && !Number.isNaN(end.getTime())
    ? formatLocalizedDate(end, language, { hour: "2-digit", minute: "2-digit" })
    : t.notAvailable;
  const duration = gymClass.duration_minutes > 0 ? `${gymClass.duration_minutes} ${t.minutes}` : t.notAvailable;
  const amount = gymClass.price == null ? null : Number(gymClass.price);
  const priceText = amount !== null && Number.isFinite(amount)
    ? new Intl.NumberFormat(localeFor(language), { style: "currency", currency: "KZT", maximumFractionDigits: 2 }).format(amount)
    : t.notAvailable;
  const canBook = !props.user || props.user.role === "member";
  const full = gymClass.remaining_capacity <= 0;
  const classStarted = Number.isFinite(start.getTime()) && start.getTime() <= Date.now();
  const classDay = Number.isFinite(start.getTime()) ? start.toISOString().slice(0, 10) : "";
  const eligibleMemberships = useMemo(() => {
    if (!classDay || !gymClass.branch_id) return [];
    return props.memberships.filter((membership) => {
      if (membership.status !== "active") return false;
      const currentPeriodCovers = Boolean(
        membership.start_date && membership.end_date &&
        membership.start_date <= classDay && membership.end_date >= classDay,
      ) && (membership.access_scope === "all_branches" || membership.branch_id === gymClass.branch_id);
      if (currentPeriodCovers) return true;
      const effectiveOn = membership.scheduled_effective_on;
      if (!effectiveOn || !membership.scheduled_plan_id || effectiveOn > classDay) return false;
      const effective = new Date(`${effectiveOn}T00:00:00Z`);
      effective.setUTCMonth(effective.getUTCMonth() + (membership.scheduled_duration_months ?? 0));
      const scheduledEnd = effective.toISOString().slice(0, 10);
      return scheduledEnd >= classDay && (
        membership.scheduled_access_scope === "all_branches" ||
        (membership.scheduled_access_scope === "single_branch" && membership.scheduled_branch_id === gymClass.branch_id)
      );
    });
  }, [classDay, gymClass.branch_id, props.memberships]);

  useEffect(() => { setConfirmingAction(null); }, [gymClass.id]);

  const [reviewsReload, setReviewsReload] = useState(0);

  useEffect(() => {
    let active = true;
    setReviewsLoading(true);
    setReviewsError("");
    api.classReviews(gymClass.id).then((items) => {
      if (active) setReviews(items);
    }).catch((reason) => {
      if (!active) return;
      setReviews([]);
      setReviewsError(reason instanceof ApiError && reason.message === "This feature is unavailable until its approved additive database migration is applied."
        ? t.featureMigrationRequired
        : translationsRef.current.errorGeneric);
    }).finally(() => {
      if (active) setReviewsLoading(false);
    });
    return () => { active = false; };
  }, [gymClass.id, reviewsReload]);

  useEffect(() => {
    const closeOnEscape = (event: KeyboardEvent) => {
      if (event.key === "Escape") props.onClose();
    };
    window.addEventListener("keydown", closeOnEscape);
    return () => window.removeEventListener("keydown", closeOnEscape);
  }, [props.onClose]);

  function continueBooking() {
    if (!props.booked && classStarted) return;
    if (props.booked) {
      if (confirmingAction === "cancel") props.onBook(gymClass);
      else setConfirmingAction("cancel");
      return;
    }
    const coveredMembership = eligibleMemberships[0];
    if (coveredMembership) {
      props.onBook(gymClass, coveredMembership.id);
      return;
    }
    const needsConfirmation = amount === 0;
    if (needsConfirmation && confirmingAction !== "book") {
      setConfirmingAction("book");
      return;
    }
    props.onBook(gymClass);
  }

  const priceKnown = amount !== null && Number.isFinite(amount);
  const selectedMembership = eligibleMemberships[0];

  return (
    <div className="class-details-backdrop" onMouseDown={(event) => { if (event.target === event.currentTarget) props.onClose(); }}>
      <section className="class-details-modal" role="dialog" aria-modal="true" aria-labelledby="class-details-title">
        <div className="class-details-heading">
          <div>
            <h2 id="class-details-title">{gymClass.title}</h2>
          </div>
          <button className="close-button" type="button" onClick={props.onClose} aria-label={t.close}>×</button>
        </div>
        {props.loading && <div className="class-details-loading" role="status" aria-live="polite">{t.loading}</div>}
        {props.error && <div className="message message-error" role="alert">{props.error}<button type="button" className="text-button" onClick={props.onRetry}>{t.retry}</button></div>}
        {props.booked ? <div className="class-booking-context is-confirmed" role="status">{t.statusBooked} · {t.alreadyBookedMessage}</div>
          : classStarted ? <div className="class-booking-context is-unavailable" role="status">{t.classAlreadyStarted}</div>
          : full ? <div className="class-booking-context is-unavailable" role="status">{t.full} · {t.classFullBookingUnavailable}</div>
            : selectedMembership ? <div className="class-booking-context is-covered" role="status">{t.membershipIncludedClass}: {selectedMembership.scheduled_effective_on && classDay >= selectedMembership.scheduled_effective_on ? selectedMembership.scheduled_plan_name : selectedMembership.plan_name}</div>
              : amount !== null && amount > 0 ? <div className="class-booking-context">{t.individualPayment}: <strong>{priceText}</strong></div>
                : amount === 0 ? <div className="class-booking-context">{t.freeClassUseBooking}</div>
                  : <div className="class-booking-context is-unavailable">{t.priceUnavailable}</div>}
        <dl className="class-details-grid">
          <div><dt>{t.className}</dt><dd>{gymClass.title || t.notAvailable}</dd></div>
          <div><dt>{t.filterByDate}</dt><dd>{dateText}</dd></div>
          <div><dt>{t.startTime}</dt><dd>{startText}</dd></div>
          <div><dt>{t.endTime}</dt><dd>{endText}</dd></div>
          <div><dt>{t.trainer}</dt><dd>{gymClass.trainer?.trim() || t.notAvailable}</dd></div>
          {gymClass.trainer_specialization?.trim() && <div><dt>{t.trainerSpecialization}</dt><dd>{gymClass.trainer_specialization}</dd></div>}
          {gymClass.branch_name?.trim() && <div><dt>{t.branch}</dt><dd>{gymClass.branch_name}{gymClass.branch_address ? ` · ${gymClass.branch_address}` : ""}</dd></div>}
          {(gymClass.exact_location || gymClass.location)?.trim() && <div><dt>{t.exactLocation}</dt><dd>{gymClass.exact_location || gymClass.location}</dd></div>}
          <div><dt>{t.duration}</dt><dd>{duration}</dd></div>
          <div><dt>{t.availableSeats}</dt><dd>{gymClass.remaining_capacity} / {gymClass.capacity}</dd></div>
          {gymClass.difficulty_level?.trim() && <div><dt>{t.classDifficulty}</dt><dd>{gymClass.difficulty_level}</dd></div>}
          <div><dt>{t.price}</dt><dd>{priceText}</dd></div>
          {gymClass.class_type?.trim() && <div><dt>{t.classType}</dt><dd>{gymClass.class_type}</dd></div>}
          {gymClass.description?.trim() && <div className="class-details-description"><dt>{t.description}</dt><dd>{gymClass.description}</dd></div>}
          {gymClass.what_to_bring?.trim() && <div className="class-details-description"><dt>{t.whatToBring}</dt><dd>{gymClass.what_to_bring}</dd></div>}
          {gymClass.class_rules?.trim() && <div className="class-details-description"><dt>{t.classRules}</dt><dd>{gymClass.class_rules}</dd></div>}
          {gymClass.cancellation_policy?.trim() && <div className="class-details-description"><dt>{t.cancellationPolicy}</dt><dd>{gymClass.cancellation_policy}</dd></div>}
        </dl>
        <section className="class-reviews-preview" aria-labelledby="class-reviews-title">
          <h3 id="class-reviews-title">{t.classReviews}</h3>
          {reviewsLoading ? <p role="status">{t.loading}</p>
            : reviewsError ? <div className="class-reviews-error" role="alert"><p>{reviewsError}</p><button className="text-button" type="button" onClick={() => setReviewsReload((value) => value + 1)}>{t.retry}</button></div>
              : reviews.length ? <div className="class-reviews-list">{reviews.map((review) => <article key={review.id}>
                <div><strong>{review.member_name || t.roleMember}</strong><span aria-label={`${review.rating} / 5`}>{"★".repeat(review.rating)}{"☆".repeat(5 - review.rating)}</span></div>
                {review.comment && <p>{review.comment}</p>}
              </article>)}</div>
                : <p className="class-reviews-note">{t.classReviewsEmpty}</p>}
        </section>
        <div className="class-details-actions">
          {canBook && <button
            type="button"
            className={`book-button ${props.booked ? "is-booked" : ""}`}
            onClick={continueBooking}
            disabled={props.loading || props.busy || (full && !props.booked) || (!props.booked && (!priceKnown || classStarted))}
          >{confirmingAction === "book" ? t.confirmBooking : confirmingAction === "cancel" ? t.confirmCancellation : props.booked ? t.cancel : classStarted ? t.classAlreadyStarted : !props.user ? t.signInToBook : selectedMembership || amount === 0 ? t.book : t.continueToPayment}<span aria-hidden="true">{props.booked ? "×" : "↗"}</span></button>}
          <button type="button" className="outline-button" onClick={props.onClose}>{t.close}</button>
        </div>
        {confirmingAction && <div className="class-action-confirmation" role="status">
          <p>{confirmingAction === "cancel" ? t.cancelBookingConfirm : t.confirmBookingPrompt}</p>
          <button type="button" className="text-button" onClick={() => setConfirmingAction(null)} disabled={props.busy}>{t.keepClass}</button>
        </div>}
      </section>
    </div>
  );
}
