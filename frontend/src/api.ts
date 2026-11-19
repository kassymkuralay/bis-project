import type {
  AuthResult,
  Booking,
  ClassDraft,
  FeedbackDraft,
  FeedbackResult,
  GymClass,
  MyBookingPayment,
  PaymentMethod,
  PaymentHistoryItem,
  PaymentRecord,
  Role,
  Trainer,
  TrainerDraft,
  User,
} from "./types";

const API_ROOT = import.meta.env.VITE_API_URL ?? "http://localhost:8000";

class ApiError extends Error {}

async function request<T>(
  path: string,
  token?: string,
  init: RequestInit = {},
): Promise<T> {
  const headers = new Headers(init.headers);
  if (init.body) headers.set("Content-Type", "application/json");
  if (token) headers.set("Authorization", "Bearer " + token);
  const response = await fetch(API_ROOT + path, { ...init, headers });
  if (response.status === 204) return undefined as T;
  const data: unknown = await response.json().catch(() => null);
  if (!response.ok) {
    let message = "Something went wrong. Please try again.";
    if (data && typeof data === "object" && "detail" in data) {
      const detail = (data as { detail: unknown }).detail;
      if (typeof detail === "string") message = detail;
      else if (Array.isArray(detail) && detail[0] && "msg" in detail[0]) {
        message = String(detail[0].msg).replace("Value error, ", "");
      }
    }
    throw new ApiError(message);
  }
  return data as T;
}

const json = (method: string, body?: unknown): RequestInit => ({
  method,
  ...(body === undefined ? {} : { body: JSON.stringify(body) }),
});

export const api = {
  login: (email: string, password: string) =>
    request<AuthResult>("/api/auth/login", undefined, json("POST", { email, password })),
  register: (name: string, email: string, password: string) =>
    request<AuthResult>(
      "/api/auth/register",
      undefined,
      json("POST", { name, email, password }),
    ),
  me: (token: string) => request<User>("/api/auth/me", token),
  updateProfile: (token: string, values: { name: string; email: string }) =>
    request<User>("/api/auth/me", token, json("PATCH", values)),
  changePassword: (token: string, current_password: string, new_password: string) =>
    request<void>("/api/auth/change-password", token, json("POST", { current_password, new_password })),
  deactivateAccount: (token: string, current_password: string) =>
    request<void>("/api/auth/deactivate", token, json("POST", { current_password })),
  submitFeedback: (token: string, draft: FeedbackDraft) =>
    request<FeedbackResult>("/api/feedback", token, json("POST", draft)),
  myFeedback: (token: string) => request<FeedbackResult[]>("/api/feedback/me", token),
  logout: (token: string) => request<void>("/api/auth/logout", token, json("POST")),
  classes: (search = "") =>
    request<GymClass[]>("/api/classes?search=" + encodeURIComponent(search)),
  classDetails: (classId: number) => request<GymClass>("/api/classes/" + classId),
  trainers: () => request<Trainer[]>("/api/trainers"),
  createTrainer: (token: string, draft: TrainerDraft) =>
    request<Trainer>("/api/trainers", token, json("POST", draft)),
  updateTrainer: (token: string, trainerId: number, draft: TrainerDraft) =>
    request<Trainer>("/api/trainers/" + trainerId, token, json("PATCH", draft)),
  deleteTrainer: (token: string, trainerId: number) =>
    request<void>("/api/trainers/" + trainerId, token, json("DELETE")),
  book: (token: string, classId: number) =>
    request<Booking>("/api/classes/" + classId + "/book", token, json("POST")),
  cancel: (token: string, classId: number) =>
    request<void>("/api/classes/" + classId + "/booking", token, json("DELETE")),
  bookings: (token: string) => request<Booking[]>("/api/me/bookings", token),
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
    values: { name: string; email: string; password: string; role: Role },
  ) => request<User>("/api/admin/users", token, json("POST", values)),
  updateUserRole: (token: string, userId: number, role: Role) =>
    request<User>("/api/admin/users/" + userId, token, json("PATCH", { role })),
  deleteUser: (token: string, userId: number) =>
    request<void>("/api/admin/users/" + userId, token, json("DELETE")),
  // ---- Payment (Week 11, Gulnaz) ----
  myPayments: (token: string) =>
    request<MyBookingPayment[]>("/api/me/payments", token),
  paymentHistory: (token: string) =>
    request<PaymentHistoryItem[]>("/api/me/payment-history", token),
  pay: (token: string, bookingId: number, method: PaymentMethod) =>
    request<PaymentRecord>(
      "/api/payments",
      token,
      json("POST", { booking_id: bookingId, method }),
    ),
  adminPayments: (token: string) =>
    request<PaymentRecord[]>("/api/admin/payments", token),
};

export { ApiError };
