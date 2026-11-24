import { useCallback, useEffect, useRef, useState } from "react";
import type { FormEvent } from "react";
import { api, ApiError } from "./api";
import type { Branch, Language, Membership, MembershipPlan, MembershipScope, PaymentChoice, SavedPaymentMethod, User } from "./types";
import type { messages } from "./i18n";
import { isVisaPaymentMethod, savedPaymentMethodLabel } from "./paymentMethodLabels";
import { paymentErrorMessage } from "./paymentErrors";

type T = typeof messages.en;
type PlanDraft = { plan_name: string; description: string; price: number; duration_months: number; access_scope: MembershipScope; is_active: boolean };
const blankPlan: PlanDraft = { plan_name: "", description: "", price: 0, duration_months: 1, access_scope: "single_branch", is_active: true };
const locale = (language: Language) => language === "en" ? "en-US" : language === "ru" ? "ru-RU" : "kk-KZ";
const money = (value: string | number, language: Language) => new Intl.NumberFormat(locale(language), { style: "currency", currency: "KZT", maximumFractionDigits: 0 }).format(Number(value));

export default function MembershipsPage(props: { token: string; user: User | null; manager: boolean; language: Language; t: T; onManagePaymentMethods?: () => void; onPurchaseCompleted?: () => Promise<void> }) {
  const translationsRef = useRef(props.t);
  translationsRef.current = props.t;
  const [plans, setPlans] = useState<MembershipPlan[]>([]);
  const [memberships, setMemberships] = useState<Membership[]>([]);
  const [paymentMethods, setPaymentMethods] = useState<SavedPaymentMethod[]>([]);
  const [paymentMethodChoice, setPaymentMethodChoice] = useState<PaymentChoice | "">("apple_pay");
  const [branches, setBranches] = useState<Branch[]>([]);
  const [branchChoice, setBranchChoice] = useState<Record<number, number | "">>({});
  const [draft, setDraft] = useState<PlanDraft>(blankPlan);
  const [editing, setEditing] = useState<number | null>(null);
  const [formOpen, setFormOpen] = useState(false);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const load = useCallback(async () => {
    setLoading(true);
    try {
      const results = await Promise.allSettled([
        props.manager ? api.managedMembershipPlans(props.token) : api.membershipPlans(),
        props.manager ? api.managedBranches(props.token) : api.branches(),
        props.user?.role === "member" ? api.myMemberships(props.token) : props.manager ? api.adminMemberships(props.token) : Promise.resolve([]),
        props.user?.role === "member" ? api.paymentMethods(props.token) : Promise.resolve([]),
      ]);
      const failures = results.filter((result): result is PromiseRejectedResult => result.status === "rejected");
      const [planResult, branchResult, membershipResult, paymentMethodResult] = results;
      if (planResult.status === "fulfilled") setPlans(planResult.value);
      if (branchResult.status === "fulfilled") setBranches(branchResult.value);
      if (membershipResult.status === "fulfilled") setMemberships(membershipResult.value);
      if (paymentMethodResult.status === "fulfilled") {
        const supportedMethods = paymentMethodResult.value.filter(isVisaPaymentMethod);
        setPaymentMethods(supportedMethods);
        setPaymentMethodChoice((current) => current === "apple_pay" || supportedMethods.some((item) => item.id === current) ? current : supportedMethods[0]?.id ?? "apple_pay");
      }
      const reason = failures[0]?.reason;
      setError(reason ? reason instanceof ApiError ? reason.message : translationsRef.current.networkError : "");
    } catch (reason) { setError(reason instanceof ApiError ? reason.message : translationsRef.current.networkError); }
    finally { setLoading(false); }
  }, [props.manager, props.token, props.user?.role]);
  useEffect(() => { void load(); }, [load]);
  function startEdit(plan?: MembershipPlan) {
    setEditing(plan?.id ?? null);
    setDraft(plan ? { plan_name: plan.plan_name, description: plan.description ?? "", price: Number(plan.price), duration_months: plan.duration_months, access_scope: plan.access_scope, is_active: plan.is_active } : blankPlan);
    setFormOpen(true); setError(""); setNotice("");
  }
  async function savePlan(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); setBusy(true); setError(""); setNotice("");
    try {
      if (editing === null) await api.createMembershipPlan(props.token, draft);
      else await api.updateMembershipPlan(props.token, editing, draft);
      setFormOpen(false); setDraft(blankPlan); setEditing(null); setNotice(props.t.planSaved); await load();
    } catch (reason) { setError(reason instanceof ApiError ? reason.message : props.t.networkError); }
    finally { setBusy(false); }
  }
  async function buy(plan: MembershipPlan) {
    if (Number(plan.price) > 0 && paymentMethodChoice === "") {
      setError(props.t.selectSavedPaymentMethod);
      return;
    }
    setBusy(true); setError(""); setNotice("");
    try {
      const branchId = plan.access_scope === "single_branch" ? Number(branchChoice[plan.id] || 0) || null : null;
      const paymentChoice = Number(plan.price) > 0 ? paymentMethodChoice as PaymentChoice : null;
      const result = await api.startMembershipCheckout(props.token, plan.id, branchId, paymentChoice);
      setNotice(Number(plan.price) > 0 && result.activated ? props.t.demoMembershipPaymentSuccess : props.t.membershipStatusActive);
      await load();
      await props.onPurchaseCompleted?.();
    } catch (reason) { setError(paymentErrorMessage(reason, props.t)); }
    finally { setBusy(false); }
  }
  const statusText = (status: Membership["status"]) => status === "active" ? props.t.membershipStatusActive : status === "expired" ? props.t.membershipStatusExpired : status === "cancelled" ? props.t.membershipStatusCancelled : props.t.membershipStatusPending;

  return <section className="expansion-page" aria-labelledby="memberships-title">
    <div className="page-section-heading"><div><div className="section-kicker"><span>08</span> / {props.t.memberships}</div><h2 id="memberships-title">{props.t.memberships}<span className="heading-period">.</span></h2><p>{props.t.membershipIntro}</p></div>
      {props.manager && !formOpen && <button className="outline-button" type="button" onClick={() => startEdit()}>+ {props.t.newPlan}</button>}
    </div>
    {error && <div className="message message-error" role="alert">{error}<button className="text-button" type="button" onClick={() => void load()}>{props.t.retry}</button></div>}
    {notice && <div className="message message-success" role="status">{notice}</div>}
    {props.user?.role === "member" && <div className="payment-simulation-note" role="note">{props.t.simulatedPaymentNotice}</div>}
    {props.manager && formOpen && <form className="editor-form profile-page-card expansion-form" onSubmit={(event) => void savePlan(event)}>
      <div className="editor-title-row"><h3>{editing === null ? props.t.newPlan : props.t.membershipManage}</h3><button type="button" className="close-button" aria-label={props.t.close} onClick={() => setFormOpen(false)}>×</button></div>
      <div className="editor-grid">
        <label>{props.t.planName}<input required minLength={2} maxLength={120} value={draft.plan_name} onChange={(event) => setDraft((current) => ({ ...current, plan_name: event.target.value }))} /></label>
        <label>{props.t.planPrice}<input required type="number" min={0} step="0.01" value={draft.price} onChange={(event) => setDraft((current) => ({ ...current, price: Number(event.target.value) }))} /></label>
        <label>{props.t.durationMonths}<input required type="number" min={1} max={36} value={draft.duration_months} onChange={(event) => setDraft((current) => ({ ...current, duration_months: Number(event.target.value) }))} /></label>
        <label>{props.t.membershipScope}<select value={draft.access_scope} onChange={(event) => setDraft((current) => ({ ...current, access_scope: event.target.value as MembershipScope }))}><option value="single_branch">{props.t.singleBranch}</option><option value="all_branches">{props.t.allBranchesAccess}</option></select></label>
        <label className="span-two">{props.t.description}<textarea rows={3} maxLength={3000} value={draft.description} onChange={(event) => setDraft((current) => ({ ...current, description: event.target.value }))} /></label>
        <label className="expansion-checkbox"><input type="checkbox" checked={draft.is_active} onChange={(event) => setDraft((current) => ({ ...current, is_active: event.target.checked }))} />{props.t.isActive}</label>
      </div>
      <div className="editor-actions"><button className="submit-button compact" disabled={busy}>{busy ? props.t.saving : props.t.savePlan}</button><button className="text-button" type="button" onClick={() => setFormOpen(false)}>{props.t.discard}</button></div>
    </form>}
    {props.user && <section className="membership-history" aria-labelledby="membership-history-title"><h3 id="membership-history-title">{props.t.membershipHistory}</h3>
      {loading ? <div className="dashboard-empty" role="status">{props.t.loading}</div> : memberships.length === 0 ? <div className="dashboard-empty">{props.t.membershipEmpty}</div> : <div className="expansion-card-grid">
        {memberships.map((item) => <article className="profile-page-card expansion-card" key={item.id}><div className="expansion-card-heading"><div><span className="section-kicker">{props.t.memberships} / {item.id}</span><h3>{item.plan_name}</h3></div><span className="role-tag">{statusText(item.status)}</span></div>
          <dl className="expansion-definition-grid"><div><dt>{props.t.branch}</dt><dd>{item.access_scope === "all_branches" ? props.t.allBranchesAccess : item.branch_name || props.t.notAvailable}</dd></div><div><dt>{props.t.startDate}</dt><dd>{item.start_date || props.t.notAvailable}</dd></div><div><dt>{props.t.endDate}</dt><dd>{item.end_date || props.t.notAvailable}</dd></div><div><dt>{props.t.planPrice}</dt><dd>{money(item.price, props.language)}</dd></div></dl>
        </article>)}
      </div>}
    </section>}
    <section className="membership-plan-section" aria-labelledby="membership-plans-title"><div className="membership-section-title"><h3 id="membership-plans-title">{props.t.membershipPlans}</h3><span>{plans.length}</span></div>
      {loading ? <div className="dashboard-empty" role="status">{props.t.loading}</div> : plans.length === 0 ? <div className="dashboard-empty">{props.t.noPlans}</div> : <div className="expansion-card-grid">
        {plans.map((plan) => <article className="profile-page-card expansion-card membership-plan-card" key={plan.id}><div className="expansion-card-heading"><div><span className="section-kicker">{plan.access_scope === "single_branch" ? props.t.singleBranch : props.t.allBranchesAccess}</span><h3>{plan.plan_name}</h3></div>{props.manager && <button className="text-button" type="button" onClick={() => startEdit(plan)}>{props.t.edit}</button>}</div>
          {plan.description && <p>{plan.description}</p>}<strong className="membership-price">{money(plan.price, props.language)}</strong><p>{plan.duration_months} {props.t.durationMonths}</p>
          {plan.access_scope === "single_branch" && props.user?.role === "member" && <label className="membership-branch-select">{props.t.selectBranch}<select required value={branchChoice[plan.id] ?? ""} onChange={(event) => setBranchChoice((current) => ({ ...current, [plan.id]: event.target.value ? Number(event.target.value) : "" }))}><option value="">{props.t.selectBranch}</option>{branches.filter((item) => item.is_active).map((branch) => <option value={branch.id} key={branch.id}>{branch.branch_name}</option>)}</select></label>}
          {props.user?.role === "member" && Number(plan.price) > 0 && <label className="membership-branch-select">{props.t.selectSavedPaymentMethod}<select value={paymentMethodChoice} onChange={(event) => setPaymentMethodChoice(event.target.value === "apple_pay" ? "apple_pay" : event.target.value ? Number(event.target.value) : "")}><option value="apple_pay">{props.t.applePay}</option>{paymentMethods.map((method) => <option key={method.id} value={method.id}>{savedPaymentMethodLabel(method.brand, method.last4, props.t)}</option>)}</select></label>}
          {props.user?.role === "member" && Number(plan.price) > 0 && paymentMethods.length === 0 && <button type="button" className="text-button" onClick={props.onManagePaymentMethods}>{props.t.addVisaCard}</button>}
          {props.user?.role === "member" && <button className="submit-button" type="button" disabled={busy || (Number(plan.price) > 0 && paymentMethodChoice === "")} onClick={() => void buy(plan)}>{busy ? props.t.saving : props.t.buyMembership}</button>}
        </article>)}
      </div>}
    </section>
  </section>;
}

