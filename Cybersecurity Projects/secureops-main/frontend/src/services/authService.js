import { api, unwrap } from './api';

export const authService = {
  login: (email, password) => api.post('/auth/login', { email, password }).then(unwrap),
  // Signing out needs only the refresh token, so it works after the access token expires.
  logout: (refresh_token) => api.post('/auth/logout', { refresh_token }).then(unwrap),
  changePassword: (current_password, new_password) =>
    api.post('/auth/change-password', { current_password, new_password }).then(unwrap),
  me: () => api.get('/users/me').then(unwrap)
};
