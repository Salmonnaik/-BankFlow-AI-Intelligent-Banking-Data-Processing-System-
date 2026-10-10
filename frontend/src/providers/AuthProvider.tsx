import { useCallback, useEffect, useMemo, useState, type ReactNode } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { env } from "@/config/env";
import { demoAuth } from "@/demo/demoAuth";
import { tokenStorage, UNAUTHORIZED_EVENT } from "@/services/api";
import { authService } from "@/services/auth.service";
import type { LoginRequest, User } from "@/types";
import { can as roleCan } from "@/utils/permissions";
import { AuthContext, type AuthContextValue, type AuthStatus } from "./auth-context";

const loginRequest = (c: LoginRequest) => (env.demoMode ? demoAuth.login(c) : authService.login(c));
const fetchCurrentUser = (token: string) => (env.demoMode ? demoAuth.me(token) : authService.me());

export function AuthProvider({ children }: { children: ReactNode }) {
  const queryClient = useQueryClient();
  const [token, setToken] = useState<string | null>(() => tokenStorage.get());
  const [user, setUser] = useState<User | null>(null);
  const [status, setStatus] = useState<AuthStatus>(() => (tokenStorage.get() ? "loading" : "unauthenticated"));

  const clearSession = useCallback(() => {
    tokenStorage.clear();
    setToken(null);
    setUser(null);
    setStatus("unauthenticated");
    queryClient.clear();
  }, [queryClient]);

  // Restore the session after a page reload
  useEffect(() => {
    if (!token || user) return;
    let cancelled = false;
    fetchCurrentUser(token)
      .then((current) => {
        if (cancelled) return;
        setUser(current);
        setStatus("authenticated");
      })
      .catch(() => {
        if (!cancelled) clearSession();
      });
    return () => {
      cancelled = true;
    };
  }, [token, user, clearSession]);

  // Any 401 from the API signs the user out
  useEffect(() => {
    const handler = () => clearSession();
    window.addEventListener(UNAUTHORIZED_EVENT, handler);
    return () => window.removeEventListener(UNAUTHORIZED_EVENT, handler);
  }, [clearSession]);

  const login = useCallback(async (credentials: LoginRequest) => {
    const response = await loginRequest(credentials);
    tokenStorage.set(response.access_token);
    setToken(response.access_token);
    setUser(response.user);
    setStatus("authenticated");
  }, []);

  const value = useMemo<AuthContextValue>(
    () => ({
      user,
      token,
      status,
      login,
      logout: clearSession,
      hasRole: (...roles) => !!user && roles.includes(user.role),
      can: (permission) => roleCan(user?.role, permission),
    }),
    [user, token, status, login, clearSession],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}
