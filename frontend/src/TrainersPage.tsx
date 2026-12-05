import { useEffect, useMemo, useRef, useState } from "react";
import { api } from "./api";
import type { Branch, GymClass, Language, Trainer } from "./types";
import type { messages } from "./i18n";
import { formatLocalizedDate } from "./dateFormat";
import ActionIcon from "./ActionIcon";

type Translations = typeof messages.en;

function formatClassDate(value: string, language: Language) {
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? value : formatLocalizedDate(date, language, { weekday: "short", month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" });
}

function upcomingClassesForTrainer(classes: GymClass[], trainer: Trainer) {
  const now = Date.now();
  return classes.filter((item) =>
    (item.trainer_id === trainer.id || (!item.trainer_id && item.trainer.trim().toLocaleLowerCase() === trainer.full_name.trim().toLocaleLowerCase())) &&
    Date.parse(item.starts_at) >= now,
  );
}

export default function TrainersPage(props: {
  trainers: Trainer[];
  classes: GymClass[];
  classesLoading: boolean;
  branches: Branch[];
  loading: boolean;
  error: string;
  language: Language;
  t: Translations;
  onViewClass: (gymClass: GymClass) => void;
  onRetry: () => void;
  onBrowseTrainerClasses: (trainerId: number) => void;
  openTrainerRequest?: { id: number; sequence: number } | null;
  onTrainerRequestHandled?: () => void;
}) {
  const [search, setSearch] = useState("");
  const [selectedTrainerId, setSelectedTrainerId] = useState<number | null>(null);
  const [assignedBranchList, setAssignedBranchList] = useState<Branch[]>([]);
  const [branchListLoading, setBranchListLoading] = useState(false);
  const [branchListError, setBranchListError] = useState(false);
  const closeButtonRef = useRef<HTMLButtonElement>(null);
  const profileTriggerRef = useRef<HTMLButtonElement | null>(null);
  const filtered = useMemo(() => {
    const phrase = search.trim().toLocaleLowerCase();
    return props.trainers.filter((trainer) => !phrase || `${trainer.full_name} ${trainer.specialization} ${trainer.description ?? ""}`.toLocaleLowerCase().includes(phrase));
  }, [props.trainers, search]);
  const selected = props.trainers.find((trainer) => trainer.id === selectedTrainerId) ?? null;
  const selectedClasses = selected ? upcomingClassesForTrainer(props.classes, selected)
    .sort((first, second) => Date.parse(first.starts_at) - Date.parse(second.starts_at)) : [];
  const selectedBranchIds = new Set(selectedClasses.map((item) => item.branch_id).filter((id): id is number => id != null));
  const selectedBranches = props.branches.filter((branch) => selectedBranchIds.has(branch.id));

  useEffect(() => {
    const request = props.openTrainerRequest;
    if (!request || !props.trainers.some((trainer) => trainer.id === request.id)) return;
    setSelectedTrainerId(request.id);
    props.onTrainerRequestHandled?.();
  }, [props.openTrainerRequest?.sequence, props.trainers]);

  useEffect(() => {
    if (selectedTrainerId === null) return;
    let active = true;
    setBranchListLoading(true);
    setBranchListError(false);
    void api.trainerBranches(selectedTrainerId)
      .then((items) => { if (active) setAssignedBranchList(items); })
      .catch(() => { if (active) setBranchListError(true); })
      .finally(() => { if (active) setBranchListLoading(false); });
    return () => { active = false; };
  }, [selectedTrainerId]);

  useEffect(() => {
    if (selectedTrainerId === null) return;
    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    closeButtonRef.current?.focus();
    function handleDialogKeys(event: KeyboardEvent) {
      if (event.key === "Escape") {
        setSelectedTrainerId(null);
        return;
      }
      if (event.key !== "Tab") return;
      const dialog = document.getElementById("trainer-profile-dialog");
      const focusable = Array.from(dialog?.querySelectorAll<HTMLElement>("a[href], button:not(:disabled)") ?? []);
      if (!focusable.length) return;
      if (event.shiftKey && document.activeElement === focusable[0]) {
        event.preventDefault();
        focusable[focusable.length - 1].focus();
      } else if (!event.shiftKey && document.activeElement === focusable[focusable.length - 1]) {
        event.preventDefault();
        focusable[0].focus();
      }
    }
    window.addEventListener("keydown", handleDialogKeys);
    return () => {
      document.body.style.overflow = previousOverflow;
      window.removeEventListener("keydown", handleDialogKeys);
      profileTriggerRef.current?.focus();
    };
  }, [selectedTrainerId]);

  return (
    <section className="trainer-directory-page" aria-labelledby="trainer-directory-title">
      <div className="page-section-heading">
        <div>
          <div className="section-kicker">{props.t.trainers}</div>
          <h2 id="trainer-directory-title">{props.t.trainerDirectory}<span className="heading-period">.</span></h2>
          <p>{props.t.trainerDirectoryIntro}</p>
        </div>
      </div>

      <label className="search-box trainer-directory-search">
        <span className="search-icon" aria-hidden="true"><svg viewBox="0 0 20 20" fill="none"><circle cx="8.8" cy="8.8" r="5.9" /><path d="m13.2 13.2 4 4" /></svg></span>
        <input type="search" value={search} onChange={(event) => setSearch(event.target.value)} placeholder={props.t.searchTrainers} aria-label={props.t.searchTrainers} />
      </label>

      {props.error && <div className="message message-error" role="alert"><span aria-hidden="true">!</span>{props.error}<button className="text-button" type="button" onClick={props.onRetry}>{props.t.retry}</button></div>}
      {props.loading ? <div className="dashboard-empty" role="status" aria-live="polite">{props.t.loading}</div> : filtered.length === 0 ? (
        <div className="dashboard-empty"><strong>{search ? props.t.noTrainersMatch : props.t.trainerEmpty}</strong><span>{search ? props.t.noTrainersMatchHint : props.t.trainerEmptyHint}</span></div>
      ) : (
        <div className="trainer-directory-grid">
          {filtered.map((trainer) => {
            const trainerClasses = upcomingClassesForTrainer(props.classes, trainer);
            const classCount = trainerClasses.length;
            const branchNames = Array.from(new Set(trainerClasses.map((item) => item.branch_name?.trim() || props.branches.find((branch) => branch.id === item.branch_id)?.branch_name).filter((name): name is string => Boolean(name))));
            return <article className="profile-page-card trainer-directory-card" key={trainer.id}>
              <div className="trainer-directory-avatar" aria-hidden="true">{trainer.full_name.slice(0, 1).toUpperCase()}</div>
              <div className="trainer-directory-copy"><h3>{trainer.full_name}</h3><p>{trainer.specialization}</p><span>{trainer.experience} {props.t.experienceYears.toLowerCase()}</span><span>{props.t.branch}: {branchNames.length ? branchNames.join(", ") : props.t.notAvailable}</span></div>
              {trainer.description?.trim() && <p className="trainer-directory-description">{trainer.description}</p>}
              <div className="trainer-directory-card-footer"><span>{props.classesLoading ? props.t.loading : `${classCount} ${props.t.trainerClasses.toLowerCase()}`}</span><button className="outline-button" type="button" aria-haspopup="dialog" aria-expanded={selectedTrainerId === trainer.id} onClick={(event) => { profileTriggerRef.current = event.currentTarget; setAssignedBranchList([]); setBranchListError(false); setSelectedTrainerId((current) => current === trainer.id ? null : trainer.id); }}>{props.t.viewProfile}</button></div>
            </article>;
          })}
        </div>
      )}

      {selected && (
        <div className="trainer-profile-overlay">
          <button className="trainer-profile-backdrop" type="button" tabIndex={-1} aria-label={props.t.close} onClick={() => setSelectedTrainerId(null)} />
          <section className="profile-page-card trainer-profile-panel" id="trainer-profile-dialog" role="dialog" aria-modal="true" aria-labelledby="trainer-profile-title" tabIndex={-1}>
            <div className="trainer-profile-heading"><div><span className="section-kicker">{props.t.trainerProfile}</span><h3 id="trainer-profile-title">{selected.full_name}</h3></div><button ref={closeButtonRef} className="close-button" type="button" onClick={() => setSelectedTrainerId(null)} aria-label={props.t.close}>×</button></div>
            <dl className="checkout-facts"><div><dt>{props.t.specialization}</dt><dd>{selected.specialization}</dd></div><div><dt>{props.t.experienceYears}</dt><dd>{selected.experience}</dd></div><div><dt>{props.t.branch}</dt><dd>{branchListLoading ? props.t.loading : (assignedBranchList.length ? assignedBranchList : selectedBranches).map((branch) => branch.branch_name).join(", ") || props.t.notAvailable}</dd></div></dl>
            <section className="trainer-rating-summary" aria-label={props.t.trainerRating}>
              <strong>{props.t.trainerRating}</strong>
              {(selected.review_count ?? 0) > 0 && selected.average_rating != null
                ? <div><span className="class-rating-stars" aria-hidden="true" style={{ backgroundImage: `linear-gradient(90deg, #9b7732 ${Math.max(0, Math.min(100, selected.average_rating * 20))}%, #dfe2d9 ${Math.max(0, Math.min(100, selected.average_rating * 20))}%)` }}>★★★★★</span><b>{selected.average_rating.toFixed(1)} / 5</b><span>{props.t.totalReviews}: {selected.review_count}</span></div>
                : <p>{props.t.trainerNoRatings}</p>}
            </section>
            {branchListError && selectedBranches.length === 0 && <p className="message message-info" role="status">{props.t.networkError}</p>}
            {selected.description?.trim() && <p className="trainer-profile-description">{selected.description}</p>}
            <div className="trainer-profile-classes-heading"><h4>{props.t.trainerClasses}</h4><button className="text-button" type="button" onClick={() => props.onBrowseTrainerClasses(selected.id)}>{props.t.browseClasses}<ActionIcon name="open" /></button></div>
            <div className="trainer-profile-classes">{selectedClasses.length ? selectedClasses.map((item) => <article className="trainer-class-row" key={item.id}><div><strong>{item.title}</strong><span>{item.branch_name || item.location || props.t.notAvailable} · {item.remaining_capacity} {props.t.spaces}</span></div><time dateTime={item.starts_at}>{formatClassDate(item.starts_at, props.language)}</time><button className="text-button" type="button" onClick={() => props.onViewClass(item)}>{props.t.viewDetails}</button></article>) : <p className="class-reviews-note">{props.t.noTrainerClasses}</p>}</div>
          </section>
        </div>
      )}
    </section>
  );
}
