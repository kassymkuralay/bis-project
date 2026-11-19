import type { Language, GymClass, Trainer } from "./types";
import type { messages } from "./i18n";

type Translations = typeof messages.en;

interface ClassesPageProps {
  classes: GymClass[];
  language: Language;
  t: Translations;
  search: string;
  trainers: Trainer[];
  trainersLoading: boolean;
  dateFilter: string;
  trainerFilter: string;
  classTypes: string[];
  typeFilter: string;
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
  onSortChange: (value: "asc" | "desc") => void;
  onClearFilters: () => void;
  onClearError: () => void;
  onClearNotice: () => void;
  onBook: (gymClass: GymClass) => void;
  onViewDetails: (gymClass: GymClass) => void;
  onEdit: (gymClass: GymClass) => void;
  onDelete: (classId: number) => void;
}

function dateLocale(language: Language): string {
  return language === "en" ? "en-US" : language === "ru" ? "ru-RU" : "kk-KZ";
}

export default function ClassesPage(props: ClassesPageProps) {
  const { t } = props;
  const managementMode = props.managementMode ?? false;
  const hasActiveFilters = Boolean(props.search.trim() || props.dateFilter || props.trainerFilter || props.typeFilter || props.sortOrder !== "asc");
  return (
    <section className="classes-page" id="schedule" aria-labelledby="classes-title">
      <div className="page-section-heading">
        <div>
          <div className="section-kicker"><span>01</span> / {t.studio}</div>
          <h2 id="classes-title">{t.schedule}<span className="heading-period">.</span></h2>
          <p>{t.scheduleNote}</p>
        </div>
        <div className="schedule-date">
          <span className="date-dot" />
          <span>{new Intl.DateTimeFormat(dateLocale(props.language), { weekday: "long", month: "short", day: "numeric" }).format(new Date())}</span>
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
        <span className="classes-count">{props.classes.length} {t.classes.toLowerCase()}</span>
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
            {props.classTypes.map((classType) => <option key={classType} value={classType}>{classType}</option>)}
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
            disabled={props.trainersLoading}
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
        </div>
      )}
      {props.notice && (
        <div className="message message-success" role="status" aria-live="polite" aria-atomic="true">
          <span aria-hidden="true">✓</span>{props.notice}
          <button type="button" onClick={props.onClearNotice} aria-label={t.dismissMessage}>×</button>
        </div>
      )}

      {props.loading ? (
        <div className="empty-state" role="status"><span className="loading-dot" />{t.loading}</div>
      ) : props.classes.length === 0 ? (
        <div className="empty-state">
          <span className="empty-symbol" aria-hidden="true">✳</span>
          <strong>{hasActiveFilters ? t.noClassesMatchFilters : t.noClasses}</strong>
          <span>{hasActiveFilters ? t.noClassesMatchFiltersHint : t.noClassesHint}</span>
          {hasActiveFilters && <button className="clear-class-filters empty-clear-filters" type="button" onClick={props.onClearFilters}>{t.clearFilters}</button>}
        </div>
      ) : (
        <div className="class-list">
          {props.classes.map((gymClass, index) => (
            <ClassCard
              key={gymClass.id}
              gymClass={gymClass}
              language={props.language}
              t={t}
              booked={props.bookedClassIds.has(gymClass.id)}
              loggedIn={props.loggedIn}
              manager={props.manager}
              managementMode={managementMode}
              busy={props.busy}
              index={index}
              onBook={() => props.onBook(gymClass)}
              onDetails={() => props.onViewDetails(gymClass)}
              onEdit={() => props.onEdit(gymClass)}
              onDelete={() => props.onDelete(gymClass.id)}
            />
          ))}
        </div>
      )}
      <div className="schedule-foot"><span className="foot-dash" /> {t.footer} <span className="foot-dash" /></div>
    </section>
  );
}

function ClassCard(props: {
  gymClass: GymClass;
  language: Language;
  t: Translations;
  booked: boolean;
  loggedIn: boolean;
  manager: boolean;
  managementMode: boolean;
  busy: boolean;
  index: number;
  onBook: () => void;
  onDetails: () => void;
  onEdit: () => void;
  onDelete: () => void;
}) {
  const { gymClass, language, t } = props;
  const start = new Date(gymClass.starts_at);
  const locale = dateLocale(language);
  const day = new Intl.DateTimeFormat(locale, { day: "2-digit" }).format(start);
  const month = new Intl.DateTimeFormat(locale, { month: "short" }).format(start).replace(".", "").toUpperCase();
  const time = new Intl.DateTimeFormat(locale, { hour: "2-digit", minute: "2-digit" }).format(start);
  const dateLabel = new Intl.DateTimeFormat(locale, { weekday: "long", month: "long", day: "numeric", year: "numeric" }).format(start);
  const full = gymClass.remaining_capacity <= 0;
  const statusLabel = props.booked ? t.statusBooked : full ? t.full : t.available;
  const statusClass = props.booked ? "is-booked" : full ? "is-full" : "is-available";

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
      <div className="class-info">
        <div className="class-index">{t.classIndex} / {String(props.index + 1).padStart(2, "0")}</div>
        <div className="class-title-row">
          <h3>{gymClass.title}</h3>
          <span className={`class-status ${statusClass}`}>{statusLabel}</span>
        </div>
        {gymClass.class_type && <span className="class-type-tag">{gymClass.class_type}</span>}
        {gymClass.description?.trim() && <p>{gymClass.description}</p>}
        <div className="class-meta">
          <span className="class-trainer-meta"><span className="trainer-avatar">{gymClass.trainer.slice(0, 1).toUpperCase()}</span><span><small>{t.trainer}</small>{gymClass.trainer || t.notAvailable}</span></span><i />
          {gymClass.location?.trim() && <><span className="class-meta-item"><small>{t.location}</small>{gymClass.location}</span><i /></>}
          <span className="class-meta-item"><small>{t.duration}</small>{gymClass.duration_minutes} {t.minutes}</span>
        </div>
        <div className={`availability ${full ? "unavailable" : ""}`}>
          <span className="availability-dot" />{gymClass.remaining_capacity} {t.spaces}
        </div>
      </div>
      <div className="class-action">
        <button className="class-details-button" type="button" onClick={props.onDetails}>{t.viewDetails}<span aria-hidden="true">↗</span></button>
        {!props.managementMode && (
          <button
            className={`book-button ${props.booked ? "is-booked" : ""}`}
            onClick={props.onBook}
            disabled={props.busy || (full && !props.booked)}
          >
            {props.booked ? t.cancel : props.loggedIn ? t.book : t.signInToBook}
            <span aria-hidden="true">{props.booked ? "×" : "↗"}</span>
          </button>
        )}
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
