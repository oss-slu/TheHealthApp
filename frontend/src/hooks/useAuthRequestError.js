import { useCallback } from 'react';
import { useTranslation } from 'react-i18next';

// Request body fields the auth and profile forms send, with their labels.
const FIELD_LABEL_KEYS = new Map([
  ['username', 'auth:username'],
  ['password', 'auth:password'],
  ['name', 'auth:name'],
  ['date_of_birth', 'auth:dateOfBirth'],
  ['gender', 'auth:gender'],
  ['phone', 'auth:phone'],
]);

const invalidFieldLabelKeys = (details) => {
  if (!Array.isArray(details)) return [];
  const keys = details
    .map((detail) => detail?.loc)
    .filter((loc) => Array.isArray(loc) && loc[0] === 'body')
    .map((loc) => FIELD_LABEL_KEYS.get(loc[1]))
    .filter(Boolean);
  return [...new Set(keys)];
};

/**
 * Returns a function that turns a failed auth or profile request (as rejected
 * by apiClient, see utils/errorMapper.js) into a localized message.
 *
 * Validation errors name the fields to review. Errors without a namespaced
 * message key, such as an incomplete response, use the generic message.
 */
export const useAuthRequestError = () => {
  const { t } = useTranslation(['auth', 'errors']);

  return useCallback(
    (error) => {
      if (!error) return null;

      const { messageKey } = error;
      if (messageKey === 'errors:validation') {
        const fields = invalidFieldLabelKeys(error.details).map((key) =>
          t(key)
        );
        return fields.length
          ? t('errors:validationFields', {
              fields: fields.join(t('errors:fieldSeparator')),
            })
          : t('errors:badRequest');
      }

      if (typeof messageKey === 'string' && messageKey.includes(':')) {
        return t(messageKey, { defaultValue: t('errors:generic') });
      }
      return t('errors:generic');
    },
    [t]
  );
};
