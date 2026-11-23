import { useEffect, useRef, useState } from "react";
import { api, ApiError } from "./api";
import type { Branch } from "./types";
import type { messages } from "./i18n";

type T = typeof messages.en;

export default function TrainerBranchesControl(props: { trainerId: number; branches: Branch[]; token: string; t: T }) {
  const translationsRef = useRef(props.t);
  translationsRef.current = props.t;
  const [selected, setSelected] = useState<number[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  useEffect(() => {
    let active = true;
    api.trainerBranches(props.trainerId).then((items) => {
      if (active) setSelected(items.map((item) => item.id));
    }).catch((reason) => {
      if (active) setError(reason instanceof ApiError ? reason.message : translationsRef.current.networkError);
    });
    return () => { active = false; };
  }, [props.trainerId]);
  async function save() {
    setBusy(true); setError(""); setNotice("");
    try { const updated = await api.assignTrainerBranches(props.token, props.trainerId, selected); setSelected(updated.map((item) => item.id)); setNotice(props.t.trainerAssignmentsSaved); }
    catch (reason) { setError(reason instanceof ApiError ? reason.message : props.t.networkError); }
    finally { setBusy(false); }
  }
  return <div className="trainer-branch-assignments">
    <strong>{props.t.trainerBranches}</strong>
    {props.branches.length === 0 ? <p>{props.t.branchSetupRequired}</p> : <div className="trainer-branch-options">
      {props.branches.filter((branch) => branch.is_active).map((branch) => <label key={branch.id}><input type="checkbox" checked={selected.includes(branch.id)} onChange={(event) => setSelected((items) => event.target.checked ? [...items, branch.id] : items.filter((id) => id !== branch.id))} disabled={busy} />{branch.branch_name}</label>)}
      <button className="text-button" type="button" onClick={() => void save()} disabled={busy}>{busy ? props.t.saving : props.t.saveAssignments}</button>
    </div>}
    {error && <span className="inline-feedback error" role="alert">{error}</span>}{notice && <span className="inline-feedback success" role="status">{notice}</span>}
  </div>;
}
