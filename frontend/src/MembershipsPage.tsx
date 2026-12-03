import { useCallback, useEffect, useRef, useState } from "react";
import type { FormEvent } from "react";
import { api, ApiError } from "./api";
import type { Branch, Language, Membership, MembershipChangePreview, MembershipEventType, MembershipHistoryItem, MembershipPlan, MembershipScope, PaymentChoice, PaymentHistoryItem, SavedPaymentMethod, User } from "./types";
import type { messages } from "./i18n";
import { isVisaPaymentMethod, savedPaymentMethodLabel } from "./paymentMethodLabels";
import { paymentErrorMessage } from "./paymentErrors";
import { formatLocalizedDate } from "./dateFormat";
import PaymentReceipt from "./PaymentReceipt";

type T = typeof messages.en;
type PlanDraft = { plan_name: string; description: string; price: number; duration_months: number; access_scope: MembershipScope; is_active: boolean };
const blankPlan: PlanDraft = { plan_name: "", description: "", price: 0, duration_months: 1, access_scope: "single_branch", is_active: true };
const locale = (language: Language) => language === "en" ? "en-US" : language === "ru" ? "ru-RU" : "kk-KZ";
const money = (value: string | number, language: Language) => new Intl.NumberFormat(locale(language), { style: "currency", currency: "KZT", maximumFractionDigits: 0 }).format(Number(value));

