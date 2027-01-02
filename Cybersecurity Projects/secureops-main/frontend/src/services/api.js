import axios from 'axios';
import { getStoredSession, useAuthStore } from '../store/authStore';

export const API_BASE_URL = import.meta.env.VITE_API_URL || 'http://127.0.0.1:8000/api/v1';

export const api = axios.create({
  baseURL: API_BASE_URL,
  headers: {
    'Content-Type': 'application/json'
  }
});

api.interceptors.request.use((config) => {
  const session = getStoredSession();
  if (session?.access_token) {
    config.headers.Authorization = `Bearer ${session.access_token}`;
  }
  return config;
});

// A 401 from these means the details sent were wrong, not that the session needs refreshing.
const NO_REFRESH = ['/auth/login', '/auth/logout', '/auth/refresh'];

let refreshing = null;

async function refreshSession(failedToken) {
  const session = getStoredSession();
  // Signed out, or another tab has already refreshed.
  if (!session?.refresh_token || session.access_token !== failedToken) return;
  try {
    const { data } = await api.post('/auth/refresh', { refresh_token: session.refresh_token });
    // Do not bring back a session that was signed out while waiting.
    if (getStoredSession()?.refresh_token === session.refresh_token) {
      useAuthStore.getState().setSession(data);
    }
  } catch (error) {
    if (error.response?.status !== 401) throw error; // server trouble is no reason to sign out
    if (getStoredSession()?.refresh_token === session.refresh_token) {
      useAuthStore.getState().clearSession();
    }
  }
}

// Each refresh token works once, so only one refresh may run at a time, in this tab or any other.
function refreshOnce(failedToken) {
  const run = () => refreshSession(failedToken);
  refreshing ??= (navigator.locks ? navigator.locks.request('secureops-refresh', run) : run()).finally(() => {
    refreshing = null;
  });
  return refreshing;
}

api.interceptors.response.use(
  (response) => response,
  async (error) => {
    const { config, response } = error;
    if (response?.status !== 401 || NO_REFRESH.includes(config.url)) throw error;
    if (config.retried) {
      useAuthStore.getState().clearSession();
      throw error;
    }
    try {
      await refreshOnce(config.headers.Authorization?.replace('Bearer ', ''));
    } catch {
      throw error;
    }
    if (!getStoredSession()?.access_token) throw error;
    return api({ ...config, retried: true });
  }
);

export function unwrap(response) {
  return response.data;
}
