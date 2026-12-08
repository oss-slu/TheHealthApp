import { describe, expect, it } from 'vitest';
import { renderWithProviders, screen } from '../test/test-utils';
import { useAuthRequestError } from './useAuthRequestError';

const Message = ({ error }) => {
  const translateError = useAuthRequestError();
  return <p data-testid="message">{translateError(error)}</p>;
};

const messageFor = (error) => {
  const { unmount } = renderWithProviders(<Message error={error} />);
  const text = screen.getByTestId('message').textContent;
  unmount();
  return text;
};

const validationError = (details) => ({
  messageKey: 'errors:validation',
  status: 422,
  details,
});

describe('useAuthRequestError', () => {
  it('translates a mapped error key', () => {
    expect(messageFor({ messageKey: 'errors:invalidCredentials' })).toBe(
      'Incorrect username or password.'
    );
  });

  it('translates keys from other namespaces', () => {
    expect(
      messageFor({ messageKey: 'auth:errors.dateOfBirthInvalid' })
    ).toMatch(/between 13 and 120/);
  });

  it('names each invalid field once, in the order the server reported', () => {
    expect(
      messageFor(
        validationError([
          { loc: ['body', 'phone'] },
          { loc: ['body', 'username'] },
          { loc: ['body', 'phone'] },
        ])
      )
    ).toBe('Check these fields and try again: Phone, Username.');
  });

  it('falls back when no reported field is on the form', () => {
    expect(
      messageFor(
        validationError([{ loc: ['query', 'limit'] }, { loc: ['body', 'x'] }])
      )
    ).toBe('The request could not be processed.');
    expect(messageFor(validationError(undefined))).toBe(
      'The request could not be processed.'
    );
  });

  it.each([
    [
      'an error without a key',
      new Error('Missing authentication response data'),
    ],
    ['an unknown key', { messageKey: 'errors:notARealKey' }],
    ['a key without a namespace', { messageKey: 'SOMETHING_NEW' }],
  ])('uses the generic message for %s', (_label, error) => {
    expect(messageFor(error)).toBe('Something went wrong');
  });

  it('renders nothing when there is no error', () => {
    expect(messageFor(null)).toBe('');
  });
});
