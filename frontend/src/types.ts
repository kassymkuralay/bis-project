export type Role = "member" | "staff" | "admin";
export type Language = "en" | "ru" | "kk";

export interface User {
  id: number;
  name: string;
  email: string;
  role: Role;
  created_at: string;
}

export interface GymClass {
  id: number;
  title: string;
  description: string;
  trainer: string;
  trainer_id?: number | null;
  starts_at: string;
  duration_minutes: number;
  capacity: number;
  booked_count: number;
  remaining_capacity: number;
  location: string;
}

export interface Trainer {
  id: number;
  full_name: string;
  specialization: string;
  experience: number;
  description: string | null;
}

export interface TrainerDraft {
  full_name: string;
  specialization: string;
  experience: number;
  description: string;
}

export interface Booking {
  id: number;
  status: string;
  created_at: string;
  gym_class: GymClass;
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
}

