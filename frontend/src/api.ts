import type {
  AuthResult,
  AttendanceCheckInResult,
  AttendanceParticipant,
  Branch,
  CatalogSearchResults,
  Booking,
  BookingHistoryItem,
  ClassDraft,
  FeedbackDraft,
  AdminFeedbackResult,
  AdminBookingRecord,
  AdminOverviewData,
  AppNotification,
  FeedbackResult,
  GuestPass,
  GuestPassValidation,
  AdminGuestPassRecord,
  ClassReview,
  ReviewableClass,
  GymClass,
  MyBookingPayment,
  Membership,
  MembershipActionResult,
  MembershipChangePreview,
  MembershipHistoryItem,
  MembershipPlan,
  MemberAttendance,
  PaymentHistoryItem,
  PaymentChoice,
  PaymentRecord,
  PaymentStats,
  SavedPaymentMethod,
  Role,
  Trainer,
  TrainerCheckInCode,
  TrainerDashboard,
  TrainerDraft,
  User,
} from "./types";

export type PromoQuote = { code: string; original: string; discount: string; total: string };

const API_ROOT = (import.meta.env.VITE_API_URL?.trim().replace(/\/+$/, "")) ||
  (import.meta.env.DEV ? "http://localhost:8000" : "");
// Render Free services can take a while to wake from sleep. Keep every request
// bounded, and let safe reads retry once if the first wake-up request is lost.
const REQUEST_TIMEOUT_MS = 30_000;
const GET_RETRY_DELAY_MS = 750;
const inFlightGetRequests = new Map<string, Promise<unknown>>();
// Week 14: short-lived cache for reads so switching between admin tabs does not
// wait for the slow free server again. Any change (POST/PUT/PATCH/DELETE)
// clears it, so the next read is always fresh after the user edits something.
const READ_CACHE_TTL_MS = 30_000;
const readCache = new Map<string, { savedAt: number; data: unknown }>();
// Only slowly-changing public reference data is cached. Availability, payments,
// memberships, user records, bookings, attendance and notifications stay fresh.
const CACHEABLE_READ_PATHS = [
  /^\/api\/branches$/,
  /^\/api\/trainers$/,
  /^\/api\/membership-plans$/,
  /^\/api\/trainers\/\d+\/branches$/,
];
let readCacheEpoch = 0;

export function clearReadCache(): void {
  readCacheEpoch += 1;
  readCache.clear();
  // A new read after a mutation must not join a pre-mutation request.
  inFlightGetRequests.clear();
}

class ApiError extends Error {
  constructor(message: string, readonly status?: number) {
    super(message);
    this.name = "ApiError";
  }
}

async function performRequest<T>(
  path: string,
  token?: string,
  init: RequestInit = {},
): Promise<T> {
  if (!API_ROOT) {
    throw new ApiError("The server connection is not configured. Please try again later.");
  }
  const headers = new Headers(init.headers);
  if (init.body) headers.set("Content-Type", "application/json");
  if (token) headers.set("Authorization", "Bearer " + token);
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), REQUEST_TIMEOUT_MS);
  try {
    const response = await fetch(API_ROOT + path, { ...init, headers, signal: controller.signal });
    if (response.status === 204) return undefined as T;
    let data: unknown;
    try {
      data = await response.json();
    } catch (reason) {
      if (controller.signal.aborted) throw reason;
      data = null;
    }
    if (!response.ok) {
      let message = "Something went wrong. Please try again.";
      if (data && typeof data === "object" && "detail" in data) {
        const detail = (data as { detail: unknown }).detail;
        if (typeof detail === "string") message = detail;
        else if (Array.isArray(detail) && detail[0] && "msg" in detail[0]) {
          message = String(detail[0].msg).replace("Value error, ", "");
        }
      }
      throw new ApiError(message, response.status);
    }
    return data as T;
  } catch (reason) {
    if (controller.signal.aborted) {
      throw new ApiError("The request timed out. Please try again.");
    }
    throw reason;
  } finally {
    clearTimeout(timeout);
  }
}

