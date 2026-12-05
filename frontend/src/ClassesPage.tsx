import type { Branch, Language, GymClass, Trainer } from "./types";
import type { messages } from "./i18n";
import { formatLocalizedDate } from "./dateFormat";
import ClassArtwork from "./ClassArtwork";
import { localizedClassType } from "./classTypeLabels";
import ActionIcon from "./ActionIcon";
import { formatClassCount, localizedDifficulty } from "./classLabels";

type Translations = typeof messages.en;

function numberLocale(language: Language): string {
  return language === "en" ? "en-US" : language === "ru" ? "ru-RU" : "kk-KZ";
}

interface ClassesPageProps {
  classes: GymClass[];
  language: Language;
  t: Translations;
  search: string;
  trainers: Trainer[];
  branches: Branch[];
  branchFilter: string;
  onBranchFilterChange: (value: string) => void;
  trainersLoading: boolean;
  dateFilter: string;
  trainerFilter: string;
  classTypes: string[];
  typeFilter: string;
  difficulties: string[];
  difficultyFilter: string;
  sortOrder: "asc" | "desc";
  loading: boolean;
  busy: boolean;
  loggedIn: boolean;
  manager: boolean;
  managementMode?: boolean;
  bookedClassIds: Set<number>;
  error: string;
  notice: string;
  onSearchChange: (value: string) => void;
  onDateFilterChange: (value: string) => void;
  onTrainerFilterChange: (value: string) => void;
  onTypeFilterChange: (value: string) => void;
  onDifficultyFilterChange: (value: string) => void;
  onSortChange: (value: "asc" | "desc") => void;
  onClearFilters: () => void;
  onClearError: () => void;
  onRetry: () => void;
  onClearNotice: () => void;
  onViewDetails: (gymClass: GymClass) => void;
  onEdit: (gymClass: GymClass) => void;
  onDelete: (classId: number) => void;
}

