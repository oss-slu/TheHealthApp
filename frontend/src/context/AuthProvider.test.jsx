import { useContext } from 'react';
import { act, render } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { AuthProvider } from './AuthProvider';
import { AuthContext } from './AuthContext';
import { authService } from '../services/authService';
import { authStorage } from '../lib/authStorage';

vi.mock('../services/authService', () => ({
  authService: {
    login: vi.fn(),
    signup: vi.fn(),
    updateProfile: vi.fn(),
    uploadProfilePhoto: vi.fn(),
    getCurrentUser: vi.fn(),
    logout: vi.fn(),
  },
}));

vi.mock('../services/consentService', () => ({
  consentService: {
    getStatus: vi.fn().mockResolvedValue({ consent_given: true }),
  },
}));

const renderAuth = () => {
  const auth = {};
  const Capture = () => {
    Object.assign(auth, useContext(AuthContext));
    return null;
  };
  render(
    <AuthProvider>
      <Capture />
    </AuthProvider>
  );
  return auth;
};

const user = { username: 'jane', name: 'Jane' };
const session = {
  user,
  tokens: { access_token: 'access', refresh_token: 'refresh' },
};

describe('AuthProvider incomplete responses', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    authStorage.clear();
  });

  it.each([
    ['login', 'no tokens', { user }],
    ['login', 'no user', { tokens: session.tokens }],
    ['signup', 'no tokens', { user }],
    ['signup', 'an empty body', undefined],
  ])(
    'rejects a %s response with %s and keeps the user signed out',
    async (method, _label, response) => {
      authService[method].mockResolvedValueOnce(response);
      const auth = renderAuth();

      await act(async () => {
        await expect(auth[method]({})).rejects.toThrow(
          'Missing authentication response data'
        );
      });

      expect(authStorage.getAccessToken()).toBeFalsy();
      expect(authStorage.getUser()).toBeFalsy();
    }
  );

  it('stores a complete login response', async () => {
    authService.login.mockResolvedValueOnce(session);
    const auth = renderAuth();

    await act(async () => {
      await expect(auth.login({})).resolves.toEqual(user);
    });

    expect(authStorage.getAccessToken()).toBe('access');
  });

  it.each(['updateProfile', 'uploadProfilePhoto'])(
    'keeps the stored user when %s returns no user',
    async (method) => {
      authStorage.setSession(session);
      authService.getCurrentUser.mockResolvedValueOnce(user);
      authService[method].mockResolvedValueOnce({});
      const auth = renderAuth();
      // Let the signed-in session finish loading.
      await act(async () => {});

      await act(async () => {
        await expect(auth[method]({})).rejects.toThrow(
          'Missing profile response data'
        );
      });

      expect(authStorage.getUser()).toEqual(user);
    }
  );
});
