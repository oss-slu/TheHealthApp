import apiClient from '../api/client';

const withJson = (payload) => JSON.parse(JSON.stringify(payload));

export const authService = {
  async login(credentials) {
    return apiClient.post('/auth/login', withJson(credentials), {
      suppressToast: true,
      _skipAuthRefresh: true,
    });
  },
  async signup(payload) {
    return apiClient.post('/auth/signup', withJson(payload), {
      suppressToast: true,
      _skipAuthRefresh: true,
    });
  },
  async forgotPassword(payload) {
    return apiClient.post('/auth/forgot-password', withJson(payload));
  },
  async logout() {
    return apiClient.post('/auth/logout', {}, { suppressToast: true });
  },
  async getCurrentUser(options = {}) {
    return apiClient.get('/users/me', options);
  },
  async exportOwnData(options = {}) {
    return apiClient.get('/users/me/data-export', options);
  },
  async updateProfile(payload) {
    return apiClient.patch('/users/me', withJson(payload), {
      suppressToast: true,
    });
  },
  async uploadProfilePhoto(file) {
    const formData = new FormData();
    formData.append('photo', file);
    return apiClient.post('/users/me/photo', formData, {
      headers: { 'Content-Type': 'multipart/form-data' },
      suppressToast: true,
    });
  },
};