export function MembershipSummary(props: { token: string; language: Language; t: T }) {
  const translationsRef = useRef(props.t);
  translationsRef.current = props.t;
  const [items, setItems] = useState<Membership[]>([]);
  const [error, setError] = useState("");
  useEffect(() => { let live = true; api.myMemberships(props.token).then((value) => { if (live) setItems(value); }).catch((reason) => { if (live) setError(reason instanceof ApiError ? reason.message : translationsRef.current.networkError); }); return () => { live = false; }; }, [props.token]);
  const current = items.find((item) => item.status === "active");
  return <section className="profile-page-card membership-summary" aria-labelledby="my-membership-title"><div className="membership-section-title"><h2 id="my-membership-title">{props.t.currentMembership}</h2></div>{error ? <p className="profile-edit-unavailable">{error}</p> : current ? <dl className="expansion-definition-grid"><div><dt>{props.t.membershipPlan}</dt><dd>{current.plan_name}</dd></div><div><dt>{props.t.branch}</dt><dd>{current.access_scope === "all_branches" ? props.t.allBranchesAccess : current.branch_name || props.t.notAvailable}</dd></div><div><dt>{props.t.startDate}</dt><dd>{current.start_date || props.t.notAvailable}</dd></div><div><dt>{props.t.endDate}</dt><dd>{current.end_date || props.t.notAvailable}</dd></div><div><dt>{props.t.paymentStatus}</dt><dd>{props.t.membershipStatusActive}</dd></div></dl> : <p>{props.t.membershipEmpty}</p>}</section>;
}
