const STORAGE_KEY = "astraea-auth-token";

export function defaultDevToken(): string {
  return process.env.NEXT_PUBLIC_DEV_AUTH_TOKEN || "dev-session-user";
}

export function getStoredToken(): string | null {
  if (typeof window === "undefined") {
    return null;
  }
  return window.localStorage.getItem(STORAGE_KEY);
}

export function setStoredToken(token: string): void {
  window.localStorage.setItem(STORAGE_KEY, token);
}

export function clearStoredToken(): void {
  window.localStorage.removeItem(STORAGE_KEY);
}
