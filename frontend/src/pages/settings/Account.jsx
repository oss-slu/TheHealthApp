import React, { useEffect, useMemo, useState } from 'react';
import { useTranslation } from 'react-i18next';
import PageShell from '../../components/PageShell';
import { useAuth } from '../../hooks/useAuth.js';
import { showSuccessToast } from '../../lib/toast.js';
import { userHasValidHealthConsent } from '../../lib/consentConstants.js';
import { authService } from '../../services/authService.js';
import {
  formatDateForInput,
  isValidDateOfBirth,
} from '../../utils/dateOfBirth.js';
import ConnectedHealthApps from './ConnectedHealthApps.jsx';

const Account = () => {
  const { t } = useTranslation(['common', 'auth', 'errors']);
  const {
    user,
    consentStatus,
    updateProfile,
    uploadProfilePhoto,
    initializing,
  } = useAuth();
  // Prefer the backend's consent verdict; fall back to the same rule locally until it loads.
  const hasValidHealthConsent = consentStatus
    ? Boolean(consentStatus.consent_given)
    : userHasValidHealthConsent(user);
  const [form, setForm] = useState({ name: '', date_of_birth: '', phone: '' });
  const [submitting, setSubmitting] = useState(false);
  const [formError, setFormError] = useState(null);
  const [photoError, setPhotoError] = useState(null);
  const [uploadingPhoto, setUploadingPhoto] = useState(false);
  const [exportingData, setExportingData] = useState(false);
  const [exportError, setExportError] = useState('');
  const [exportStatus, setExportStatus] = useState('');

  useEffect(() => {
    if (user) {
      setForm({
        name: user.name || '',
        date_of_birth: user.date_of_birth || '',
        phone: user.phone || '',
      });
    }
  }, [user]);

  const avatarContent = useMemo(() => {
    if (user?.photo_url) {
      return (
        <img
          src={user.photo_url}
          alt={user.name}
          className="h-16 w-16 rounded-full object-cover border"
        />
      );
    }
    const initials = user?.name
      ? user.name
          .split(' ')
          .filter(Boolean)
          .slice(0, 2)
          .map((part) => part[0]?.toUpperCase())
          .join('') || '👤'
      : '👤';
    return (
      <div className="h-16 w-16 rounded-full bg-blue-100 text-blue-700 flex items-center justify-center text-xl font-semibold">
        {initials}
      </div>
    );
  }, [user]);

  const translateError = (error) => {
    if (!error) return null;
    if (error.messageKey) {
      const translated = t(error.messageKey, { defaultValue: error.message });
      return translated || error.message;
    }
    return error.message || t('errors:generic');
  };

  const onChange = (event) => {
    const { name, value } = event.target;
    setForm((prev) => ({ ...prev, [name]: value }));
    if (formError) setFormError(null);
  };

  const onSubmit = async (event) => {
    event.preventDefault();
    setFormError(null);

    // Match the signup rule (age 13 to 120) so users see the specific,
    // localized reason instead of a generic server validation error.
    if (!isValidDateOfBirth(form.date_of_birth)) {
      setFormError(
        t(
          'auth:errors.dateOfBirthInvalid',
          'Date of birth must correspond to an age between 13 and 120'
        )
      );
      return;
    }

    setSubmitting(true);

    try {
      await updateProfile({
        name: form.name.trim(),
        date_of_birth: form.date_of_birth,
        phone: form.phone.trim(),
      });
      showSuccessToast(
        'common:profileUpdated',
        t('common:profileUpdated', 'Profile updated.')
      );
    } catch (error) {
      setFormError(translateError(error));
    } finally {
      setSubmitting(false);
    }
  };

  const onPhotoSelected = async (event) => {
    const file = event.target.files?.[0];
    if (!file) return;
    if (!file.type.startsWith('image/')) {
      setPhotoError(
        t('errors:invalidImageType', 'Please select a valid image file.')
      );
      return;
    }
    if (file.type === 'application/pdf') {
      setPhotoError(
        t('errors:invalidImageType', 'Please select a valid image file.')
      );
      return;
    }
    if (file.size > 5 * 1024 * 1024) {
      setPhotoError(
        t('errors:imageTooLarge', 'Image must be smaller than 5MB.')
      );
      return;
    }

    setPhotoError(null);
    setUploadingPhoto(true);

    try {
      await uploadProfilePhoto(file);
      showSuccessToast(
        'common:photoUpdated',
        t('common:photoUpdated', 'Profile photo updated.')
      );
    } catch (error) {
      setPhotoError(translateError(error));
    } finally {
      setUploadingPhoto(false);
      event.target.value = '';
    }
  };

  const onExportData = async () => {
    setExportError('');
    setExportStatus('');
    setExportingData(true);
    try {
      const data = await authService.exportOwnData();
      const objectUrl = URL.createObjectURL(
        new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' })
      );
      const link = document.createElement('a');
      link.href = objectUrl;
      link.download = 'my-health-data.json';
      document.body.appendChild(link);
      link.click();
      link.remove();
      URL.revokeObjectURL(objectUrl);

      const hasHealthRecords =
        data.questionnaires?.length || data.risk_assessments?.length;
      setExportStatus(
        t(
          hasHealthRecords
            ? 'common:privacyExportSuccess'
            : 'common:privacyExportEmpty'
        )
      );
    } catch {
      setExportError(t('common:privacyExportError'));
    } finally {
      setExportingData(false);
    }
  };

  if (initializing) {
    return (
      <PageShell title="common:accountSettings">
        <div className="flex min-h-[50vh] items-center justify-center text-gray-600">
          {t('common:loading', 'Loading...')}
        </div>
      </PageShell>
    );
  }

  return (
    <PageShell title="common:accountSettings">
      <div className="max-w-2xl">
        <div className="bg-white p-6 rounded-lg shadow-md space-y-6">
          <div className="flex items-center space-x-4">
            {avatarContent}
            <div>
              <p className="text-lg font-semibold text-gray-900">
                {user?.name}
              </p>
              <p className="text-sm text-gray-500">{user?.username}</p>
              <label className="mt-2 inline-flex items-center text-sm font-medium text-blue-600 hover:text-blue-700 cursor-pointer">
                <input
                  type="file"
                  accept="image/*"
                  className="hidden"
                  onChange={onPhotoSelected}
                  disabled={uploadingPhoto}
                />
                {uploadingPhoto
                  ? t('common:uploading', 'Uploading...')
                  : t('common:changePhoto', 'Change photo')}
              </label>
              {photoError ? (
                <p className="mt-1 text-xs text-red-600">{photoError}</p>
              ) : null}
            </div>
          </div>

          <form className="space-y-6" onSubmit={onSubmit}>
            {formError ? (
              <div
                role="alert"
                className="rounded border border-red-300 bg-red-50 text-red-800 p-3"
              >
                {formError}
              </div>
            ) : null}

            <div>
              <label
                htmlFor="name"
                className="block text-sm font-medium text-gray-700"
              >
                {t('common:fullName', 'Full name')}
              </label>
              <input
                type="text"
                id="name"
                name="name"
                value={form.name}
                onChange={onChange}
                className="mt-1 block w-full px-3 py-2 border border-gray-300 rounded-md shadow-sm focus:outline-none focus:ring-blue-500 focus:border-blue-500"
                required
              />
            </div>

            <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
              <div>
                <label
                  htmlFor="date_of_birth"
                  className="block text-sm font-medium text-gray-700"
                >
                  {t('auth:dateOfBirth', 'Date of birth')}
                </label>
                <input
                  type="date"
                  id="date_of_birth"
                  name="date_of_birth"
                  value={form.date_of_birth}
                  onChange={onChange}
                  max={formatDateForInput(new Date())}
                  className="mt-1 block w-full px-3 py-2 border border-gray-300 rounded-md shadow-sm focus:outline-none focus:ring-blue-500 focus:border-blue-500"
                  required
                />
              </div>
              <div>
                <p
                  id="account-age-label"
                  className="block text-sm font-medium text-gray-700"
                >
                  {t('auth:age', 'Age')}
                </p>
                <p
                  aria-labelledby="account-age-label"
                  className="mt-1 px-3 py-2 text-gray-900"
                >
                  {user?.age ?? '-'}
                </p>
              </div>
              <div>
                <label
                  htmlFor="phone"
                  className="block text-sm font-medium text-gray-700"
                >
                  {t('common:phone', 'Phone')}
                </label>
                <input
                  type="tel"
                  id="phone"
                  name="phone"
                  value={form.phone}
                  onChange={onChange}
                  className="mt-1 block w-full px-3 py-2 border border-gray-300 rounded-md shadow-sm focus:outline-none focus:ring-blue-500 focus:border-blue-500"
                  required
                />
              </div>
            </div>

            <div className="flex justify-end">
              <button
                type="submit"
                className="px-4 py-2 border border-transparent rounded-md shadow-sm text-sm font-medium text-white bg-blue-600 hover:bg-blue-700 focus:outline-none focus:ring-2 focus:ring-offset-2 focus:ring-blue-500 disabled:opacity-70"
                disabled={submitting}
              >
                {submitting
                  ? t('common:saving', 'Saving...')
                  : t('common:saveChanges', 'Save changes')}
              </button>
            </div>
          </form>
        </div>

        <section
          className="mt-6 border-t border-gray-200 pt-6"
          aria-labelledby="privacy-controls-title"
        >
          <h2
            id="privacy-controls-title"
            className="text-lg font-semibold text-gray-900"
          >
            {t('common:privacyControlsTitle')}
          </h2>

          <div className="mt-5 border-t border-gray-200 pt-5">
            <h3 className="font-medium text-gray-900">
              {t('common:privacyExportTitle')}
            </h3>
            <p className="mt-1 text-sm text-gray-600">
              {t('common:privacyExportDescription')}
            </p>
            <button
              type="button"
              onClick={onExportData}
              disabled={exportingData}
              className="mt-3 rounded border border-teal-800 px-4 py-2 text-sm font-medium text-teal-900 hover:bg-teal-50 focus:outline-none focus:ring-2 focus:ring-teal-700 disabled:cursor-not-allowed disabled:opacity-60"
            >
              {exportingData
                ? t('common:privacyExportLoading')
                : t('common:privacyExportButton')}
            </button>
            {exportStatus ? (
              <p role="status" className="mt-2 text-sm text-green-800">
                {exportStatus}
              </p>
            ) : null}
            {exportError ? (
              <p role="alert" className="mt-2 text-sm text-red-700">
                {exportError}
              </p>
            ) : null}
          </div>

          <div className="mt-5 border-t border-gray-200 pt-5">
            <ConnectedHealthApps />
          </div>

          <div className="mt-5 border-t border-gray-200 pt-5">
            <h3 className="font-medium text-gray-900">
              {t('common:privacyRetentionTitle')}
            </h3>
            <p className="mt-1 text-sm text-gray-600">
              {t('common:privacyRetentionDescription')}
            </p>
          </div>

          <div className="mt-5 border-t border-gray-200 pt-5">
            <h3 className="font-medium text-gray-900">
              {t('common:privacyConsentTitle')}
            </h3>
            <p className="mt-1 text-sm text-gray-600">
              {t(
                hasValidHealthConsent
                  ? 'common:privacyConsentGranted'
                  : 'common:privacyConsentNotGranted'
              )}
            </p>
            <p className="mt-1 text-sm text-gray-600">
              {t('common:privacyConsentDescription')}
            </p>
          </div>
        </section>
      </div>
    </PageShell>
  );
};

export default Account;
