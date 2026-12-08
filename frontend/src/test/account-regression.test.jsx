// Issue #165: account data-quality and onboarding regression coverage.
//
// Signup date-of-birth and phone normalization are covered in
// pages/auth/Signup.test.jsx and utils/*.test.js. This file covers profile
// updates (including legacy users created before date of birth was collected)
// and that account validation messages are localized.
import {
  afterAll,
  beforeAll,
  beforeEach,
  describe,
  expect,
  it,
  vi,
} from 'vitest';
import {
  createAuthenticatedContext,
  renderWithProviders,
  screen,
  userEvent,
  waitFor,
} from './test-utils';
import Account from '../pages/settings/Account';
import { showSuccessToast } from '../lib/toast.js';
import { formatDateForInput } from '../utils/dateOfBirth';
import { mapApiError } from '../utils/errorMapper';
import authAr from '../../public/locales/ar/auth.json';
import errorsAr from '../../public/locales/ar/errors.json';

vi.mock('../lib/toast.js', () => ({
  showSuccessToast: vi.fn(),
  showErrorToast: vi.fn(),
}));

vi.mock('../services/authService', () => ({
  authService: { exportOwnData: vi.fn() },
}));

// Connected-apps behaviour is covered in ConnectedHealthApps.test.jsx.
vi.mock('../services/integrationService', () => ({
  integrationService: {
    listConnections: vi.fn().mockResolvedValue([]),
    disconnect: vi.fn(),
    deleteImportedData: vi.fn(),
  },
}));

const LOCALES = ['en', 'es', 'hi', 'ar', 'zh'];
const localeFiles = import.meta.glob('../../public/locales/*/*.json', {
  eager: true,
  import: 'default',
});
const localeFile = (lang, ns) =>
  localeFiles[`../../public/locales/${lang}/${ns}.json`];

const currentUser = {
  username: 'testuser',
  name: 'Test User',
  date_of_birth: '1990-05-15',
  age: 36,
  phone: '+15551234567',
  consent_given: true,
  data_usage: true,
  consent_version: 'v1.0',
};

// Created before date of birth was collected: age only.
const legacyUser = { ...currentUser, date_of_birth: null, age: 45 };

const renderAccount = (
  user,
  updateProfile = vi.fn().mockResolvedValue(user),
  options = {}
) => {
  const authContext = createAuthenticatedContext({ user, updateProfile });
  renderWithProviders(<Account />, { authContext, ...options });
  return { updateProfile };
};

// The save button label may not be translated in the test resources; find it by type.
const submitButton = () =>
  screen.getAllByRole('button').find((button) => button.type === 'submit');

const twelveYearsAgo = () => {
  const date = new Date();
  date.setFullYear(date.getFullYear() - 12);
  return formatDateForInput(date);
};

beforeAll(() => {
  // Load the real Arabic strings so localization checks use shipped text.
  const { i18n, unmount } = renderWithProviders(<div />);
  i18n.addResourceBundle('ar', 'auth', authAr, true, true);
  i18n.addResourceBundle('ar', 'errors', errorsAr, true, true);
  unmount();
});

afterAll(() => {
  document.documentElement.dir = 'ltr';
});

beforeEach(() => {
  vi.clearAllMocks();
});

