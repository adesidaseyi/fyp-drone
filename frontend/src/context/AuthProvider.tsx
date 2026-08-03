import { createContext, useCallback, useContext, useState, type ReactNode } from "react";
import { getMe, login as loginRequest, logout as logoutRequest } from "../reactlib/api";
import type { Role } from "../types/contracts";

interface AuthValue {
  token: string | null;
  username: string | null;
  role: Role | null;
  login: (username: string, password: string) => Promise<void>;
  logout: () => void;
}

const AuthContext = createContext<AuthValue | null>(null);

/**
 * Holds the session token **in memory only** — not localStorage, not a
 * cookie. A page refresh means logging in again, which is an acceptable
 * trade-off for the simplicity it buys (no cross-origin cookie handling
 * between the :5173 frontend and :8000 backend, no persistent token sitting
 * in storage for XSS to find).
 */
export function AuthProvider({ children }: { children: ReactNode }) {
  const [token, setToken] = useState<string | null>(null);
  const [username, setUsername] = useState<string | null>(null);
  const [role, setRole] = useState<Role | null>(null);

  const login = useCallback(async (usernameInput: string, password: string) => {
    const { token: newToken } = await loginRequest(usernameInput, password);
    const me = await getMe(newToken);
    setToken(newToken);
    setUsername(me.username);
    setRole(me.role);
  }, []);

  const logout = useCallback(() => {
    if (token) logoutRequest(token).catch(() => {});
    setToken(null);
    setUsername(null);
    setRole(null);
  }, [token]);

  const value: AuthValue = { token, username, role, login, logout };

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthValue {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used within an AuthProvider");
  return ctx;
}
