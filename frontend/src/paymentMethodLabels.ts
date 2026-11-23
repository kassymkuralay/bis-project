import type { messages } from "./i18n";

type PaymentLabels = Pick<typeof messages.en, "visa" | "mastercard" | "kaspi" | "applePay" | "paymentCard">;

export function isVisaPaymentMethod(method: { brand: string | null }): boolean {
  return method.brand === "Visa" || method.brand === "Visa (Demo)";
}

export function demoPaymentMethodLabel(brand: string | null, labels: PaymentLabels): string {
  if (brand === "Visa" || brand === "Visa (Demo)") return labels.visa;
  if (brand === "Mastercard" || brand === "Mastercard (Demo)") return labels.mastercard;
  if (brand === "Kaspi" || brand === "Kaspi (Demo)") return labels.kaspi;
  if (brand === "Apple Pay") return labels.applePay;
  return brand || labels.paymentCard;
}

export function savedPaymentMethodLabel(brand: string | null, last4: string | null, labels: PaymentLabels): string {
  const name = demoPaymentMethodLabel(brand, labels);
  return last4 ? name + " •••• " + last4 : name;
}
