import { beforeEach, describe, expect, it, vi } from 'vitest';
import apiClient from './client';
import { showErrorToast } from '../lib/toast';

vi.mock('../lib/toast', () => ({
  showErrorToast: vi.fn(),
  showSuccessToast: vi.fn(),
}));

// An adapter that fails the way axios does when no response arrives.
const failWith = (code) => (config) =>
  Promise.reject(Object.assign(new Error(code), { code, config, request: {} }));

describe('apiClient without a server response', () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it.each([
    ['ERR_NETWORK', 'errors:network'],
    ['ECONNABORTED', 'errors:timeout'],
  ])(
    'shows one %s toast and rejects with the mapped error',
    async (code, key) => {
      await expect(
        apiClient.get('/anything', { adapter: failWith(code) })
      ).rejects.toMatchObject({ messageKey: key });

      expect(showErrorToast).toHaveBeenCalledTimes(1);
      expect(showErrorToast).toHaveBeenCalledWith(key);
    }
  );

  it('leaves the message to the form when the request suppresses toasts', async () => {
    await expect(
      apiClient.post(
        '/auth/login',
        {},
        { adapter: failWith('ERR_NETWORK'), suppressToast: true }
      )
    ).rejects.toMatchObject({ messageKey: 'errors:network' });

    expect(showErrorToast).not.toHaveBeenCalled();
  });
});
