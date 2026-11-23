export type Role = "member" | "trainer" | "staff" | "admin";
export type Language = "en" | "ru" | "kk";
export type AuthMode = "login" | "register";

export interface User {
  id: number;
  name: string;
  email: string;
  role: Role;
  trainer_id?: number | null;
  created_at: string | null;
  username?: string | null;
  date_of_birth?: string | null;
  age?: number | null;
  phone_number?: string | null;
  gender?: string | null;
  is_active?: boolean;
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
  branch_id?: number | null;
  branch_name?: string | null;
  branch_address?: string | null;
  difficulty_level?: string | null;
  trainer_specialization?: string | null;
  exact_location?: string | null;
  what_to_bring?: string | null;
  class_rules?: string | null;
  cancellation_policy?: string | null;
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

export interface BookingHistoryItem extends Booking {
  booking_id: number;
}

// ---- Payment (Week 11, Gulnaz) ----
export type PaymentMethod = "card" | "kaspi" | "cash";
export type DemoPaymentBrand = "Visa";
export type PaymentChoice = number | "apple_pay";
export type PaymentStatus = "unpaid" | "free" | "pending" | "paid" | "failed" | "refunded";

/** GET /api/me/payments - one active booking with its payment state */
export interface MyBookingPayment {
  booking_id: number;
  payment_id?: number | null;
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
  member_name: string | null;
  member_email: string;
  class_title: string | null;
  amount: string;
  currency: string;
  // PostgreSQL stores the API method as an extensible string (including
  // localized demo brand labels); do not narrow responses to legacy SQLite values.
  method: string | null;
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
  membership_name?: string | null;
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

export interface AdminFeedbackResult extends FeedbackResult {
  user_id: number;
  user_name: string;
  user_email: string;
}

export interface AdminClassOccupancy {
  id: number;
  title: string;
  trainer: string;
  starts_at: string;
  capacity: number;
  booked_count: number;
  occupancy_percent: number;
}

export interface AdminOverviewData {
  total_users: number;
  users_by_role: Record<Role, number>;
  total_trainers: number;
  total_classes: number;
  active_bookings: number;
  cancelled_bookings: number;
  total_capacity: number;
  occupancy_percent: number;
  classes: AdminClassOccupancy[];
}

export type AttendanceStatus = "not_checked_in" | "attended" | "no_show";

export interface AttendanceParticipant {
  booking_id: number;
  member_name: string;
  status: AttendanceStatus;
  checked_in_at: string | null;
}

export interface TrainerClassSession {
  class_id: number;
  class_name: string;
  starts_at: string;
  ends_at: string | null;
  branch_id: number | null;
  branch_name: string | null;
  capacity: number;
  booked_count: number;
  available_seats: number;
  attended_count: number;
  can_view_check_in_code: boolean;
  participants: AttendanceParticipant[];
}

export interface TrainerDashboard {
  upcoming_classes: TrainerClassSession[];
  past_classes: TrainerClassSession[];
}

export interface TrainerCheckInCode {
  class_id: number;
  code: string;
  starts_at: string;
  expires_at: string;
}

export interface MemberAttendance {
  booking_id: number;
  class_id: number;
  class_name: string;
  starts_at: string;
  ends_at: string | null;
  branch_name: string | null;
  status: AttendanceStatus;
  checked_in_at: string | null;
  can_check_in: boolean;
}

export interface AttendanceCheckInResult {
  booking_id: number;
  status: "attended";
  checked_in_at: string;
}

export interface AdminBookingRecord {
  id: number;
  status: "booked" | "cancelled";
  created_at: string;
  member_name: string;
  member_email: string;
  class_title: string;
  class_starts_at: string;
  trainer: string;
}

export type NotificationKind = "booking_confirmed" | "booking_cancelled" | "payment_confirmed" | "class_changed" | "other";

export interface AppNotification {
  id: number;
  kind: NotificationKind;
  class_title: string;
  class_starts_at: string | null;
  amount: string | number | null;
  is_read: boolean;
  created_at: string | null;
  title?: string;
  message?: string;
}

export interface GuestPass {
  id: number;
  status: "active" | "redeemed" | "expired";
  created_at: string;
  expires_at: string;
  redeemed_at: string | null;
  code: string | null;
}

export interface GuestPassRedemption {
  status: "redeemed";
  redeemed_at: string;
}

export interface ClassReview {
  id: number;
  class_id: number;
  member_name: string;
  rating: number;
  comment: string;
  created_at: string;
  updated_at: string;
}

export interface ReviewableClass {
  booking_id: number;
  gym_class: GymClass;
  review: ClassReview | null;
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
  branch_id: number | null;
  class_type: string;
  difficulty_level: string;
  exact_location: string;
  what_to_bring: string;
  class_rules: string;
  cancellation_policy: string;
}

export interface Branch {
  id: number;
  branch_name: string;
  description: string | null;
  address: string | null;
  city: string | null;
  phone: string | null;
  opening_hours: string | null;
  facilities: string[];
  is_active: boolean;
  created_at: string | null;
}

export type MembershipScope = "single_branch" | "all_branches";
export interface MembershipPlan {
  id: number;
  plan_name: string;
  description: string | null;
  price: string;
  duration_months: number;
  access_scope: MembershipScope;
  is_active: boolean;
  created_at: string | null;
}

export interface Membership {
  id: number;
  plan_id: number;
  plan_name: string;
  price: string;
  duration_months: number;
  access_scope: MembershipScope;
  branch_id: number | null;
  branch_name: string | null;
  start_date: string | null;
  end_date: string | null;
  status: "pending" | "active" | "expired" | "cancelled";
  payment_id: number | null;
}

export interface SavedPaymentMethod {
  id: number;
  provider: string;
  brand: string | null;
  last4: string | null;
  is_active: boolean;
  created_at: string | null;
}

export interface RegistrationDraft {
  name: string;
  email: string;
  password: string;
  date_of_birth: string;
  phone_number: string;
  gender: string;
  terms_accepted: boolean;
  privacy_accepted: boolean;
  marketing_opt_in: boolean;
}
