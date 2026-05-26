/** 全局隐私/演示模式：仅影响展示，不改变 API 提交的真实值。 */

const STORAGE_KEY = "zct-privacy-mode";

type Listener = () => void;

let privacyMode = false;
const listeners = new Set<Listener>();

function readStored(): boolean {
  if (typeof window === "undefined") return false;
  return localStorage.getItem(STORAGE_KEY) === "true";
}

export function initPrivacyMode(): boolean {
  privacyMode = readStored();
  return privacyMode;
}

export function getPrivacyMode(): boolean {
  return privacyMode;
}

export function setPrivacyMode(enabled: boolean): void {
  privacyMode = enabled;
  if (typeof window !== "undefined") {
    localStorage.setItem(STORAGE_KEY, String(enabled));
    document.documentElement.dataset.privacyMode = enabled ? "true" : "false";
  }
  listeners.forEach((listener) => listener());
}

export function subscribePrivacyMode(listener: Listener): () => void {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

export function maskCurrency(currency: string = "EUR"): string {
  const symbols: Record<string, string> = {
    EUR: "€",
    CNY: "¥",
    USD: "$",
    GBP: "£",
  };
  const symbol = symbols[currency] || currency;
  return `${symbol} ****.**`;
}

export function maskPct(): string {
  return "**.**%";
}

export function maskNumber(): string {
  return "****";
}

export function maskQuantity(): string {
  return "*.**";
}

export function maskWeight(): string {
  return "**.*%";
}

export function maskSecret(length = 10): string {
  return "•".repeat(Math.min(Math.max(length, 6), 16));
}

export function maskPhone(): string {
  return "+** **** ****";
}

export function maskText(text: string): string {
  if (!privacyMode || !text) return text;
  const trimmed = text.trim();
  if (!trimmed) return text;

  if (/%/.test(trimmed)) return maskWeight();
  if (/[€$¥£]/.test(trimmed)) return maskCurrency();
  if (/^[\d.,+\-/\s]+$/.test(trimmed)) return maskNumber();
  if (/^\+?\d[\d\s-]{6,}$/.test(trimmed)) return maskPhone();

  return maskSecret(trimmed.length);
}
