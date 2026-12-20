import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from 'react';
import type { Identity } from './api/access';
import { classroomApi } from './api/classroom';

export type AuthModalTab = 'code_login' | 'pwd_login' | 'register' | 'reset_pwd' | 'security';

type State = {
  identity: Identity | null;
  userId: string;
  loading: boolean;
  error: string;
  refresh: () => Promise<Identity | null>;
  logout: () => Promise<void>;
  authModalOpen: boolean;
  authModalTab: AuthModalTab;
  authPromptHint: string;
  openAuthModal: (tab?: AuthModalTab, hint?: string, onAuthenticated?: () => void) => void;
  closeAuthModal: () => void;
  completeAuthSuccess: () => Promise<void>;
  requireAuth: (hint: string, action: () => void) => void;
};

const Context = createContext<State | null>(null);

export function IdentityProvider({ children }: { children: ReactNode }) {
  const [identity, setIdentity] = useState<Identity | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [authModalOpen, setAuthModalOpen] = useState(false);
  const [authModalTab, setAuthModalTab] = useState<AuthModalTab>('code_login');
  const [authPromptHint, setAuthPromptHint] = useState('');
  const pendingCallbackRef = useRef<(() => void) | null>(null);

  const refresh = useCallback(async (): Promise<Identity | null> => {
    setError('');
    try {
      const res = await fetch('/api/v1/identity', { cache: 'no-store' });
      if (res.status === 401) {
        setIdentity(null);
        return null;
      }
      if (!res.ok) throw new Error('暂时无法读取账号状态，请稍后重试。');
      const data = (await res.json()) as Identity;
      setIdentity(data);
      return data;
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
      return null;
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void refresh();
    const end = () => setIdentity(null);
    const onFocus = () => {
      void refresh();
    };
    window.addEventListener('session-ended', end);
    window.addEventListener('focus', onFocus);
    return () => {
      window.removeEventListener('session-ended', end);
      window.removeEventListener('focus', onFocus);
    };
  }, [refresh]);

  const openAuthModal = useCallback(
    (tab: AuthModalTab = 'code_login', hint = '', onAuthenticated?: () => void) => {
      setAuthModalTab(tab);
      setAuthPromptHint(hint);
      pendingCallbackRef.current = onAuthenticated ?? null;
      setAuthModalOpen(true);
    },
    [],
  );

  const closeAuthModal = useCallback(() => {
    setAuthModalOpen(false);
    setAuthPromptHint('');
    pendingCallbackRef.current = null;
  }, []);

  const completeAuthSuccess = useCallback(async () => {
    const nextUser = await refresh();
    if (nextUser) {
      setAuthModalOpen(false);
      setAuthPromptHint('');
      const cb = pendingCallbackRef.current;
      pendingCallbackRef.current = null;
      if (cb) {
        setTimeout(() => cb(), 40);
      }
    }
  }, [refresh]);

  const requireAuth = useCallback(
    (hint: string, action: () => void) => {
      if (identity) {
        action();
        return;
      }
      openAuthModal('code_login', hint, action);
    },
    [identity, openAuthModal],
  );

  async function logout() {
    await classroomApi('/account/logout', {});
    setIdentity(null);
    window.location.assign('/');
  }

  return (
    <Context.Provider
      value={{
        identity,
        userId: identity?.id || '',
        loading,
        error,
        refresh,
        logout,
        authModalOpen,
        authModalTab,
        authPromptHint,
        openAuthModal,
        closeAuthModal,
        completeAuthSuccess,
        requireAuth,
      }}
    >
      {children}
    </Context.Provider>
  );
}

export function useIdentity() {
  const value = useContext(Context);
  if (!value) throw Error('IdentityProvider missing');
  return value;
}
