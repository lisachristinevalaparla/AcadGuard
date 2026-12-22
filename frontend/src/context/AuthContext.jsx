import { createContext, useCallback, useContext, useEffect, useState } from "react";
import { TOKEN_KEY, api, setUnauthorizedHandler } from "../api/client";

const AuthContext = createContext(null);

export function AuthProvider({ children }) {
  const [user, setUser] = useState(null);
  const [loading, setLoading] = useState(true);

  const logout = useCallback(() => {
    localStorage.removeItem(TOKEN_KEY);
    setUser(null);
  }, []);

  useEffect(() => {
    setUnauthorizedHandler(logout);
    return () => setUnauthorizedHandler(null);
  }, [logout]);

  useEffect(() => {
    const token = localStorage.getItem(TOKEN_KEY);
    if (!token) {
      setLoading(false);
      return;
    }
    api
      .getMe()
      .then((profile) => {
        setUser(profile);
      })
      .catch(() => {
        logout();
      })
      .finally(() => setLoading(false));
  }, [logout]);

  const login = async (identifier, password) => {
    const resp = await api.login({ identifier, password });
    localStorage.setItem(TOKEN_KEY, resp.access_token);
    setUser(resp.user);
    return resp.user;
  };

  const signup = async (payload) => {
    const resp = await api.signup(payload);
    localStorage.setItem(TOKEN_KEY, resp.access_token);
    setUser(resp.user);
    return resp.user;
  };

  const updateProfile = async (payload) => {
    const updated = await api.updateProfile(payload);
    setUser(updated);
    return updated;
  };

  return (
    <AuthContext.Provider
      value={{
        user,
        loading,
        login,
        signup,
        logout,
        updateProfile,
      }}
    >
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth() {
  const ctx = useContext(AuthContext);
  if (!ctx) {
    throw new Error("useAuth must be used inside AuthProvider");
  }
  return ctx;
}
