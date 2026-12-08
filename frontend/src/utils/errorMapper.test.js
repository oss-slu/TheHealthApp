import { describe, expect, it } from 'vitest';
import { mapApiError } from './errorMapper';

const httpError = (status, error = {}) => ({
  response: { status, data: { error } },
});

describe('mapApiError', () => {
  describe('when the backend did not respond', () => {
    it.each([
      ['a timeout', { code: 'ECONNABORTED', request: {} }, 'errors:timeout'],
      [
        'an expired socket',
        { code: 'ETIMEDOUT', request: {} },
        'errors:timeout',
      ],
      [
        'a lost connection',
        { code: 'ERR_NETWORK', request: {} },
        'errors:network',
      ],
      ['a request with no response', { request: {} }, 'errors:network'],
      ['an error before sending', {}, 'errors:generic'],
    ])('maps %s', (_label, error, messageKey) => {
      expect(mapApiError(error)).toMatchObject({ messageKey });
      expect(mapApiError(error).status).toBeUndefined();
    });
  });

  it('maps incorrect login credentials', () => {
    expect(
      mapApiError(httpError(401, { message: 'Incorrect username or password' }))
    ).toMatchObject({ messageKey: 'errors:invalidCredentials', status: 401 });
  });

  it.each([
    [
      'DUPLICATE_USERNAME',
      'Username is already in use',
      'errors:usernameExists',
    ],
    ['HTTP_ERROR', 'Username already exists', 'errors:usernameExists'],
    ['DUPLICATE_PHONE', 'Phone number is already in use', 'errors:phoneExists'],
  ])('maps a %s conflict', (code, message, messageKey) => {
    expect(mapApiError(httpError(409, { code, message }))).toMatchObject({
      messageKey,
      status: 409,
    });
  });

  it('keeps validation details so forms can name the fields', () => {
    const details = [{ loc: ['body', 'phone'], msg: 'Invalid phone' }];
    expect(mapApiError(httpError(422, { details }))).toMatchObject({
      messageKey: 'errors:validation',
      status: 422,
      details,
    });
  });

  it('never uses a backend error code as a translation key', () => {
    expect(
      mapApiError(httpError(418, { code: 'SOMETHING_NEW', message: 'Teapot' }))
    ).toMatchObject({ messageKey: 'errors:generic', status: 418 });
  });
});
