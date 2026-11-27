import type { AppPage } from "./AppLayout";
import type { Role } from "./types";

const publicPages: AppPage[] = ["dashboard", "classes", "branches", "trainers", "recovery"];

export function canAccessPageForRole(role: Role | null, page: AppPage): boolean {
  if (page === "dashboard") return true;
  if (role === "trainer") {
    return page === "profile" || page === "notifications" || page === "support";
  }
  if (publicPages.includes(page)) return true;
  if (!role) return false;

  if (page === "profile" || page === "notifications" || page === "support") return true;
  if (page === "bookings" || page === "payments" || page === "reviews" || page === "checkout") {
    return role === "member";
  }
  if (page === "memberships") return true;
  if (page === "guestPass") return role === "member" || role === "staff" || role === "admin";
  if (page === "manageClasses") return role === "staff" || role === "admin";
  // Trainers use the same journal as their dashboard.
  if (page === "attendance") return role === "admin";
  if (page === "users" || page === "adminBookings" || page === "adminPayments") return role === "admin";
  return false;
}