export default function ClassesPage(props: ClassesPageProps) {
  const { t } = props;
  const managementMode = props.managementMode ?? false;
  const hasActiveFilters = Boolean(props.search.trim() || props.dateFilter || props.trainerFilter || props.typeFilter || props.difficultyFilter || props.branchFilter || props.sortOrder !== "asc");
  return (
    <section className="classes-page" id="schedule" aria-labelledby="classes-title">
      <div className="page-section-heading">
        <div>
          <div className="section-kicker">{t.studio}</div>
          <h2 id="classes-title">{t.schedule}<span className="heading-period">.</span></h2>
          <p>{t.scheduleNote}</p>
        </div>
        <div className="schedule-date">
          <span className="date-dot" />
          <span>{formatLocalizedDate(new Date(), props.language, { weekday: "long", month: "short", day: "numeric" })}</span>
        </div>
      </div>

      <div className="schedule-controls classes-controls">
        <label className="search-box">
          <span className="search-icon" aria-hidden="true">
            <svg viewBox="0 0 20 20" fill="none"><circle cx="8.8" cy="8.8" r="5.9" /><path d="m13.2 13.2 4 4" /></svg>
          </span>
          <input
            type="search"
            value={props.search}
            onChange={(event) => props.onSearchChange(event.target.value)}
            placeholder={t.searchPlaceholder}
            aria-label={t.searchPlaceholder}
          />
          <span className="search-shortcut" aria-hidden="true">⌕</span>
        </label>
        <span className="classes-count">{formatClassCount(props.classes.length, props.language, t)}</span>
      </div>

      <div className="class-filter-row" role="group" aria-label={t.classFilters}>
        <label className="class-filter-control">
          <span>{t.filterByDate}</span>
          <input
            type="date"
            value={props.dateFilter}
            onChange={(event) => props.onDateFilterChange(event.target.value)}
          />
        </label>
        {props.classTypes.length > 0 && <label className="class-filter-control">
          <span>{t.classType}</span>
          <select value={props.typeFilter} onChange={(event) => props.onTypeFilterChange(event.target.value)}>
            <option value="">{t.allClassTypes}</option>
            {props.classTypes.map((classType) => <option key={classType} value={classType}>{localizedClassType(classType, props.language)}</option>)}
          </select>
        </label>}
        {props.difficulties.length > 0 && <label className="class-filter-control">
          <span>{t.classDifficulty}</span>
          <select value={props.difficultyFilter} onChange={(event) => props.onDifficultyFilterChange(event.target.value)}>
            <option value="">{t.allDifficulties}</option>
            {props.difficulties.map((difficulty) => <option key={difficulty} value={difficulty}>{localizedDifficulty(difficulty, t)}</option>)}
          </select>
        </label>}
        {props.branches.length > 0 && <label className="class-filter-control">
          <span>{t.branchFilter}</span>
          <select value={props.branchFilter} onChange={(event) => props.onBranchFilterChange(event.target.value)}>
            <option value="">{t.allBranches}</option>
            {props.branches.filter((branch) => branch.is_active).map((branch) => <option key={branch.id} value={String(branch.id)}>{branch.branch_name}</option>)}
          </select>
        </label>}
        <label className="class-filter-control">
          <span>{t.sortByTime}</span>
          <select value={props.sortOrder} onChange={(event) => props.onSortChange(event.target.value as "asc" | "desc")}>
            <option value="asc">{t.sortAscending}</option>
            <option value="desc">{t.sortDescending}</option>
          </select>
        </label>
        <label className="class-filter-control">
          <span>{t.filterByTrainer}</span>
          <select
            value={props.trainerFilter}
            onChange={(event) => props.onTrainerFilterChange(event.target.value)}
            disabled={props.trainersLoading && props.trainers.length === 0}
            aria-busy={props.trainersLoading}
          >
            <option value="">{props.trainersLoading ? t.trainerLoading : t.allTrainers}</option>
            {props.trainers.map((trainer) => (
              <option value={String(trainer.id)} key={trainer.id}>{trainer.full_name}</option>
            ))}
          </select>
        </label>
        <button
          className="clear-class-filters"
          type="button"
          onClick={props.onClearFilters}
          disabled={!hasActiveFilters}
        >{t.clearFilters}</button>
      </div>

      {props.error && (
        <div className="message message-error" role="alert" aria-atomic="true">
          <span aria-hidden="true">!</span>{props.error}
          <button type="button" onClick={props.onClearError} aria-label={t.dismissMessage}>×</button>
          <button type="button" className="text-button" onClick={props.onRetry}>{t.retry}</button>
        </div>
      )}
      {props.notice && (
        <div className="message message-success" role="status" aria-live="polite" aria-atomic="true">
          <ActionIcon name="check" />{props.notice}
          <button type="button" onClick={props.onClearNotice} aria-label={t.dismissMessage}>×</button>
        </div>
      )}

      {props.loading ? (
        <div className="class-skeleton-list" role="status" aria-label={t.loading} aria-busy="true">
          {[0, 1, 2].map((item) => <div className="class-skeleton-row" key={item} aria-hidden="true">
            <span className="skeleton-block class-skeleton-date" />
            <span className="class-skeleton-copy"><i className="skeleton-block" /><i className="skeleton-block" /><i className="skeleton-block" /></span>
            <span className="skeleton-block class-skeleton-action" />
          </div>)}
        </div>
      ) : props.classes.length === 0 ? (
        <div className="empty-state">
          <strong>{hasActiveFilters ? t.noClassesMatchFilters : t.noClasses}</strong>
          <span>{hasActiveFilters ? t.noClassesMatchFiltersHint : t.noClassesHint}</span>
          {hasActiveFilters && <button className="clear-class-filters empty-clear-filters" type="button" onClick={props.onClearFilters}>{t.clearFilters}</button>}
        </div>
      ) : (
        <div className="class-list">
          {props.classes.map((gymClass) => (
            <ClassCard
              key={gymClass.id}
              gymClass={gymClass}
              language={props.language}
              t={t}
              booked={props.bookedClassIds.has(gymClass.id)}
              manager={props.manager}
              managementMode={managementMode}
              busy={props.busy}
              onDetails={() => props.onViewDetails(gymClass)}
              onEdit={() => props.onEdit(gymClass)}
              onDelete={() => props.onDelete(gymClass.id)}
            />
          ))}
        </div>
      )}
    </section>
  );
}

