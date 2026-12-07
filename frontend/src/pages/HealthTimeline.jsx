import React, { useCallback, useEffect, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import PageShell from '../components/PageShell';
import {
  EmptyState,
  ErrorAlert,
  LoadingState,
  Timeline,
} from '../components/ui';
import { healthTimelineService } from '../services/healthTimelineService';

const PAGE_SIZE = 20;

const ALL_CATEGORIES = 'all';

const CATEGORY_FILTERS = [
  ALL_CATEGORIES,
  'assessment',
  'measurement',
  'medication',
  'symptom',
  'goal',
  'note',
  'check_in',
];

const EVENT_ICONS = {
  assessment: '📋',
  measurement: '📏',
  medication: '💊',
  symptom: '🩺',
  goal: '🎯',
  note: '📝',
  check_in: '🙂',
};

const EVENT_LINKS = {
  health_risk_assessment: '/modules/framingham-risk',
  questionnaire: '/questionnaire',
  prescription: '/modules/prescription',
  medication_dose: '/modules/prescription',
};

const formatEventDate = (value, locale) => {
  const date = new Date(value);

  if (Number.isNaN(date.getTime())) {
    return '';
  }

  return new Intl.DateTimeFormat(locale, {
    dateStyle: 'medium',
    timeStyle: 'short',
  }).format(date);
};

const categoryParams = (category) =>
  category === ALL_CATEGORIES ? {} : { category };

const HealthTimeline = () => {
  const { t, i18n } = useTranslation('timeline');

  const [events, setEvents] = useState([]);
  const [loading, setLoading] = useState(true);
  const [loadingMore, setLoadingMore] = useState(false);
  const [error, setError] = useState(false);
  const [loadMoreError, setLoadMoreError] = useState(false);
  const [hasMore, setHasMore] = useState(false);
  const [selectedCategory, setSelectedCategory] = useState(ALL_CATEGORIES);

  // Incremented whenever a new first page is requested, so responses that
  // arrive after the user has switched filters are ignored.
  const requestIdRef = useRef(0);

  const loadTimeline = useCallback(async () => {
    const requestId = requestIdRef.current + 1;
    requestIdRef.current = requestId;

    setLoading(true);
    setError(false);
    setEvents([]);
    setHasMore(false);
    setLoadingMore(false);
    setLoadMoreError(false);

    try {
      const response = await healthTimelineService.getTimeline({
        limit: PAGE_SIZE,
        offset: 0,
        ...categoryParams(selectedCategory),
      });

      if (requestIdRef.current !== requestId) return;

      setEvents(response.events || []);
      setHasMore(Boolean(response.has_more));
    } catch {
      if (requestIdRef.current !== requestId) return;
      setError(true);
    } finally {
      if (requestIdRef.current === requestId) {
        setLoading(false);
      }
    }
  }, [selectedCategory]);

  useEffect(() => {
    loadTimeline();
  }, [loadTimeline]);

  const loadMore = async () => {
    if (loadingMore || !hasMore) return;

    const requestId = requestIdRef.current;

    setLoadingMore(true);
    setLoadMoreError(false);

    try {
      const response = await healthTimelineService.getTimeline({
        limit: PAGE_SIZE,
        offset: events.length,
        ...categoryParams(selectedCategory),
      });

      if (requestIdRef.current !== requestId) return;

      // Offset paging can repeat an event if new activity is recorded
      // between requests, so skip any event that is already displayed.
      setEvents((previousEvents) => {
        const seenIds = new Set(previousEvents.map((event) => event.id));
        const newEvents = (response.events || []).filter(
          (event) => !seenIds.has(event.id)
        );
        return [...previousEvents, ...newEvents];
      });
      setHasMore(Boolean(response.has_more));
    } catch {
      if (requestIdRef.current !== requestId) return;
      setLoadMoreError(true);
    } finally {
      if (requestIdRef.current === requestId) {
        setLoadingMore(false);
      }
    }
  };

  const timelineItems = events.map((event) => {
    const category = event.category;
    const date = formatEventDate(
      event.occurred_at,
      i18n.resolvedLanguage || i18n.language
    );

    return {
      id: event.id,
      title: t(`sources.${event.source}`, {
        defaultValue: t(`categories.${category}`),
      }),
      description: t(`categories.${category}`),
      meta: date ? `${t('eventDate')}: ${date}` : '',
      icon: EVENT_ICONS[category] || '•',
      iconLabel: t(`iconLabels.${category}`, {
        defaultValue: t(`categories.${category}`),
      }),
      href: EVENT_LINKS[event.source],
      linkLabel: EVENT_LINKS[event.source] ? t('viewRelated') : undefined,
    };
  });

  const isFiltered = selectedCategory !== ALL_CATEGORIES;

  return (
    <PageShell title={t('title')}>
      <div className="mx-auto w-full max-w-5xl space-y-6">
        <p className="text-sm text-[var(--text-secondary)]">{t('intro')}</p>

        <div
          role="group"
          aria-label={t('filterLabel')}
          className="flex flex-wrap gap-2"
        >
          {CATEGORY_FILTERS.map((category) => {
            const selected = selectedCategory === category;

            return (
              <button
                key={category}
                type="button"
                aria-pressed={selected}
                onClick={() => setSelectedCategory(category)}
                className={`rounded-[var(--radius-md)] border px-4 py-2 text-sm font-semibold transition-colors focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--focus-ring)] ${
                  selected
                    ? 'border-[var(--color-brand-500)] bg-[var(--surface-muted)] text-[var(--text-primary)]'
                    : 'border-[var(--surface-border)] text-[var(--text-secondary)] hover:bg-[var(--surface-muted)]'
                }`}
              >
                {category === ALL_CATEGORIES
                  ? t('allCategories')
                  : t(`categories.${category}`)}
              </button>
            );
          })}
        </div>

        {loading && <LoadingState label={t('loading')} />}

        {error && (
          <ErrorAlert
            title={t('loadErrorTitle')}
            onRetry={loadTimeline}
            retryLabel={t('retry')}
          >
            {t('loadError')}
          </ErrorAlert>
        )}

        {!loading && !error && events.length === 0 && (
          <EmptyState
            title={isFiltered ? t('filteredEmptyTitle') : t('emptyTitle')}
            description={
              isFiltered
                ? t('filteredEmptyDescription', {
                    category: t(`categories.${selectedCategory}`),
                  })
                : t('emptyDescription')
            }
          />
        )}

        {!loading && !error && events.length > 0 && (
          <section aria-label={t('title')} className="space-y-5">
            <Timeline items={timelineItems} />

            {loadMoreError && (
              <ErrorAlert onRetry={loadMore} retryLabel={t('retry')}>
                {t('loadMoreError')}
              </ErrorAlert>
            )}

            {hasMore && (
              <div className="flex justify-center">
                <button
                  type="button"
                  onClick={loadMore}
                  disabled={loadingMore}
                  className="rounded-[var(--radius-md)] border border-[var(--surface-border)] px-5 py-2 text-sm font-semibold text-[var(--text-primary)] hover:bg-[var(--surface-muted)] disabled:cursor-not-allowed disabled:opacity-60"
                >
                  {loadingMore ? t('loadingMore') : t('loadMore')}
                </button>
              </div>
            )}
          </section>
        )}
      </div>
    </PageShell>
  );
};

export default HealthTimeline;