export default function MembershipsPage(props: { token: string; user: User | null; manager: boolean; language: Language; t: T; onManagePaymentMethods?: () => void; onPurchaseCompleted?: () => Promise<void>; onBrowseClasses?: () => void }) {
  const translationsRef = useRef(props.t);
  translationsRef.current = props.t;
  const [plans, setPlans] = useState<MembershipPlan[]>([]);
  const [memberships, setMemberships] = useState<Membership[]>([]);
  const [history, setHistory] = useState<MembershipHistoryItem[]>([]);
  const [historyError, setHistoryError] = useState("");
  const [paymentReceipt, setPaymentReceipt] = useState<PaymentHistoryItem | null>(null);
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
  const [targetPlanId, setTargetPlanId] = useState<number | "">("");
  const [targetBranchId, setTargetBranchId] = useState<number | "">("");
  const [changePreview, setChangePreview] = useState<MembershipChangePreview | null>(null);
  const operationKeys = useRef(new Map<string, string>());
  const getOperationKey = (key: string) => {
    const existing = operationKeys.current.get(key);
    if (existing) return existing;
    const created = typeof crypto !== "undefined" && "randomUUID" in crypto
      ? crypto.randomUUID()
      : `${Date.now()}-${Math.random().toString(36).slice(2)}-${Math.random().toString(36).slice(2)}`;
    operationKeys.current.set(key, created);
    return created;
  };
  const loadReceipt = async (paymentId: number | null | undefined) => {
    if (!paymentId) return null;
    try {
      return (await api.paymentHistory(props.token)).find((item) => item.id === paymentId) ?? null;
    } catch {
      // The transaction remains successful even if the receipt read is briefly unavailable.
      return null;
    }
  };
  const load = useCallback(async () => {
    setLoading(true);
    try {
      const results = await Promise.allSettled([
        props.manager ? api.managedMembershipPlans(props.token) : api.membershipPlans(),
        props.manager ? api.managedBranches(props.token) : api.branches(),
        props.user?.role === "member" ? api.myMemberships(props.token) : props.manager ? api.adminMemberships(props.token) : Promise.resolve([]),
        props.user?.role === "member" ? api.paymentMethods(props.token) : Promise.resolve([]),
        props.user?.role === "member" ? api.membershipHistory(props.token) : Promise.resolve([]),
      ]);
      const [planResult, branchResult, membershipResult, paymentMethodResult, historyResult] = results;
      if (planResult.status === "fulfilled") setPlans(planResult.value);
      if (branchResult.status === "fulfilled") setBranches(branchResult.value);
      if (membershipResult.status === "fulfilled") setMemberships(membershipResult.value);
      if (historyResult.status === "fulfilled") { setHistory(historyResult.value); setHistoryError(""); }
      else if (props.user?.role === "member") setHistoryError(paymentErrorMessage(historyResult.reason, translationsRef.current));
      if (paymentMethodResult.status === "fulfilled") {
        const supportedMethods = paymentMethodResult.value.filter(isVisaPaymentMethod);
        setPaymentMethods(supportedMethods);
        setPaymentMethodChoice((current) => current === "apple_pay" || supportedMethods.some((item) => item.id === current) ? current : supportedMethods[0]?.id ?? "apple_pay");
      }
      const requiredFailure = [planResult, branchResult, membershipResult].find((item) => item.status === "rejected");
      const reason = requiredFailure?.status === "rejected" ? requiredFailure.reason : null;
      setError(reason ? paymentErrorMessage(reason, translationsRef.current) : "");
    } catch (reason) { setError(paymentErrorMessage(reason, translationsRef.current)); }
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
    setBusy(true); setError(""); setNotice(""); setPaymentReceipt(null);
    try {
      const branchId = plan.access_scope === "single_branch" ? Number(branchChoice[plan.id] || 0) || null : null;
      const paymentChoice = Number(plan.price) > 0 ? paymentMethodChoice as PaymentChoice : null;
      const operationKey = getOperationKey(`purchase:${plan.id}`);
      const result = await api.startMembershipCheckout(props.token, plan.id, branchId, paymentChoice, operationKey);
      operationKeys.current.delete(`purchase:${plan.id}`);
      if (result.payment_id) setPaymentReceipt(await loadReceipt(result.payment_id));
      setNotice(Number(plan.price) > 0 && result.activated ? props.t.demoMembershipPaymentSuccess : props.t.membershipStatusActive);
      try {
        await load();
        await props.onPurchaseCompleted?.();
      } catch { /* Do not turn a completed purchase into a payment error if refresh fails. */ }
    } catch (reason) { setError(paymentErrorMessage(reason, props.t)); }
    finally { setBusy(false); }
  }

  async function mutateMembership(run: () => Promise<unknown>, success: string) {
    setBusy(true); setError(""); setNotice(""); setPaymentReceipt(null);
    try {
      await run();
      setNotice(success);
      setChangePreview(null);
      try {
        await load();
        await props.onPurchaseCompleted?.();
      } catch { /* The mutation already succeeded; keep its success message authoritative. */ }
    } catch (reason) {
      setNotice("");
      setError(paymentErrorMessage(reason, props.t));
    } finally { setBusy(false); }
  }

  function cancelMembership(item: Membership) {
    const confirmText = `${props.t.membershipCancelConfirm}\n${props.t.endDate}: ${item.end_date || props.t.notAvailable}`;
    if (!window.confirm(confirmText)) return;
    void mutateMembership(
      () => api.cancelMembership(props.token, item.id),
      props.t.membershipCancelSuccess,
    );
  }

  function reactivateMembership(item: Membership) {
    if (!window.confirm(props.t.membershipReactivateConfirm)) return;
    void mutateMembership(
      () => api.reactivateMembership(props.token, item.id),
      props.t.membershipReactivatedSuccess,
    );
  }

  function renewMembership(item: Membership) {
    if (Number(item.price) > 0 && paymentMethodChoice === "") {
      setError(props.t.selectSavedPaymentMethod);
      return;
    }
    if (!window.confirm(props.t.membershipRenewConfirm)) return;
    const key = `renew:${item.id}`;
    const operationKey = getOperationKey(key);
    void mutateMembership(async () => {
      const result = await api.renewMembership(
        props.token, item.id, Number(item.price) > 0 ? paymentMethodChoice as PaymentChoice : null, operationKey,
      );
      operationKeys.current.delete(key);
      return result;
    }, props.t.membershipRenewSuccess);
  }

  async function previewPlanChange(item: Membership) {
    if (!targetPlanId) {
      setError(props.t.membershipChooseTargetPlan);
      return;
    }
    setBusy(true); setError(""); setNotice(""); setChangePreview(null);
    try {
      const preview = await api.membershipChangePreview(
        props.token, item.id, Number(targetPlanId), targetPlan?.access_scope === "single_branch" ? Number(targetBranchId) || null : null,
      );
      setChangePreview(preview);
    } catch (reason) { setError(paymentErrorMessage(reason, props.t)); }
    finally { setBusy(false); }
  }

  function confirmPlanChange(item: Membership) {
    if (!changePreview) return;
    if (Number(changePreview.amount) > 0 && paymentMethodChoice === "") {
      setError(props.t.selectSavedPaymentMethod);
      return;
    }
    if (!window.confirm(props.t.membershipChangeConfirm)) return;
    const key = `change:${item.id}`;
    const operationKey = getOperationKey(key);
    void mutateMembership(async () => {
      const result = await api.changeMembershipPlan(
        props.token, item.id, changePreview.target_plan_id, changePreview.target_branch_id,
        Number(changePreview.amount) > 0 ? paymentMethodChoice as PaymentChoice : null, operationKey,
      );
      operationKeys.current.delete(key);
      return result;
    }, props.t.membershipChangeSuccess);
  }

  function cancelScheduledChange(item: Membership) {
    if (!window.confirm(props.t.membershipCancelScheduledConfirm)) return;
    void mutateMembership(
      () => api.cancelScheduledMembershipChange(props.token, item.id),
      props.t.membershipScheduledChangeCancelled,
    );
  }

  const currentMembership = memberships.find((item) => item.status === "active") ?? null;
  const pendingMembership = memberships.find((item) => item.status === "pending") ?? null;
  const targetPlan = plans.find((item) => item.id === targetPlanId) ?? null;
  const historyLabels: Record<MembershipEventType, string> = {
    purchased: props.t.membershipEventPurchased,
    upgraded: props.t.membershipEventUpgraded,
    downgrade_scheduled: props.t.membershipEventDowngradeScheduled,
    plan_change_cancelled: props.t.membershipEventPlanChangeCancelled,
    renewed: props.t.membershipEventRenewed,
    cancelled: props.t.membershipEventCancelled,
    reactivated: props.t.membershipEventReactivated,
    expiration_reminder: props.t.membershipEventReminder,
    expired: props.t.membershipEventExpired,
    plan_change_applied: props.t.membershipEventPlanChangeApplied,
  };
  const statusText = (status: Membership["status"]) => status === "active" ? props.t.membershipStatusActive : status === "expired" ? props.t.membershipStatusExpired : status === "cancelled" ? props.t.membershipStatusCancelled : props.t.membershipStatusPending;

  return <section className="expansion-page" aria-labelledby="memberships-title">
    <div className="page-section-heading"><div><div className="section-kicker">{props.t.memberships}</div><h2 id="memberships-title">{props.t.memberships}<span className="heading-period">.</span></h2><p>{props.t.membershipIntro}</p></div>
      {props.manager && !formOpen && <button className="outline-button" type="button" onClick={() => startEdit()}>+ {props.t.newPlan}</button>}
    </div>
    {error && <div className="message message-error" role="alert">{error}<button className="text-button" type="button" onClick={() => void load()}>{props.t.retry}</button></div>}
    {notice && <div className="message message-success" role="status">{notice}</div>}
    {paymentReceipt && <PaymentReceipt payment={paymentReceipt} language={props.language} t={props.t} />}
    {props.user?.role === "member" && <div className="payment-simulation-note" role="note">{props.t.simulatedPaymentNotice}</div>}
    {props.user?.role === "member" && <article className="profile-page-card membership-single-session">
      <div><h3>{props.t.membershipSingleSessionTitle}</h3><p>{props.t.membershipSingleSessionHint}</p></div>
      {props.onBrowseClasses && <button className="outline-button" type="button" onClick={props.onBrowseClasses}>{props.t.membershipBrowseClasses}</button>}
    </article>}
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
        {memberships.map((item) => <article className="profile-page-card expansion-card" key={item.id}><div className="expansion-card-heading"><div><span className="section-kicker">{props.t.memberships}</span><h3>{item.plan_name}</h3></div><span className="role-tag">{statusText(item.status)}</span></div>
          {item.description && <><strong className="membership-benefit-label">{props.t.membershipCurrentBenefits}</strong><p>{item.description}</p></>}
          <dl className="expansion-definition-grid"><div><dt>{props.t.branch}</dt><dd>{item.access_scope === "all_branches" ? props.t.allBranchesAccess : item.branch_name || props.t.notAvailable}</dd></div><div><dt>{props.t.startDate}</dt><dd>{item.start_date || props.t.notAvailable}</dd></div><div><dt>{props.t.endDate}</dt><dd>{item.end_date || props.t.notAvailable}</dd></div><div><dt>{props.t.planPrice}</dt><dd>{money(item.price, props.language)}</dd></div>{item.status === "active" && <div><dt>{props.t.membershipDaysRemaining}</dt><dd>{item.days_remaining ?? 0}</dd></div>}</dl>
          {props.user?.role === "member" && item.status === "active" && item.cancel_at_period_end && <p className="message message-info" role="status">{props.t.membershipCancelAtPeriodEnd} {props.t.endDate}: {item.end_date || props.t.notAvailable}</p>}
          {props.user?.role === "member" && item.scheduled_plan_name && <div className="membership-scheduled-change"><strong>{props.t.membershipScheduledChange}: {item.scheduled_plan_name}</strong><span>{props.t.membershipEffectiveOn}: {item.scheduled_effective_on || props.t.notAvailable}</span>{item.scheduled_plan_description && <p>{item.scheduled_plan_description}</p>}</div>}
          {props.user?.role === "member" && item.status === "active" && item.lifecycle_available && <div className="membership-actions">
            {item.cancel_at_period_end
              ? <button className="outline-button" type="button" disabled={busy} onClick={() => reactivateMembership(item)}>{props.t.membershipReactivateAction}</button>
              : <button className="outline-button" type="button" disabled={busy} onClick={() => cancelMembership(item)}>{props.t.membershipCancelAction}</button>}
            <label className="membership-branch-select">{props.t.selectSavedPaymentMethod}<select value={paymentMethodChoice} onChange={(event) => setPaymentMethodChoice(event.target.value === "apple_pay" ? "apple_pay" : event.target.value ? Number(event.target.value) : "")}><option value="apple_pay">{props.t.applePay}</option>{paymentMethods.map((method) => <option key={method.id} value={method.id}>{savedPaymentMethodLabel(method.brand, method.last4, props.t)}</option>)}</select></label>
            {paymentMethods.length === 0 && <button type="button" className="text-button" onClick={props.onManagePaymentMethods}>{props.t.addVisaCard}</button>}
            {!item.scheduled_plan_id && <button className="outline-button" type="button" disabled={busy} onClick={() => renewMembership(item)}>{props.t.membershipRenewAction}</button>}
            {item.scheduled_plan_id && <button className="outline-button" type="button" disabled={busy} onClick={() => cancelScheduledChange(item)}>{props.t.membershipCancelScheduledAction}</button>}
          </div>}
          {props.user?.role === "member" && item.status === "active" && !item.lifecycle_available && <p className="profile-edit-unavailable">{props.t.featureMigrationRequired}</p>}
          {props.user?.role === "member" && item.status === "active" && item.lifecycle_available && !item.cancel_at_period_end && !item.scheduled_plan_id && <div className="membership-plan-change">
            <h4>{props.t.membershipChangePlanAction}</h4>
            <div className="membership-plan-change-controls">
              <label>{props.t.membershipChooseTargetPlan}<select value={targetPlanId} onChange={(event) => { setTargetPlanId(event.target.value ? Number(event.target.value) : ""); setTargetBranchId(""); setChangePreview(null); }}><option value="">{props.t.membershipChooseTargetPlan}</option>{plans.map((plan) => <option key={plan.id} value={plan.id}>{plan.plan_name}</option>)}</select></label>
              {targetPlan?.access_scope === "single_branch" && <label>{props.t.selectBranch}<select value={targetBranchId} onChange={(event) => { setTargetBranchId(event.target.value ? Number(event.target.value) : ""); setChangePreview(null); }}><option value="">{props.t.selectBranch}</option>{branches.filter((branch) => branch.is_active).map((branch) => <option key={branch.id} value={branch.id}>{branch.branch_name}</option>)}</select></label>}
              <button type="button" className="outline-button" disabled={busy || !targetPlanId || (targetPlan?.access_scope === "single_branch" && !targetBranchId)} onClick={() => void previewPlanChange(item)}>{busy ? props.t.loading : props.t.membershipPreviewAction}</button>
            </div>
            {changePreview && <div className="membership-change-preview" role="status"><strong>{changePreview.target_plan_name} · {changePreview.change_type === "upgrade" ? props.t.membershipUpgrade : props.t.membershipDowngrade}</strong><span>{props.t.planPrice}: {money(changePreview.target_price, props.language)} · {changePreview.target_duration_months} {props.t.durationMonths}</span><span>{props.t.membershipProratedDue}: {money(changePreview.amount, props.language)}</span><span>{props.t.membershipEffectiveOn}: {changePreview.effective_on}</span><span>{changePreview.target_access_scope === "all_branches" ? props.t.allBranchesAccess : changePreview.target_branch_name || props.t.notAvailable}</span>{changePreview.target_description && <><small>{props.t.membershipCurrentBenefits}</small><p>{changePreview.target_description}</p></>}<button className="submit-button compact" type="button" disabled={busy || (Number(changePreview.amount) > 0 && paymentMethodChoice === "")} onClick={() => confirmPlanChange(item)}>{busy ? props.t.saving : props.t.membershipChangeConfirm}</button></div>}
          </div>}
        </article>)}
      </div>}
    </section>}
    {props.user?.role === "member" && <section className="membership-activity" aria-labelledby="membership-activity-title"><h3 id="membership-activity-title">{props.t.membershipHistory}</h3>
      {historyError && <div className="message message-error" role="alert">{historyError}<button type="button" className="text-button" onClick={() => void load()}>{props.t.retry}</button></div>}
      {loading ? <div className="dashboard-empty" role="status">{props.t.loading}</div> : history.length === 0 ? <div className="dashboard-empty">{props.t.membershipHistoryEmpty}</div> : <div className="membership-event-list">{history.map((event) => <article className="membership-event-row" key={event.id}><div><strong>{historyLabels[event.event_type]}</strong><span>{event.plan_name}</span><small>{event.effective_on || (event.created_at ? formatLocalizedDate(new Date(event.created_at), props.language, { dateStyle: "medium" }) : props.t.notAvailable)}</small></div><div>{Number(event.amount) > 0 ? <strong>{money(event.amount, props.language)}</strong> : <span>—</span>}{event.payment_method && <small>{event.payment_method}</small>}</div></article>)}</div>}
    </section>}
    <section className="membership-plan-section" aria-labelledby="membership-plans-title"><div className="membership-section-title"><h3 id="membership-plans-title">{props.t.membershipPlans}</h3><span>{plans.length}</span></div>
      {loading ? <div className="dashboard-empty" role="status">{props.t.loading}</div> : plans.length === 0 ? <div className="dashboard-empty">{props.t.noPlans}</div> : <div className="expansion-card-grid">
        {plans.map((plan) => <article className={`profile-page-card expansion-card membership-plan-card membership-plan-${plan.access_scope}`} key={plan.id}><div className="expansion-card-heading"><div><span className="section-kicker">{plan.access_scope === "single_branch" ? props.t.singleBranch : props.t.allBranchesAccess}</span><h3>{plan.plan_name}</h3></div>{props.manager && <button className="text-button" type="button" onClick={() => startEdit(plan)}>{props.t.edit}</button>}</div>
          {plan.description && <p>{plan.description}</p>}<strong className="membership-price">{money(plan.price, props.language)}</strong><p>{plan.duration_months} {props.t.durationMonths}</p>
          {plan.access_scope === "single_branch" && props.user?.role === "member" && <label className="membership-branch-select">{props.t.selectBranch}<select required value={branchChoice[plan.id] ?? ""} onChange={(event) => setBranchChoice((current) => ({ ...current, [plan.id]: event.target.value ? Number(event.target.value) : "" }))}><option value="">{props.t.selectBranch}</option>{branches.filter((item) => item.is_active).map((branch) => <option value={branch.id} key={branch.id}>{branch.branch_name}</option>)}</select></label>}
          {props.user?.role === "member" && Number(plan.price) > 0 && <label className="membership-branch-select">{props.t.selectSavedPaymentMethod}<select value={paymentMethodChoice} onChange={(event) => setPaymentMethodChoice(event.target.value === "apple_pay" ? "apple_pay" : event.target.value ? Number(event.target.value) : "")}><option value="apple_pay">{props.t.applePay}</option>{paymentMethods.map((method) => <option key={method.id} value={method.id}>{savedPaymentMethodLabel(method.brand, method.last4, props.t)}</option>)}</select></label>}
          {props.user?.role === "member" && Number(plan.price) > 0 && paymentMethods.length === 0 && <button type="button" className="text-button" onClick={props.onManagePaymentMethods}>{props.t.addVisaCard}</button>}
          {props.user?.role === "member" && !currentMembership && !pendingMembership && <button className="submit-button" type="button" disabled={busy || (Number(plan.price) > 0 && paymentMethodChoice === "")} onClick={() => void buy(plan)}>{busy ? props.t.saving : props.t.buyMembership}</button>}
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
  const [loading, setLoading] = useState(true);
  const [reload, setReload] = useState(0);
  useEffect(() => { let live = true; setLoading(true); api.myMemberships(props.token).then((value) => { if (live) { setItems(value); setError(""); } }).catch((reason) => { if (live) setError(reason instanceof ApiError ? reason.message : translationsRef.current.networkError); }).finally(() => { if (live) setLoading(false); }); return () => { live = false; }; }, [props.token, reload]);
  const current = items.find((item) => item.status === "active");
  return <section className="profile-page-card membership-summary" aria-labelledby="my-membership-title"><div className="membership-section-title"><h2 id="my-membership-title">{props.t.currentMembership}</h2></div>{loading ? <p role="status">{props.t.loading}</p> : error ? <div className="profile-edit-unavailable" role="alert">{error}<button className="text-button" type="button" onClick={() => setReload((value) => value + 1)}>{props.t.retry}</button></div> : current ? <><dl className="expansion-definition-grid"><div><dt>{props.t.membershipPlan}</dt><dd>{current.plan_name}</dd></div><div><dt>{props.t.branch}</dt><dd>{current.access_scope === "all_branches" ? props.t.allBranchesAccess : current.branch_name || props.t.notAvailable}</dd></div><div><dt>{props.t.startDate}</dt><dd>{current.start_date || props.t.notAvailable}</dd></div><div><dt>{props.t.endDate}</dt><dd>{current.end_date || props.t.notAvailable}</dd></div><div><dt>{props.t.paymentStatus}</dt><dd>{props.t.membershipStatusActive}</dd></div><div><dt>{props.t.membershipDaysRemaining}</dt><dd>{current.days_remaining ?? 0}</dd></div></dl>{current.cancel_at_period_end && <p className="profile-edit-unavailable">{props.t.membershipCancelAtPeriodEnd}</p>}</> : <p>{props.t.membershipEmpty}</p>}</section>;
}