describe('Account profile updates', () => {
  it('saves trimmed name and phone together with the date of birth', async () => {
    const user = userEvent.setup();
    const { updateProfile } = renderAccount(currentUser);

    const name = screen.getByLabelText('Full name');
    const phone = screen.getByLabelText('Phone');
    expect(screen.getByLabelText('Date of birth')).toHaveValue('1990-05-15');

    await user.clear(name);
    await user.type(name, '  New Name  ');
    await user.clear(phone);
    await user.type(phone, ' (555) 987-6543 ');
    await user.click(screen.getByRole('button', { name: 'Save changes' }));

    await waitFor(() => expect(showSuccessToast).toHaveBeenCalled());
    // The backend canonicalises the phone; see backend/tests/test_phone_normalization.py.
    expect(updateProfile).toHaveBeenCalledWith({
      name: 'New Name',
      date_of_birth: '1990-05-15',
      phone: '(555) 987-6543',
    });
  });

  it('asks a legacy user without a date of birth to add one, and saves it', async () => {
    const user = userEvent.setup();
    const { updateProfile } = renderAccount(legacyUser);

    const dateOfBirth = screen.getByLabelText('Date of birth');
    expect(dateOfBirth).toHaveValue('');
    expect(dateOfBirth).toBeRequired();
    expect(screen.getByText('45')).toBeInTheDocument();

    await user.type(dateOfBirth, '1980-06-15');
    await user.click(screen.getByRole('button', { name: 'Save changes' }));

    await waitFor(() =>
      expect(updateProfile).toHaveBeenCalledWith({
        name: 'Test User',
        date_of_birth: '1980-06-15',
        phone: '+15551234567',
      })
    );
  });

  it('blocks a date of birth outside the 13-120 range before calling the API', async () => {
    const user = userEvent.setup();
    const { updateProfile } = renderAccount(legacyUser);

    await user.type(screen.getByLabelText('Date of birth'), twelveYearsAgo());
    await user.click(screen.getByRole('button', { name: 'Save changes' }));

    expect(await screen.findByRole('alert')).toHaveTextContent(
      'Date of birth must correspond to an age between 13 and 120'
    );
    expect(updateProfile).not.toHaveBeenCalled();
  });

  it('shows the server error and keeps the entered values when saving fails', async () => {
    const user = userEvent.setup();
    const updateProfile = vi.fn().mockRejectedValue({
      status: 409,
      messageKey: 'errors:phoneExists',
      message: 'Phone number is already in use',
    });
    renderAccount(currentUser, updateProfile);

    const phone = screen.getByLabelText('Phone');
    await user.clear(phone);
    await user.type(phone, '5559876543');
    await user.click(screen.getByRole('button', { name: 'Save changes' }));

    expect(await screen.findByRole('alert')).toHaveTextContent(
      'This phone number is already in use. Use a different phone number.'
    );
    expect(phone).toHaveValue('5559876543');
    expect(showSuccessToast).not.toHaveBeenCalled();
  });
});

describe('Account validation localization', () => {
  it('shows the date-of-birth validation message in Arabic', async () => {
    const user = userEvent.setup();
    const { updateProfile } = renderAccount(legacyUser, undefined, {
      locale: 'ar',
      dir: 'rtl',
    });

    await user.type(
      screen.getByLabelText(authAr.dateOfBirth),
      twelveYearsAgo()
    );
    await user.click(submitButton());

    expect(await screen.findByRole('alert')).toHaveTextContent(
      authAr.errors.dateOfBirthInvalid
    );
    expect(updateProfile).not.toHaveBeenCalled();
  });

  it('shows backend duplicate-phone errors in Arabic', async () => {
    const user = userEvent.setup();
    const updateProfile = vi.fn().mockRejectedValue({
      status: 409,
      messageKey: 'errors:phoneExists',
      message: 'Phone number is already in use',
    });
    renderAccount(currentUser, updateProfile, { locale: 'ar', dir: 'rtl' });

    await user.click(submitButton());

    expect(await screen.findByRole('alert')).toHaveTextContent(
      errorsAr.phoneExists
    );
  });

  it.each(LOCALES)(
    '%s defines every account and signup validation message',
    (lang) => {
      const auth = localeFile(lang, 'auth');
      const errors = localeFile(lang, 'errors');

      for (const key of ['dateOfBirth', 'phone', 'age', 'namePlaceholder']) {
        expect(auth[key], `auth.${key}`).toEqual(expect.any(String));
      }
      for (const key of [
        'dateOfBirthInvalid',
        'dateOfBirthRequired',
        'phoneInvalid',
        'nameInvalid',
        'genderRequired',
        'usernameInUse',
      ]) {
        expect(auth.errors[key], `auth.errors.${key}`).toEqual(
          expect.any(String)
        );
      }
      for (const key of [
        'phoneExists',
        'usernameExists',
        'validation',
        'generic',
      ]) {
        expect(errors[key], `errors.${key}`).toEqual(expect.any(String));
      }
    }
  );

  it.each([
    ['network failure', {}],
    [
      'duplicate phone',
      { status: 409, message: 'Phone number is already in use' },
    ],
    ['duplicate username', { status: 409, message: 'Username already exists' }],
    ['validation error', { status: 422, message: 'Invalid date of birth' }],
    ['server error', { status: 500, message: 'Boom' }],
  ])(
    'maps a %s to a message key that exists in every locale',
    (_label, response) => {
      const error = response.status
        ? {
            response: {
              status: response.status,
              data: { error: { message: response.message } },
            },
          }
        : {};
      const { messageKey } = mapApiError(error);

      expect(messageKey).toMatch(/^errors:/);
      const key = messageKey.slice('errors:'.length);
      for (const lang of LOCALES) {
        expect(
          localeFile(lang, 'errors')[key],
          `${lang} errors.${key}`
        ).toEqual(expect.any(String));
      }
    }
  );
});