function request<T>(path: string, token?: string, init: RequestInit = {}): Promise<T> {
  const method = (init.method ?? "GET").toUpperCase();
  if (method !== "GET") {
    clearReadCache();
    return performRequest<T>(path, token, init).finally(clearReadCache);
  }

  // React StrictMode and adjacent pages can request the same read at once.
  // Share only the in-flight request; mutations always cause a fresh read.
  const key = `${token ?? "public"}:${path}`;
  const cacheable = CACHEABLE_READ_PATHS.some((pattern) => pattern.test(path));
  const cached = cacheable ? readCache.get(key) : undefined;
  if (cached && Date.now() - cached.savedAt < READ_CACHE_TTL_MS) {
    return Promise.resolve(cached.data as T);
  }
  const existing = inFlightGetRequests.get(key);
  if (existing) return existing as Promise<T>;

  const requestEpoch = readCacheEpoch;
  const pending = performReadWithRetry<T>(path, token, init);
  inFlightGetRequests.set(key, pending);
  if (cacheable) {
    void pending.then((data) => {
      // A GET started before a write may finish afterward. Do not let it
      // restore the stale value that clearReadCache deliberately removed.
      if (requestEpoch === readCacheEpoch) readCache.set(key, { savedAt: Date.now(), data });
    }).catch(() => undefined);
  }
  void pending.finally(() => {
    if (inFlightGetRequests.get(key) === pending) inFlightGetRequests.delete(key);
  }).catch(() => undefined);
  return pending;
}

function isRetryableReadError(reason: unknown): boolean {
  if (reason instanceof ApiError) {
    return reason.status === 502 || reason.status === 503 || reason.status === 504 ||
      reason.message === "The request timed out. Please try again.";
  }
  // fetch reports DNS, connection reset and CORS/network failures as TypeError.
  return reason instanceof TypeError;
}

async function performReadWithRetry<T>(path: string, token?: string, init: RequestInit = {}): Promise<T> {
  try {
    return await performRequest<T>(path, token, init);
  } catch (reason) {
    if (!isRetryableReadError(reason)) throw reason;
  }

  await new Promise((resolve) => setTimeout(resolve, GET_RETRY_DELAY_MS));
  return performRequest<T>(path, token, init);
}

const json = (method: string, body?: unknown): RequestInit => ({
  method,
  ...(body === undefined ? {} : { body: JSON.stringify(body) }),
});

export interface ClassQuery {
  starts_on?: string;
  trainer_id?: string;
  class_type?: string;
  branch_id?: string;
  sort?: "asc" | "desc";
}

