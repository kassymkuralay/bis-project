import { useEffect, useRef, useState } from "react";
import { api } from "./api";
import { formatLocalizedDate } from "./dateFormat";
import type { messages } from "./i18n";
import type { CatalogSearchResults, GymClass, Language } from "./types";

type SearchTranslations = typeof messages.en;

export default function GlobalSearch(props: {
  language: Language;
  t: SearchTranslations;
  onSelectClass: (gymClass: GymClass) => void;
  onSelectTrainer: (trainerId: number) => void;
  onSelectBranch: (branchId: number) => void;
}) {
  const [query, setQuery] = useState("");
  const [results, setResults] = useState<CatalogSearchResults | null>(null);
  const [loading, setLoading] = useState(false);
  const [failed, setFailed] = useState(false);
  const [retryCount, setRetryCount] = useState(0);
  const [open, setOpen] = useState(false);
  const rootRef = useRef<HTMLDivElement>(null);
  const normalizedQuery = query.trim();

  useEffect(() => {
    if (normalizedQuery.length < 2) {
      setLoading(false);
      setFailed(false);
      setResults(null);
      return;
    }
    let active = true;
    const timer = window.setTimeout(() => {
      setLoading(true);
      setFailed(false);
      void api.search(normalizedQuery)
        .then((value) => { if (active) setResults(value); })
        .catch(() => { if (active) { setFailed(true); setResults(null); } })
        .finally(() => { if (active) setLoading(false); });
    }, 250);
    return () => {
      active = false;
      window.clearTimeout(timer);
    };
  }, [normalizedQuery, retryCount]);

  useEffect(() => {
    if (!open) return;
    function closeOutside(event: PointerEvent) {
      if (!rootRef.current?.contains(event.target as Node)) setOpen(false);
    }
    function closeOnEscape(event: KeyboardEvent) {
      if (event.key === "Escape") setOpen(false);
    }
    document.addEventListener("pointerdown", closeOutside);
    document.addEventListener("keydown", closeOnEscape);
    return () => {
      document.removeEventListener("pointerdown", closeOutside);
      document.removeEventListener("keydown", closeOnEscape);
    };
  }, [open]);

  function clearAndClose() {
    setQuery("");
    setResults(null);
    setOpen(false);
  }

  function resultButton(key: string, label: string, detail: string, action: () => void) {
    return <button key={key} className="catalog-search-result" type="button" aria-label={`${props.t.openSearchResult}: ${label}`} onClick={() => { clearAndClose(); action(); }}>
      <strong>{label}</strong>{detail && <span>{detail}</span>}
    </button>;
  }

  const resultCount = results
    ? results.classes.length + results.trainers.length + results.branches.length
    : 0;

  return <div className="catalog-search" ref={rootRef}>
    <label className="catalog-search-control">
      <svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round"><circle cx="10.8" cy="10.8" r="6.8" /><path d="m16 16 4.3 4.3" /></svg>
      <span className="sr-only">{props.t.catalogSearchPlaceholder}</span>
      <input
        type="search"
        value={query}
        placeholder={props.t.catalogSearchPlaceholder}
        maxLength={100}
        autoComplete="off"
        aria-label={props.t.catalogSearchPlaceholder}
        aria-expanded={open}
        aria-controls="catalog-search-results"
        onFocus={() => setOpen(true)}
        onChange={(event) => { setQuery(event.target.value); setOpen(true); }}
      />
    </label>
    {open && <div className="catalog-search-panel" id="catalog-search-results" role="region" aria-label={props.t.catalogSearchResults}>
      {normalizedQuery.length < 2 ? <p className="catalog-search-state">{props.t.catalogSearchPrompt}</p>
        : loading ? <p className="catalog-search-state" role="status" aria-live="polite">{props.t.catalogSearchLoading}</p>
          : failed ? <div className="catalog-search-state catalog-search-failure" role="alert"><span>{props.t.catalogSearchError}</span><button type="button" className="text-button" onClick={() => setRetryCount((count) => count + 1)}>{props.t.catalogSearchRetry}</button></div>
            : resultCount === 0 ? <p className="catalog-search-state" role="status">{props.t.catalogSearchEmpty}</p>
              : <>
                {results?.classes.length ? <section className="catalog-search-group" aria-label={props.t.catalogSearchClasses}>
                  <h3>{props.t.catalogSearchClasses}</h3>
                  {results.classes.map((item) => resultButton(
                    `class-${item.id}`,
                    item.title,
                    [item.trainer, item.branch_name, formatLocalizedDate(new Date(item.starts_at), props.language, { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" })].filter(Boolean).join(" · "),
                    () => props.onSelectClass(item),
                  ))}
                </section> : null}
                {results?.trainers.length ? <section className="catalog-search-group" aria-label={props.t.catalogSearchTrainers}>
                  <h3>{props.t.catalogSearchTrainers}</h3>
                  {results.trainers.map((item) => resultButton(`trainer-${item.id}`, item.full_name, item.specialization, () => props.onSelectTrainer(item.id)))}
                </section> : null}
                {results?.branches.length ? <section className="catalog-search-group" aria-label={props.t.catalogSearchBranches}>
                  <h3>{props.t.catalogSearchBranches}</h3>
                  {results.branches.map((item) => resultButton(`branch-${item.id}`, item.branch_name, [item.address, item.city].filter(Boolean).join(", "), () => props.onSelectBranch(item.id)))}
                </section> : null}
              </>}
    </div>}
  </div>;
}
