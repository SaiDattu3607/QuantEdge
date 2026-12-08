import {
  useCallback,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from "react";
import {
  ApiError,
  api,
  SESSION_EXPIRED_EVENT,
  setAccessToken,
} from "../api/client";
import type { User } from "../types";
import { AuthContext } from "./AuthContext";

const TOKEN_KEY = "quantedge.access-token";

function readStoredToken(): string | null {
  const token = window.sessionStorage.getItem(TOKEN_KEY);
  setAccessToken(token);
  return token;
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const [token, setToken] = useState<string | null>(readStoredToken);
  const [user, setUser] = useState<User | null>(null);
  const [loading, setLoading] = useState(() => Boolean(window.sessionStorage.getItem(TOKEN_KEY)));
  const [sessionError, setSessionError] = useState("");
  const [retryCount, setRetryCount] = useState(0);

  useEffect(() => {
    if (!token) {
      return;
    }

    let active = true;
    api
      .me()
      .then((authenticatedUser) => {
        if (active) {
          setUser(authenticatedUser);
        }
      })
      .catch((reason: unknown) => {
        if (active) {
          setUser(null);
          if (reason instanceof ApiError && [401, 403].includes(reason.status)) {
            window.sessionStorage.removeItem(TOKEN_KEY);
            setAccessToken(null);
            setToken(null);
          } else {
            setSessionError(
              reason instanceof ApiError
                ? reason.message
                : "Could not verify your session. Check the API connection and retry.",
            );
          }
        }
      })
      .finally(() => {
        if (active) {
          setLoading(false);
        }
      });

    return () => {
      active = false;
    };
  }, [retryCount, token]);

  const login = useCallback(async (email: string, password: string) => {
    const tokenResponse = await api.login(email, password);
    window.sessionStorage.setItem(TOKEN_KEY, tokenResponse.access_token);
    setAccessToken(tokenResponse.access_token);
    setSessionError("");
    setLoading(true);
    setToken(tokenResponse.access_token);
  }, []);

  const register = useCallback(async (email: string, password: string) => {
    await api.register(email, password);
    await login(email, password);
  }, [login]);

  const logout = useCallback(() => {
    window.sessionStorage.removeItem(TOKEN_KEY);
    setAccessToken(null);
    setToken(null);
    setUser(null);
    setSessionError("");
    setLoading(false);
  }, []);
  const retrySession = useCallback(() => {
    setSessionError("");
    setLoading(true);
    setRetryCount((current) => current + 1);
  }, []);

  useEffect(() => {
    window.addEventListener(SESSION_EXPIRED_EVENT, logout);
    return () => window.removeEventListener(SESSION_EXPIRED_EVENT, logout);
  }, [logout]);

  const value = useMemo(
    () => ({ user, loading, sessionError, login, register, logout, retrySession }),
    [user, loading, sessionError, login, register, logout, retrySession],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}