function ClassCard(props: {
  gymClass: GymClass;
  language: Language;
  t: Translations;
  booked: boolean;
  manager: boolean;
  managementMode: boolean;
  busy: boolean;
  onDetails: () => void;
  onEdit: () => void;
  onDelete: () => void;
}) {
  const { gymClass, language, t } = props;
  const start = new Date(gymClass.starts_at);
  const day = formatLocalizedDate(start, language, { day: "2-digit" });
  const month = formatLocalizedDate(start, language, { month: "short" }).replace(".", "").toUpperCase();
  const time = formatLocalizedDate(start, language, { hour: "2-digit", minute: "2-digit" });
  const dateLabel = formatLocalizedDate(start, language, { weekday: "long", month: "long", day: "numeric", year: "numeric" });
  const full = gymClass.remaining_capacity <= 0;
  const classStarted = Number.isFinite(start.getTime()) && start.getTime() <= Date.now();
  const statusLabel = props.booked ? t.statusBooked : classStarted ? t.classAlreadyStarted : full ? t.full : t.available;
  const statusClass = props.booked ? "is-booked" : classStarted ? "is-ended" : full ? "is-full" : "is-available";
  const price = gymClass.price == null || !Number.isFinite(Number(gymClass.price))
    ? t.notAvailable
    : new Intl.NumberFormat(numberLocale(language), { style: "currency", currency: "KZT", maximumFractionDigits: 0 }).format(Number(gymClass.price));

  return (
    <article
      className="class-card class-card-clickable"
      role="group"
      tabIndex={0}
      aria-label={`${gymClass.title}. ${t.viewDetails}`}
      onClick={(event) => {
        if ((event.target as HTMLElement).closest("button, a, input, select, textarea")) return;
        props.onDetails();
      }}
      onKeyDown={(event) => {
        if ((event.key === "Enter" || event.key === " ") && event.target === event.currentTarget) {
          event.preventDefault();
          props.onDetails();
        }
      }}
    >
      <div className="class-date" aria-label={`${dateLabel}, ${time}`}><span>{month}</span><strong>{day}</strong><small><time dateTime={gymClass.starts_at}>{time}</time></small></div>
      <ClassArtwork className="class-card-artwork" classType={gymClass.class_type} title={gymClass.title} />
      <div className="class-info">
        <div className="class-title-row">
          <h3>{gymClass.title}</h3>
          <span className={`class-status ${statusClass}`}>{statusLabel}</span>
        </div>
        {gymClass.class_type && <span className="class-type-tag">{localizedClassType(gymClass.class_type, language)}</span>}
        {(gymClass.review_count ?? 0) > 0 && gymClass.average_rating != null && <div className="class-card-rating" aria-label={`${t.averageRating}: ${gymClass.average_rating.toFixed(1)} / 5, ${t.totalReviews}: ${gymClass.review_count}`}>
          <span className="class-rating-stars" aria-hidden="true" style={{ backgroundImage: `linear-gradient(90deg, #9b7732 ${Math.max(0, Math.min(100, gymClass.average_rating * 20))}%, #dfe2d9 ${Math.max(0, Math.min(100, gymClass.average_rating * 20))}%)` }}>★★★★★</span>
          <strong>{gymClass.average_rating.toFixed(1)}</strong><span>· {gymClass.review_count} {t.totalReviews.toLowerCase()}</span>
        </div>}
        {gymClass.description?.trim() && <p>{gymClass.description}</p>}
        <div className="class-meta">
          <span className="class-trainer-meta"><span className="trainer-avatar">{gymClass.trainer.slice(0, 1).toUpperCase()}</span><span><small>{t.trainer}</small>{gymClass.trainer || t.notAvailable}</span></span><i />
          {gymClass.branch_name && <><span className="class-meta-item"><small>{t.branch}</small>{gymClass.branch_name}</span><i /></>}
          {(gymClass.exact_location || gymClass.location)?.trim() && <><span className="class-meta-item"><small>{t.location}</small>{gymClass.exact_location || gymClass.location}</span><i /></>}
          {gymClass.difficulty_level?.trim() && <><span className="class-meta-item"><small>{t.classDifficulty}</small>{localizedDifficulty(gymClass.difficulty_level, t)}</span><i /></>}
          <span className="class-meta-item"><small>{t.duration}</small>{gymClass.duration_minutes} {t.minutes}</span>
          <span className="class-meta-item class-price-meta"><small>{t.price}</small>{price}</span>
        </div>
        {!classStarted && <div className={`availability ${full ? "unavailable" : ""}`}>
          <span className="availability-dot" />{gymClass.remaining_capacity} {t.spaces}
        </div>}
      </div>
      <div className="class-action">
        <button className="class-details-button" type="button" onClick={props.onDetails}>{t.viewDetails}<ActionIcon name="open" /></button>
        {props.manager && (
          <div className="class-admin-actions">
            <button type="button" onClick={props.onEdit}>{t.editClass}</button>
            <button type="button" onClick={props.onDelete}>{t.delete}</button>
          </div>
        )}
      </div>
    </article>
  );
}
