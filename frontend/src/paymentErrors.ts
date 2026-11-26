import { ApiError } from "./api";
import type { messages } from "./i18n";

type PaymentErrorLabels = Pick<typeof messages.en,
  | "networkError"
  | "featureMigrationRequired"
  | "noSavedDemoMethods"
  | "errorPaymentMethodNotFound"
  | "errorPaymentMethodUnsupported"
  | "errorAlreadyBooked"
  | "errorClassFull"
  | "errorBookingAlreadyPaid"
  | "errorOnlyActiveBooking"
  | "errorPaymentNotNeeded"
  | "errorPendingPaymentCancel"
  | "errorMembershipAlreadyActive"
  | "errorSelectActiveBranch"
  | "errorMembershipPlanUnavailable"
  | "errorMembershipInvalidState"
  | "errorMembershipPlanChangePending"
  | "errorMembershipRequestConflict"
  | "errorMembershipPlanSame"
  | "errorMembershipMustReactivate"
  | "errorMembershipExpired"
  | "errorSecureCheckoutRequired"
>;

const localizedDetails: Record<string, keyof PaymentErrorLabels> = {
  "Select a saved Demo payment method.": "noSavedDemoMethods",
  "This saved demo payment method could not be found.": "errorPaymentMethodNotFound",
  "This saved payment method could not be found.": "errorPaymentMethodNotFound",
  "This saved demo payment method is not supported.": "errorPaymentMethodUnsupported",
  "You already booked this class.": "errorAlreadyBooked",
  "This class is full.": "errorClassFull",
  "This booking already has a successful payment.": "errorBookingAlreadyPaid",
  "This booking is already paid.": "errorBookingAlreadyPaid",
  "Only an active booking can be paid.": "errorOnlyActiveBooking",
  "This class does not require individual payment.": "errorPaymentNotNeeded",
  "This class is free. No payment is needed.": "errorPaymentNotNeeded",
  "Cancel the old pending checkout before starting a demo payment.": "errorPendingPaymentCancel",
  "You already have a pending or active membership for this access scope.": "errorMembershipAlreadyActive",
  "You already have a pending or active membership.": "errorMembershipAlreadyActive",
  "Select an active branch for this membership.": "errorSelectActiveBranch",
  "This membership plan is unavailable.": "errorMembershipPlanUnavailable",
  "Choose Visa or Apple Pay.": "noSavedDemoMethods",
  "This purchase request key was already used.": "errorMembershipRequestConflict",
  "The saved membership purchase is unavailable.": "errorMembershipRequestConflict",
  "Only an unexpired membership can be cancelled.": "errorMembershipInvalidState",
  "An expired membership must be purchased again.": "errorMembershipExpired",
  "This membership cannot be renewed.": "errorMembershipInvalidState",
  "Cancel the scheduled plan change before renewing.": "errorMembershipPlanChangePending",
  "Membership plan information is unavailable.": "errorMembershipRequestConflict",
  "This renewal could not be completed safely.": "errorMembershipRequestConflict",
  "Reactivate the membership before changing its plan.": "errorMembershipMustReactivate",
  "A plan change is already scheduled.": "errorMembershipPlanChangePending",
  "This is already your current membership plan.": "errorMembershipPlanSame",
  "Only a current, unexpired membership can change plans.": "errorMembershipInvalidState",
  "The membership changed while this request was being processed.": "errorMembershipRequestConflict",
  "There is no scheduled plan change to cancel.": "errorMembershipPlanChangePending",
  "Use secure checkout before booking this paid class.": "errorSecureCheckoutRequired",
  "This feature is unavailable until its approved additive database migration is applied.": "featureMigrationRequired",
};

export function paymentErrorMessage(reason: unknown, labels: PaymentErrorLabels): string {
  if (!(reason instanceof ApiError)) return labels.networkError;
  return labels[localizedDetails[reason.message] ?? "networkError"];
}
