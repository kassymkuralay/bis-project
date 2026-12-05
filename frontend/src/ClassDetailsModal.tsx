import { useEffect, useMemo, useRef, useState } from "react";
import { ApiError, api } from "./api";
import type { ClassReview, GymClass, GuestPassValidation, Language, Membership, User } from "./types";
import type { messages } from "./i18n";
import { formatLocalizedDate } from "./dateFormat";
import { almatyDateKey } from "./dateFormat";
import { canCancelBooking } from "./bookingRules";
import { membershipCoversClassDate } from "./membershipDates";
import ClassArtwork from "./ClassArtwork";
import { localizedClassType } from "./classTypeLabels";
import ActionIcon from "./ActionIcon";
import { localizedDifficulty } from "./classLabels";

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
  token: string | null;
  loading: boolean;
  error: string;
  onRetry: () => void;
  onClose: () => void;
  onBook: (gymClass: GymClass, membershipId?: number, guestPassCode?: string) => void;
}) {
  const { gymClass, language, t } = props;
  const translationsRef = useRef(t);
  translationsRef.current = t;
  const [confirmingAction, setConfirmingAction] = useState<"book" | "cancel" | null>(null);
  const [guestPassCode, setGuestPassCode] = useState("");
  const [guestPassValidation, setGuestPassValidation] = useState<GuestPassValidation | null>(null);
  const [guestPassLoading, setGuestPassLoading] = useState(false);
  const [guestPassError, setGuestPassError] = useState("");
  const guestPassRequestRef = useRef(0);
  const guestPassClassIdRef = useRef(gymClass.id);
  guestPassClassIdRef.current = gymClass.id;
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
  const [bookingClock, setBookingClock] = useState(Date.now);
  const startTimestamp = start.getTime();
  useEffect(() => {
    if (!Number.isFinite(startTimestamp) || startTimestamp <= Date.now()) {
      setBookingClock(Date.now());
      return;
    }
    const timer = window.setTimeout(() => setBookingClock(Date.now()), Math.max(1, startTimestamp - Date.now() + 1));
    return () => window.clearTimeout(timer);
  }, [startTimestamp]);
  const classStarted = Number.isFinite(startTimestamp) && startTimestamp <= bookingClock;
  const canCancel = canCancelBooking(gymClass.starts_at, bookingClock);
  const classDay = Number.isFinite(start.getTime()) ? almatyDateKey(start) : "";
  const eligibleMemberships = useMemo(() => {
    if (!classDay || !gymClass.branch_id) return [];
    return props.memberships.filter((membership) =>
      membershipCoversClassDate(membership, classDay, gymClass.branch_id!),
    );
  }, [classDay, gymClass.branch_id, props.memberships]);

  useEffect(() => { setConfirmingAction(null); }, [gymClass.id]);
  useEffect(() => {
    guestPassRequestRef.current += 1;
    setGuestPassCode("");
    setGuestPassValidation(null);
    setGuestPassError("");
    setGuestPassLoading(false);
  }, [gymClass.id, props.booked]);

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
    if (guestPassValidation && guestPassCode.trim()) {
      props.onBook(gymClass, undefined, guestPassCode.trim());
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

  async function applyGuestPass() {
    if (!props.token || props.user?.role !== "member") return;
    const classId = gymClass.id;
    const requestId = ++guestPassRequestRef.current;
    setGuestPassLoading(true);
    setGuestPassError("");
    setConfirmingAction(null);
    try {
      const result = await api.validateGuestPass(props.token, classId, guestPassCode.trim());
      if (requestId !== guestPassRequestRef.current || guestPassClassIdRef.current !== classId) return;
      setGuestPassValidation(result);
    } catch (reason) {
      if (requestId !== guestPassRequestRef.current || guestPassClassIdRef.current !== classId) return;
      setGuestPassValidation(null);
      const message = reason instanceof ApiError ? reason.message : "";
      setGuestPassError(message.includes("invalid") ? t.guestPassInvalid
        : message.includes("already been used") ? t.guestPassAlreadyUsed
          : message.includes("expired") ? t.guestPassExpired
            : message.includes("own guest pass") ? t.guestPassSelfRedeem
              : message.includes("already booked") ? t.guestPassAlreadyBooked
                : message.includes("full") ? t.full
                  : message.includes("started") ? t.classAlreadyStarted
                    : message.includes("migration") ? t.featureMigrationRequired
                      : t.errorGeneric);
    } finally {
      if (requestId === guestPassRequestRef.current && guestPassClassIdRef.current === classId) {
        setGuestPassLoading(false);
      }
    }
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
        <ClassArtwork className="class-details-artwork" classType={gymClass.class_type} title={gymClass.title} />
        {props.loading && <div className="class-details-loading" role="status" aria-live="polite">{t.loading}</div>}
        {props.error && <div className="message message-error" role="alert">{props.error}<button type="button" className="text-button" onClick={props.onRetry}>{t.retry}</button></div>}
      {props.booked ? <div className="class-booking-context is-confirmed" role="status">{t.statusBooked} · {t.alreadyBookedMessage}</div>
          : classStarted ? <div className="class-booking-context is-unavailable" role="status">{t.classAlreadyStarted}</div>
          : full ? <div className="class-booking-context is-unavailable" role="status">{t.full} · {t.classFullBookingUnavailable}</div>
              : guestPassValidation ? <div className="class-booking-context is-covered" role="status">{t.guestPassApplied} · {t.guestPassFinalPrice}: {new Intl.NumberFormat(localeFor(language), { style: "currency", currency: "KZT", maximumFractionDigits: 2 }).format(0)}</div>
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
          {gymClass.difficulty_level?.trim() && <div><dt>{t.classDifficulty}</dt><dd>{localizedDifficulty(gymClass.difficulty_level, t)}</dd></div>}
          <div><dt>{t.price}</dt><dd>{priceText}</dd></div>
          {gymClass.class_type?.trim() && <div><dt>{t.classType}</dt><dd>{localizedClassType(gymClass.class_type, language)}</dd></div>}
          {gymClass.description?.trim() && <div className="class-details-description"><dt>{t.description}</dt><dd>{gymClass.description}</dd></div>}
          {gymClass.what_to_bring?.trim() && <div className="class-details-description"><dt>{t.whatToBring}</dt><dd>{gymClass.what_to_bring}</dd></div>}
          {gymClass.class_rules?.trim() && <div className="class-details-description"><dt>{t.classRules}</dt><dd>{gymClass.class_rules}</dd></div>}
          {gymClass.cancellation_policy?.trim() && <div className="class-details-description"><dt>{t.cancellationPolicy}</dt><dd>{gymClass.cancellation_policy}</dd></div>}
        </dl>
        {canBook && !props.booked && props.user?.role === "member" && !classStarted && !full && (
          <section className="guest-pass-booking" aria-label={t.guestPassBookingOption}>
            <h3>{t.guestPassBookingOption}</h3>
            <p>{t.guestPassZeroPriceNotice}</p>
            <div className="guest-pass-booking-controls">
              <label htmlFor="class-guest-pass-code">{t.guestPassCode}
                <input
                  id="class-guest-pass-code"
                  autoComplete="off"
                  maxLength={64}
                  value={guestPassCode}
                  disabled={guestPassLoading || props.busy}
                  onChange={(event) => {
                    setGuestPassCode(event.target.value);
                    setGuestPassValidation(null);
                    setGuestPassError("");
                  }}
                />
              </label>
              <button className="outline-button" type="button" onClick={() => void applyGuestPass()} disabled={!guestPassCode.trim() || guestPassLoading || props.busy}>
                {guestPassLoading ? t.loading : t.guestPassApply}
              </button>
            </div>
            {guestPassError && <p className="message message-error" role="alert">{guestPassError}</p>}
            {guestPassValidation && <div className="guest-pass-price-summary" role="status" aria-live="polite">
              <span>{t.guestPassOriginalPrice}: {new Intl.NumberFormat(localeFor(language), { style: "currency", currency: "KZT", maximumFractionDigits: 2 }).format(Number(guestPassValidation.original_price))}</span>
              <strong>{t.guestPassFinalPrice}: {new Intl.NumberFormat(localeFor(language), { style: "currency", currency: "KZT", maximumFractionDigits: 2 }).format(0)}</strong>
            </div>}
          </section>
        )}
        <section className="class-reviews-preview" aria-labelledby="class-reviews-title">
          <h3 id="class-reviews-title">{t.classReviews}</h3>
          {(gymClass.review_count ?? 0) > 0 && gymClass.average_rating != null && <div className="class-rating-summary">
            <span className="class-rating-stars" aria-label={`${t.averageRating}: ${gymClass.average_rating.toFixed(1)} / 5`} style={{ backgroundImage: `linear-gradient(90deg, #9b7732 ${Math.max(0, Math.min(100, gymClass.average_rating * 20))}%, #dfe2d9 ${Math.max(0, Math.min(100, gymClass.average_rating * 20))}%)` }}>★★★★★</span>
            <strong>{gymClass.average_rating.toFixed(1)} / 5</strong>
            <span>{t.totalReviews}: {gymClass.review_count}</span>
          </div>}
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
            disabled={props.loading || props.busy || (full && !props.booked) || (props.booked && !canCancel) || (!props.booked && (!priceKnown || classStarted))}
          >{confirmingAction === "book" ? t.confirmBooking : confirmingAction === "cancel" ? t.confirmCancellation : guestPassValidation ? t.guestPassConfirmBooking : props.booked && !canCancel ? t.cancellationUnavailableAfterStart : props.booked ? t.cancel : classStarted ? t.classAlreadyStarted : !props.user ? t.signInToBook : selectedMembership || amount === 0 ? t.book : t.continueToPayment}{props.booked ? <span aria-hidden="true">×</span> : <ActionIcon name="open" />}</button>}
          {props.booked && !canCancel && <p className="class-booking-context is-unavailable" role="status">{t.cancellationUnavailableAfterStart}</p>}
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
