export type Role = "member" | "staff" | "admin";
export type Language = "en" | "ru" | "kk";
export type AuthMode = "login" | "register";

export interface User {
  id: number;
  name: string;
  email: string;
  role: Role;
  created_at: string | null;
  username?: string | null;
}

export interface GymClass {
  id: number;
  title: string;
  description: string;
  trainer: string;
  trainer_id?: number | null;
  class_type?: string | null;
  starts_at: string;
  ends_at?: string | null;
  duration_minutes: number;
  capacity: number;
  booked_count: number;
  remaining_capacity: number;
  location: string;
  price?: string | number;
}

export interface Trainer {
  id: number;
  full_name: string;
  specialization: string;
  experience: number;
  description: string | null;
  email?: string | null;
  phone?: string | null;
  created_at?: string | null;
}

export interface TrainerDraft {
  full_name: string;
  specialization: string;
  experience: number;
  description: string;
  email: string;
  phone: string;
}

export interface Booking {
  id: number;
  status: string;
  created_at: string | null;
  gym_class: GymClass;
}

// ---- Payment (Week 11, Gulnaz) ----
export type PaymentMethod = "card" | "kaspi" | "cash";
export type PaymentStatus = "unpaid" | "free" | "pending" | "paid" | "failed" | "refunded";

/** GET /api/me/payments - one active booking with its payment state */
export interface MyBookingPayment {
  booking_id: number;
  gym_class_id: number;
  class_title: string;
  starts_at: string;
  price: string; // Decimal from the backend arrives as a string, e.g. "3000.00"
  payment_status: PaymentStatus;
  paid_at: string | null;
}

/** POST /api/payments and GET /api/admin/payments */
export interface PaymentRecord {
  id: number;
  booking_id: number | null;
  member_name: string;
  member_email: string;
  class_title: string | null;
  amount: string;
  currency: string;
  method: PaymentMethod | null;
  status: PaymentStatus;
  created_at: string | null;
  paid_at: string | null;
}

export interface PaymentHistoryItem {
  id: number;
  booking_id: number | null;
  class_title: string | null;
  payment_date: string | null;
  amount: string;
  currency: string;
  method: PaymentMethod | string | null;
  status: string;
}

export type FeedbackCategory = "class" | "payment" | "account" | "technical" | "other";

export interface FeedbackDraft {
  category: FeedbackCategory;
  subject: string;
  message: string;
}

export interface FeedbackResult extends FeedbackDraft {
  id: number;
  status: string;
  created_at: string;
}

export interface AuthResult {
  access_token: string;
  token_type: string;
  user: User;
}

export interface ClassDraft {
  title: string;
  description: string;
  trainer: string;
  trainer_id: number | null;
  starts_at: string;
  duration_minutes: number;
  capacity: number;
  location: string;
  price: number;
}
