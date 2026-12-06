"use client";

import { usePathname, useRouter } from "next/navigation";
import { createContext, type ReactNode, useCallback, useContext, useEffect, useState } from "react";
import { ApiError, getMe, type Me, SIGNED_OUT_EVENT, signOut as clearToken } from "@/lib/api";
import { Loading } from "@/components/ui";

const PUBLIC_PATHS = ["/login"];

interface AuthState {
  me: Me | null;
  refresh: () => Promise<void>;
  signOut: () => void;
}

const AuthContext = createContext<AuthState>({ me: null, refresh: async () => {}, signOut: () => {} });

export function useAuth(): AuthState {
  return useContext(AuthContext);
}

/** Sends signed-out visitors to /login (D89). On servers without accounts it lets everyone through. */
export function AuthGate({ children }: { children: ReactNode }) {
  const pathname = usePathname();
  const router = useRouter();
  const [me, setMe] = useState<Me | null>(null);
  const [checked, setChecked] = useState(false);
  const isPublic = PUBLIC_PATHS.includes(pathname);

  const toLogin = useCallback(() => {
    setMe(null);
    if (!PUBLIC_PATHS.includes(window.location.pathname)) {
      const next = window.location.pathname + window.location.search;
      router.replace(`/login?next=${encodeURIComponent(next)}`);
    }
  }, [router]);

  const refresh = useCallback(async () => {
    try {
      setMe(await getMe());
    } catch (error) {
      if (error instanceof ApiError && error.status === 401) toLogin();
      else setMe(null); // the API is waking up or offline: pages show their own errors
    } finally {
      setChecked(true);
    }
  }, [toLogin]);

  useEffect(() => {
    void refresh();
  }, [refresh, pathname]);

  useEffect(() => {
    window.addEventListener(SIGNED_OUT_EVENT, toLogin);
    return () => window.removeEventListener(SIGNED_OUT_EVENT, toLogin);
  }, [toLogin]);

  const signOut = useCallback(() => {
    clearToken();
    setMe(null);
    router.replace("/login");
  }, [router]);

  return (
    <AuthContext.Provider value={{ me, refresh, signOut }}>
      {isPublic || checked ? children : <Loading label="Checking your session" />}
    </AuthContext.Provider>
  );
}
