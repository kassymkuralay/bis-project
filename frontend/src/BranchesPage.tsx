import { useCallback, useEffect, useRef, useState } from "react";
import type { FormEvent } from "react";
import { api, ApiError } from "./api";
import type { Branch, GymClass, Language } from "./types";
import type { messages } from "./i18n";
import ActionIcon from "./ActionIcon";

type T = typeof messages.en;
type BranchDraft = Omit<Branch, "id" | "created_at">;
const empty: BranchDraft = { branch_name: "", description: "", address: "", city: "", phone: "", opening_hours: "", facilities: [], is_active: true };

export default function BranchesPage(props: {
  token: string;
  manager: boolean;
  language: Language;
  t: T;
  classes: GymClass[];
  classesLoading: boolean;
  onViewClasses: (branchId: number) => void;
  focusBranchId?: number | null;
  onBranchFocusHandled?: () => void;
}) {
  const translationsRef = useRef(props.t);
  translationsRef.current = props.t;
  const [items, setItems] = useState<Branch[]>([]);
  const [draft, setDraft] = useState<BranchDraft>(empty);
  const [editing, setEditing] = useState<number | null>(null);
  const [formOpen, setFormOpen] = useState(false);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [loadFailed, setLoadFailed] = useState(false);
  const [notice, setNotice] = useState("");
  const load = useCallback(async () => {
    setLoading(true);
    setError("");
    setLoadFailed(false);
    try {
      setItems(props.manager ? await api.managedBranches(props.token) : await api.branches());
      setError("");
      setLoadFailed(false);
    }
    catch {
      setError(translationsRef.current.branchesLoadFailed);
      setLoadFailed(true);
    }
    finally { setLoading(false); }
  }, [props.manager, props.token]);
  useEffect(() => { void load(); }, [load]);

  useEffect(() => {
    if (props.focusBranchId == null || loading) return;
    const target = document.getElementById(`branch-${props.focusBranchId}`);
    if (!target) return;
    target.scrollIntoView({ behavior: "smooth", block: "center" });
    target.focus({ preventScroll: true });
    props.onBranchFocusHandled?.();
  }, [props.focusBranchId, loading, items]);

  function edit(item?: Branch) {
    setEditing(item?.id ?? null);
    setDraft(item ? { branch_name: item.branch_name, description: item.description ?? "", address: item.address ?? "", city: item.city ?? "", phone: item.phone ?? "", opening_hours: item.opening_hours ?? "", facilities: item.facilities ?? [], is_active: item.is_active } : empty);
    setFormOpen(true); setError(""); setNotice("");
  }
  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); setBusy(true); setError(""); setNotice("");
    try {
      const value = { ...draft, branch_name: draft.branch_name.trim(), facilities: draft.facilities.map((x) => x.trim()).filter(Boolean) };
      if (editing === null) await api.createBranch(props.token, value);
      else await api.updateBranch(props.token, editing, value);
      setFormOpen(false); setEditing(null); setDraft(empty); setNotice(props.t.branchSaved); await load();
    } catch (reason) { setError(reason instanceof ApiError ? reason.message : props.t.networkError); }
    finally { setBusy(false); }
  }

  return <section className="expansion-page" aria-labelledby="branches-title">
    <div className="page-section-heading"><div><div className="section-kicker">{props.t.branches}</div><h2 id="branches-title">{props.t.branches}<span className="heading-period">.</span></h2><p>{props.t.branchesIntro}</p></div>
      {props.manager && !formOpen && <button className="outline-button" type="button" onClick={() => edit()}>+ {props.t.addBranch}</button>}
    </div>
    {error && <div className="message message-error" role="alert">{error}{loadFailed && <button type="button" className="text-button" onClick={() => void load()}>{props.t.retry}</button>}</div>}
    {notice && <div className="message message-success" role="status">{notice}</div>}
    {props.manager && formOpen && <form className="editor-form profile-page-card expansion-form" onSubmit={(event) => void save(event)}>
      <div className="editor-title-row"><h3>{editing === null ? props.t.addBranch : props.t.editBranch}</h3><button type="button" className="close-button" onClick={() => setFormOpen(false)} aria-label={props.t.close}>×</button></div>
      <div className="editor-grid">
        <label>{props.t.branchName}<input required minLength={2} maxLength={120} value={draft.branch_name} onChange={(event) => setDraft((current) => ({ ...current, branch_name: event.target.value }))} /></label>
        <label>{props.t.city}<input maxLength={120} value={draft.city ?? ""} onChange={(event) => setDraft((current) => ({ ...current, city: event.target.value }))} /></label>
        <label className="span-two">{props.t.branchAddress}<input maxLength={250} value={draft.address ?? ""} onChange={(event) => setDraft((current) => ({ ...current, address: event.target.value }))} /></label>
        <label>{props.t.phoneNumber}<input type="tel" maxLength={30} value={draft.phone ?? ""} onChange={(event) => setDraft((current) => ({ ...current, phone: event.target.value }))} /></label>
        <label>{props.t.openingHours}<input maxLength={2000} value={draft.opening_hours ?? ""} onChange={(event) => setDraft((current) => ({ ...current, opening_hours: event.target.value }))} /></label>
        <label className="span-two">{props.t.branchDescription}<textarea maxLength={3000} rows={3} value={draft.description ?? ""} onChange={(event) => setDraft((current) => ({ ...current, description: event.target.value }))} /></label>
        <label className="span-two">{props.t.facilities}<input maxLength={4000} value={draft.facilities.join(", ")} onChange={(event) => setDraft((current) => ({ ...current, facilities: event.target.value.split(",").slice(0, 40) }))} /></label>
        <label className="expansion-checkbox"><input type="checkbox" checked={draft.is_active} onChange={(event) => setDraft((current) => ({ ...current, is_active: event.target.checked }))} />{props.t.isActive}</label>
      </div>
      <div className="editor-actions"><button className="submit-button compact" disabled={busy}>{busy ? props.t.saving : props.t.saveBranch}</button><button className="text-button" type="button" onClick={() => setFormOpen(false)}>{props.t.discard}</button></div>
    </form>}
    {loading ? <div className="dashboard-empty" role="status">{props.t.loading}</div> : loadFailed ? null : items.length === 0 ? <div className="dashboard-empty"><strong>{props.t.noBranches}</strong></div> : <div className="expansion-card-grid">
      {items.map((item) => <article className="profile-page-card expansion-card" id={`branch-${item.id}`} tabIndex={-1} key={item.id}>
        <div className="expansion-card-heading"><div><span className="section-kicker">{props.t.branch}</span><h3>{item.branch_name}</h3></div>{props.manager && <button className="text-button" type="button" onClick={() => edit(item)}>{props.t.editBranch}</button>}</div>
        {item.description && <p>{item.description}</p>}
        <dl className="expansion-definition-grid">
          {item.address && <div><dt>{props.t.branchAddress}</dt><dd>{item.address}{item.city ? `, ${item.city}` : ""}</dd></div>}
          {item.phone && <div><dt>{props.t.phoneNumber}</dt><dd>{item.phone}</dd></div>}
          {item.opening_hours && <div><dt>{props.t.openingHours}</dt><dd>{item.opening_hours}</dd></div>}
          {item.facilities.length > 0 && <div><dt>{props.t.facilities}</dt><dd>{item.facilities.join(" · ")}</dd></div>}
        </dl>
        {!item.is_active && <span className="role-tag">{props.t.inactive}</span>}
        <div className="branch-card-actions">
          <span>{props.classesLoading ? props.t.loading : `${props.classes.filter((gymClass) => gymClass.branch_id === item.id && Date.parse(gymClass.starts_at) >= Date.now()).length} ${props.t.upcomingClasses.toLocaleLowerCase()}`}</span>
          <button className="outline-button" type="button" onClick={() => props.onViewClasses(item.id)}>{props.t.browseClasses}<ActionIcon name="open" /></button>
        </div>
      </article>)}
    </div>}
  </section>;
}
