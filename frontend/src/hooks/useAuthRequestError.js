import { useTranslation } from 'react-i18next';

const fieldLabels = new Map([
  ['username', 'auth:username'],
  ['password', 'auth:password'],
  ['name', 'auth:name'],
  ['date_of_birth', 'auth:dateOfBirth'],
  ['gender', 'auth:gender'],
  ['phone', 'auth:phone'],
]);

export const useAuthRequestError = () => {
  const { t } = useTranslation(['auth', 'errors']);

  return (error) => {
    const key = error.messageKey?.startsWith('errors:')
      ? error.messageKey.slice('errors:'.length)
      : 'generic';

    if (key === 'validation') {
      const details = Array.isArray(error.details) ? error.details : [];
      const fields = new Set(details
        .map((detail) => detail?.loc)
        .filter((loc) => Array.isArray(loc) && loc[0] === 'body' && fieldLabels.has(loc[1]))
        .map((loc) => t(fieldLabels.get(loc[1]))));
      return fields.size
        ? t('errors:validationFields', { fields: [...fields].join(t('errors:fieldSeparator')) })
        : t('errors:badRequest');
    }

    return t(`errors:${key}`, { defaultValue: t('errors:generic') });
  };
};