export const api = {
  login: (email: string, password: string) =>
    request<AuthResult>("/api/auth/login", undefined, json("POST", { email, password })),
  register: (values: {
    name: string; email: string; password: string; date_of_birth: string;
    phone_number: string; gender: string; terms_accepted: boolean;
    privacy_accepted: boolean; marketing_opt_in: boolean;
  }) =>
    request<AuthResult>(
      "/api/auth/register",
      undefined,
      json("POST", values),
    ),
  me: (token: string) => request<User>("/api/auth/me", token),
  updateProfile: (token: string, values: { name?: string; email?: string; date_of_birth?: string | null; phone_number?: string | null; gender?: string | null }) =>
    request<User>("/api/auth/me", token, json("PATCH", values)),
  changePassword: (token: string, current_password: string, new_password: string) =>
    request<void>("/api/auth/change-password", token, json("POST", { current_password, new_password })),
  deactivateAccount: (token: string, current_password: string) =>
    request<void>("/api/auth/deactivate", token, json("POST", { current_password })),
  setSecurityQuestion: (token: string, current_password: string, question_key: string, answer: string) =>
    request<void>("/api/auth/security-question", token, json("PUT", { current_password, question_key, answer })),
  requestPasswordReset: (email: string) =>
    request<{ message: string }>("/api/auth/password-recovery/email", undefined, json("POST", { email })),
  verifySecurityRecovery: (email: string, question_key: string, answer: string) =>
    request<{ reset_token: string }>("/api/auth/password-recovery/security/verify", undefined, json("POST", { email, question_key, answer })),
  resetPassword: (token: string, new_password: string) =>
    request<void>("/api/auth/password-recovery/reset", undefined, json("POST", { token, new_password })),
  submitFeedback: (token: string, draft: FeedbackDraft) =>
    request<FeedbackResult>("/api/feedback", token, json("POST", draft)),
  myFeedback: (token: string) => request<FeedbackResult[]>("/api/feedback/me", token),
  logout: (token: string) => request<void>("/api/auth/logout", token, json("POST")),
  classes: (search = "", query: ClassQuery = {}) => {
    const params = new URLSearchParams({ search });
    for (const [key, value] of Object.entries(query)) if (value) params.set(key, value);
    return request<GymClass[]>("/api/classes?" + params.toString());
  },
  search: (query: string) => request<CatalogSearchResults>("/api/search?q=" + encodeURIComponent(query)),
  classDetails: (classId: number) => request<GymClass>("/api/classes/" + classId),
  trainers: () => request<Trainer[]>("/api/trainers"),
  branches: () => request<Branch[]>("/api/branches"),
  managedBranches: (token: string) => request<Branch[]>("/api/manage/branches", token),
  createBranch: (token: string, draft: Omit<Branch, "id" | "created_at">) => request<Branch>("/api/branches", token, json("POST", draft)),
  updateBranch: (token: string, id: number, draft: Partial<Omit<Branch, "id" | "created_at">>) => request<Branch>("/api/branches/" + id, token, json("PATCH", draft)),
  trainerBranches: (trainerId: number) => request<Branch[]>("/api/trainers/" + trainerId + "/branches"),
  assignTrainerBranches: (token: string, trainerId: number, branch_ids: number[]) => request<Branch[]>("/api/trainers/" + trainerId + "/branches", token, json("PATCH", { branch_ids })),
  createTrainer: (token: string, draft: TrainerDraft) =>
    request<Trainer>("/api/trainers", token, json("POST", draft)),
  updateTrainer: (token: string, trainerId: number, draft: TrainerDraft) =>
    request<Trainer>("/api/trainers/" + trainerId, token, json("PATCH", draft)),
  deleteTrainer: (token: string, trainerId: number) =>
    request<void>("/api/trainers/" + trainerId, token, json("DELETE")),
  book: (token: string, classId: number, membershipId?: number, guestPassCode?: string) =>
    request<Booking>(
      "/api/classes/" + classId + "/book",
      token,
      json("POST", {
        ...(membershipId ? { membership_id: membershipId } : {}),
        ...(guestPassCode ? { guest_pass_code: guestPassCode } : {}),
      }),
    ),
  validateGuestPass: (token: string, classId: number, code: string) =>
    request<GuestPassValidation>("/api/classes/" + classId + "/guest-pass/validate", token, json("POST", { code })),
  cancel: (token: string, classId: number) =>
    request<void>("/api/classes/" + classId + "/booking", token, json("DELETE")),
  bookings: (token: string) => request<Booking[]>("/api/me/bookings", token),
  bookingHistory: (token: string) => request<BookingHistoryItem[]>("/api/me/bookings/history", token),
  memberAttendance: (token: string) => request<MemberAttendance[]>("/api/me/attendance", token),
  checkInBooking: (token: string, bookingId: number, code: string) =>
    request<AttendanceCheckInResult>("/api/me/bookings/" + bookingId + "/check-in", token, json("POST", { code })),
  trainerDashboard: (token: string) => request<TrainerDashboard>("/api/trainer/dashboard", token),
  trainerCheckInCode: (token: string, classId: number) =>
    request<TrainerCheckInCode>("/api/trainer/classes/" + classId + "/check-in-code", token, json("POST")),
  markAttendance: (token: string, classId: number, bookingId: number, status: "attended" | "not_checked_in") =>
    request<AttendanceParticipant>("/api/trainer/classes/" + classId + "/attendance/" + bookingId, token, json("PUT", { status })),
  createClass: (token: string, draft: ClassDraft) =>
    request<GymClass>("/api/classes", token, json("POST", draft)),
  updateClass: (token: string, classId: number, draft: ClassDraft) =>
    request<GymClass>(
      "/api/classes/" + classId,
      token,
      json("PATCH", draft),
    ),
  deleteClass: (token: string, classId: number) =>
    request<void>("/api/classes/" + classId, token, json("DELETE")),
  users: (token: string, search: string) =>
    request<User[]>("/api/admin/users?search=" + encodeURIComponent(search), token),
  createUser: (
    token: string,
    values: { name: string; email: string; password: string; role: Role; trainer_id?: number | null },
  ) => request<User>("/api/admin/users", token, json("POST", values)),
  updateUserRole: (token: string, userId: number, role: Role, trainer_id?: number | null) =>
    request<User>("/api/admin/users/" + userId, token, json("PATCH", { role, trainer_id: role === "trainer" ? trainer_id : null })),
  deleteUser: (token: string, userId: number) =>
    request<void>("/api/admin/users/" + userId, token, json("DELETE")),
  setUserActive: (token: string, userId: number, is_active: boolean) =>
    request<User>("/api/admin/users/" + userId + "/status", token, json("PATCH", { is_active })),
  adminFeedback: (token: string) => request<AdminFeedbackResult[]>("/api/admin/feedback", token),
  updateFeedbackStatus: (token: string, feedbackId: number, status: "new" | "reviewed" | "resolved") =>
    request<AdminFeedbackResult>("/api/admin/feedback/" + feedbackId, token, json("PATCH", { status })),
  adminOverview: (token: string) => request<AdminOverviewData>("/api/admin/overview", token),
  adminBookings: (token: string, status = "") => request<AdminBookingRecord[]>("/api/admin/bookings" + (status ? "?status=" + encodeURIComponent(status) : ""), token),
  notifications: (token: string) => request<AppNotification[]>("/api/notifications/me", token),
  unreadNotificationCount: (token: string) => request<{ unread: number }>("/api/notifications/me/unread-count", token),
  markNotificationRead: (token: string, id: number) => request<AppNotification>("/api/notifications/" + id + "/read", token, json("PATCH")),
  markAllNotificationsRead: (token: string) => request<void>("/api/notifications/me/read-all", token, json("PATCH")),
  guestPasses: (token: string) => request<GuestPass[]>("/api/me/guest-passes", token),
  createGuestPass: (token: string) => request<GuestPass>("/api/me/guest-passes", token, json("POST")),
  adminGuestPasses: (token: string) => request<AdminGuestPassRecord[]>("/api/admin/guest-passes", token),
  reviewableClasses: (token: string) => request<ReviewableClass[]>("/api/me/reviewable-classes", token),
  saveClassReview: (token: string, bookingId: number, rating: number, comment: string) => request<ClassReview>("/api/me/bookings/" + bookingId + "/review", token, json("PUT", { rating, comment })),
  classReviews: (classId: number) => request<ClassReview[]>("/api/classes/" + classId + "/reviews"),
  // ---- Payment (Week 11, Gulnaz) ----
  myPayments: (token: string) =>
    request<MyBookingPayment[]>("/api/me/payments", token),
  paymentHistory: (token: string) =>
    request<PaymentHistoryItem[]>("/api/me/payment-history", token),
  pay: (token: string, bookingId: number, paymentMethodId: number) =>
    request<PaymentRecord>(
      "/api/payments",
      token,
      json("POST", { booking_id: bookingId, payment_method_id: paymentMethodId }),
    ),
  demoPayBooking: (token: string, bookingId: number, choice: PaymentChoice) =>
    request<PaymentRecord>("/api/payments/checkout", token, json("POST", { booking_id: bookingId, ...(typeof choice === "number" ? { payment_method_id: choice } : { payment_method: choice }) })),
  promoQuote: (token: string, classId: number, code: string) =>
    request<PromoQuote>("/api/classes/" + classId + "/promo-quote", token, json("POST", { code })),
  demoPayClass: (token: string, classId: number, choice: PaymentChoice, promo?: PromoQuote) =>
    request<PaymentRecord>("/api/classes/" + classId + "/checkout", token, json("POST", {
      ...(typeof choice === "number" ? { payment_method_id: choice } : { payment_method: choice }),
      ...(promo ? { promo_code: promo.code, promo_expected_total: promo.total } : {}),
    })),
  cancelCheckout: (token: string, paymentId: number) =>
    request<void>("/api/payments/" + paymentId + "/cancel", token, json("POST")),
  paymentMethods: (token: string) => request<SavedPaymentMethod[]>("/api/me/payment-methods", token),
  addPaymentMethod: (token: string, card_number: string, expiry: string) =>
    request<SavedPaymentMethod>("/api/me/payment-methods", token, json("POST", { card_number, expiry })),
  removePaymentMethod: (token: string, id: number) => request<void>("/api/me/payment-methods/" + id, token, json("DELETE")),
  membershipPlans: () => request<MembershipPlan[]>("/api/membership-plans"),
  managedMembershipPlans: (token: string) => request<MembershipPlan[]>("/api/manage/membership-plans", token),
  createMembershipPlan: (token: string, draft: Omit<MembershipPlan, "id" | "created_at" | "price"> & { price: number }) => request<MembershipPlan>("/api/membership-plans", token, json("POST", draft)),
  updateMembershipPlan: (token: string, id: number, draft: Partial<Omit<MembershipPlan, "id" | "created_at" | "price"> & { price: number }>) => request<MembershipPlan>("/api/membership-plans/" + id, token, json("PATCH", draft)),
  myMemberships: (token: string) => request<Membership[]>("/api/me/memberships", token),
  membershipHistory: (token: string) => request<MembershipHistoryItem[]>("/api/me/membership-history", token),
  adminMemberships: (token: string) => request<Membership[]>("/api/admin/memberships", token),
  startMembershipCheckout: (token: string, planId: number, branch_id: number | null, choice: PaymentChoice | null, operation_key?: string) => request<{ checkout_url: string | null; membership_id: number; payment_id: number | null; activated: boolean }>("/api/membership-plans/" + planId + "/checkout", token, json("POST", { branch_id, operation_key, ...(typeof choice === "number" ? { payment_method_id: choice } : choice === "apple_pay" ? { payment_method: choice } : {}) })),
  cancelMembership: (token: string, id: number) => request<Membership>(`/api/me/memberships/${id}/cancel`, token, json("POST", {})),
  reactivateMembership: (token: string, id: number) => request<Membership>(`/api/me/memberships/${id}/reactivate`, token, json("POST", {})),
  renewMembership: (token: string, id: number, choice: PaymentChoice | null, operation_key: string) => request<MembershipActionResult>(`/api/me/memberships/${id}/renew`, token, json("POST", { operation_key, ...(typeof choice === "number" ? { payment_method_id: choice } : choice === "apple_pay" ? { payment_method: choice } : {}) })),
  membershipChangePreview: (token: string, id: number, planId: number, branchId: number | null) => request<MembershipChangePreview>(`/api/me/memberships/${id}/change-preview?plan_id=${planId}${branchId ? `&branch_id=${branchId}` : ""}`, token),
  changeMembershipPlan: (token: string, id: number, planId: number, branchId: number | null, choice: PaymentChoice | null, operation_key: string) => request<MembershipActionResult>(`/api/me/memberships/${id}/change`, token, json("POST", { target_plan_id: planId, branch_id: branchId, operation_key, ...(typeof choice === "number" ? { payment_method_id: choice } : choice === "apple_pay" ? { payment_method: choice } : {}) })),
  cancelScheduledMembershipChange: (token: string, id: number) => request<void>(`/api/me/memberships/${id}/scheduled-change`, token, json("DELETE")),
  adminPayments: (token: string) =>
    request<PaymentRecord[]>("/api/admin/payments", token),
  // Week 13: admin payment dashboard
  adminPaymentStats: (token: string, days: number, tzOffsetMinutes: number) =>
    request<PaymentStats>(
      "/api/admin/payment-stats?days=" + days + "&tz_offset_minutes=" + tzOffsetMinutes,
      token,
    ),
};

export { ApiError };
