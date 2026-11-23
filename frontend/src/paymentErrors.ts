import { ApiError } from "./api";
import type { messages } from "./i18n";

type PaymentErrorLabels = Pick<typeof messages.en,
  | "networkError"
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
  "Select an active branch for this membership.": "errorSelectActiveBranch",
};

export function paymentErrorMessage(reason: unknown, labels: PaymentErrorLabels): string {
  if (!(reason instanceof ApiError)) return labels.networkError;
  return labels[localizedDetails[reason.message] ?? "networkError"];
}
