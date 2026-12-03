import type { PromoQuote } from "./api";

export function receiptAmountsFromPersistedPayment(
  paymentAmount: string | number,
  quote?: PromoQuote,
): { originalAmount: string | number; discountAmount?: string | number } {
  const paidCents = Math.round(Number(paymentAmount) * 100);
  if (!Number.isFinite(paidCents) || !quote) return { originalAmount: paymentAmount };

  const originalCents = Math.round(Number(quote.original) * 100);
  const discountCents = Math.round(Number(quote.discount) * 100);
  const quotedTotalCents = Math.round(Number(quote.total) * 100);
  if (
    discountCents > 0
    && paidCents === quotedTotalCents
    && originalCents - discountCents === quotedTotalCents
  ) {
    return { originalAmount: quote.original, discountAmount: quote.discount };
  }
  // The persisted charge is authoritative when the quote and charge disagree.
  return { originalAmount: paymentAmount };
}
