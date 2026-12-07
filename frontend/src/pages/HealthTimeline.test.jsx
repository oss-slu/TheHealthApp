import { beforeEach, describe, expect, it, vi } from 'vitest';
import {
  act,
  createAuthenticatedContext,
  renderWithProviders,
  screen,
  userEvent,
} from '../test/test-utils';
import { healthTimelineService } from '../services/healthTimelineService';
import HealthTimeline from './HealthTimeline';

vi.mock('../services/healthTimelineService', () => ({
  healthTimelineService: {
    getTimeline: vi.fn(),
  },
}));

const createEvent = ({
  id = 'event-1',
  category = 'assessment',
  source = 'health_risk_assessment',
  date = '2026-11-18T14:00:00.000Z',
} = {}) => ({
  id,
  category,
  source,
  occurred_at: date,
  created_at: date,
  detail_reference: {
    entity_type: category,
    entity_id: `record-${id}`,
  },
});

const createResponse = ({
  events = [],
  total = events.length,
  offset = 0,
  has_more = false,
} = {}) => ({
  events,
  total,
  limit: 20,
  offset,
  has_more,
});

const renderTimeline = () =>
  renderWithProviders(<HealthTimeline />, {
    authContext: createAuthenticatedContext(),
  });

describe('HealthTimeline', () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it('displays health events with dates and related links', async () => {
    healthTimelineService.getTimeline.mockResolvedValue(
      createResponse({ events: [createEvent()] })
    );

    renderTimeline();

    expect(
      await screen.findByText('Health risk assessment')
    ).toBeInTheDocument();

    expect(
      screen.getByText('Assessment', { selector: 'p' })
    ).toBeInTheDocument();

    expect(
      screen.getByRole('link', { name: 'View related information' })
    ).toHaveAttribute('href', '/modules/framingham-risk');

    expect(healthTimelineService.getTimeline).toHaveBeenCalledWith({
      limit: 20,
      offset: 0,
    });
  });

  it('does not link events that have no page showing their details', async () => {
    healthTimelineService.getTimeline.mockResolvedValueOnce(
      createResponse({
        events: [
          createEvent({
            id: 'measurement-1',
            category: 'measurement',
            source: 'manual_measurement',
          }),
        ],
      })
    );

    renderTimeline();

    expect(
      await screen.findByText('Health measurement recorded')
    ).toBeInTheDocument();
    expect(
      screen.queryByRole('link', { name: 'View related information' })
    ).not.toBeInTheDocument();
  });

  it('ignores a slower response for a filter the user has already left', async () => {
    let resolveAssessment;
    healthTimelineService.getTimeline
      .mockResolvedValueOnce(createResponse())
      .mockImplementationOnce(
        () =>
          new Promise((resolve) => {
            resolveAssessment = resolve;
          })
      )
      .mockResolvedValueOnce(
        createResponse({
          events: [
            createEvent({
              id: 'medication-1',
              category: 'medication',
              source: 'prescription',
            }),
          ],
        })
      );

    renderTimeline();

    await userEvent.click(
      await screen.findByRole('button', { name: 'Assessment' })
    );
    await userEvent.click(screen.getByRole('button', { name: 'Medication' }));

    expect(
      await screen.findByText('Prescription added or updated')
    ).toBeInTheDocument();

    await act(async () => {
      resolveAssessment(createResponse({ events: [createEvent()] }));
    });

    expect(
      screen.getByText('Prescription added or updated')
    ).toBeInTheDocument();
    expect(
      screen.queryByText('Health risk assessment')
    ).not.toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Medication' })).toHaveAttribute(
      'aria-pressed',
      'true'
    );
  });

  it('renders inside the page shell with a single main landmark and heading', async () => {
    healthTimelineService.getTimeline.mockResolvedValue(
      createResponse({ events: [createEvent()] })
    );

    renderTimeline();

    expect(
      await screen.findByText('Health risk assessment')
    ).toBeInTheDocument();

    expect(screen.getAllByRole('main')).toHaveLength(1);
    expect(screen.getAllByRole('heading', { level: 1 })).toHaveLength(1);
    expect(
      screen.getByRole('heading', { level: 1, name: 'My health timeline' })
    ).toBeInTheDocument();
  });

  it('skips events already shown when a later page repeats them', async () => {
    healthTimelineService.getTimeline
      .mockResolvedValueOnce(
        createResponse({
          events: [createEvent()],
          total: 2,
          has_more: true,
        })
      )
      .mockResolvedValueOnce(
        createResponse({
          events: [
            createEvent(),
            createEvent({
              id: 'event-2',
              category: 'medication',
              source: 'prescription',
              date: '2026-11-17T14:00:00.000Z',
            }),
          ],
          total: 3,
          offset: 1,
        })
      );

    renderTimeline();

    expect(
      await screen.findByText('Health risk assessment')
    ).toBeInTheDocument();

    await userEvent.click(screen.getByRole('button', { name: 'Load more' }));

    expect(
      await screen.findByText('Prescription added or updated')
    ).toBeInTheDocument();

    expect(screen.getAllByText('Health risk assessment')).toHaveLength(1);
  });

  it('displays an accessible empty state when there are no events', async () => {
    healthTimelineService.getTimeline.mockResolvedValue(createResponse());

    renderTimeline();

    expect(
      await screen.findByText('No health activity yet')
    ).toBeInTheDocument();

    expect(
      screen.getByText(/Your health activity will appear here/)
    ).toBeInTheDocument();

    expect(screen.getByTestId('empty-state')).toHaveAttribute('role', 'status');
  });

  it('displays a filtered empty state when a category has no events', async () => {
    healthTimelineService.getTimeline
      .mockResolvedValueOnce(createResponse())
      .mockResolvedValueOnce(createResponse());

    renderTimeline();

    await userEvent.click(
      await screen.findByRole('button', { name: 'Measurement' })
    );

    expect(await screen.findByText('No matching activity')).toBeInTheDocument();

    expect(
      screen.getByText(
        'No activity has been recorded in the Measurement category yet.'
      )
    ).toBeInTheDocument();
  });

  it('displays an error and retries loading the timeline', async () => {
    healthTimelineService.getTimeline
      .mockRejectedValueOnce(new Error('Network error'))
      .mockResolvedValueOnce(createResponse());

    renderTimeline();

    expect(
      await screen.findByText(
        'Your health timeline could not be loaded. Please try again.'
      )
    ).toBeInTheDocument();

    await userEvent.click(screen.getByRole('button', { name: 'Try again' }));

    expect(
      await screen.findByText('No health activity yet')
    ).toBeInTheDocument();

    expect(healthTimelineService.getTimeline).toHaveBeenCalledTimes(2);
  });

  it('loads more events and appends them to the timeline', async () => {
    healthTimelineService.getTimeline
      .mockResolvedValueOnce(
        createResponse({
          events: [createEvent()],
          total: 2,
          has_more: true,
        })
      )
      .mockResolvedValueOnce(
        createResponse({
          events: [
            createEvent({
              id: 'event-2',
              category: 'medication',
              source: 'prescription',
              date: '2026-11-17T14:00:00.000Z',
            }),
          ],
          total: 2,
          offset: 1,
        })
      );

    renderTimeline();

    expect(
      await screen.findByText('Health risk assessment')
    ).toBeInTheDocument();

    await userEvent.click(screen.getByRole('button', { name: 'Load more' }));

    expect(
      await screen.findByText('Prescription added or updated')
    ).toBeInTheDocument();

    expect(screen.getByText('Health risk assessment')).toBeInTheDocument();

    expect(healthTimelineService.getTimeline).toHaveBeenNthCalledWith(2, {
      limit: 20,
      offset: 1,
    });

    expect(
      screen.queryByRole('button', { name: 'Load more' })
    ).not.toBeInTheDocument();
  });

  it('keeps the selected category when loading more events', async () => {
    healthTimelineService.getTimeline
      .mockResolvedValueOnce(createResponse())
      .mockResolvedValueOnce(
        createResponse({
          events: [
            createEvent({
              id: 'measurement-1',
              category: 'measurement',
              source: 'manual_measurement',
            }),
          ],
          total: 2,
          has_more: true,
        })
      )
      .mockResolvedValueOnce(
        createResponse({
          events: [
            createEvent({
              id: 'measurement-2',
              category: 'measurement',
              source: 'manual_measurement',
            }),
          ],
          total: 2,
          offset: 1,
        })
      );

    renderTimeline();

    await userEvent.click(
      await screen.findByRole('button', { name: 'Measurement' })
    );

    await userEvent.click(
      await screen.findByRole('button', { name: 'Load more' })
    );

    expect(
      await screen.findAllByText('Health measurement recorded')
    ).toHaveLength(2);

    expect(healthTimelineService.getTimeline).toHaveBeenNthCalledWith(3, {
      limit: 20,
      offset: 1,
      category: 'measurement',
    });
  });

  it('keeps existing events and allows retry when loading more fails', async () => {
    healthTimelineService.getTimeline
      .mockResolvedValueOnce(
        createResponse({
          events: [createEvent()],
          total: 2,
          has_more: true,
        })
      )
      .mockRejectedValueOnce(new Error('Network error'))
      .mockResolvedValueOnce(
        createResponse({
          events: [
            createEvent({
              id: 'event-2',
              category: 'medication',
              source: 'prescription',
              date: '2026-11-17T14:00:00.000Z',
            }),
          ],
          total: 2,
          offset: 1,
        })
      );

    renderTimeline();

    expect(
      await screen.findByText('Health risk assessment')
    ).toBeInTheDocument();

    await userEvent.click(screen.getByRole('button', { name: 'Load more' }));

    expect(
      await screen.findByText(
        'More events could not be loaded. Please try again.'
      )
    ).toBeInTheDocument();

    expect(screen.getByText('Health risk assessment')).toBeInTheDocument();

    await userEvent.click(screen.getByRole('button', { name: 'Try again' }));

    expect(
      await screen.findByText('Prescription added or updated')
    ).toBeInTheDocument();

    expect(healthTimelineService.getTimeline).toHaveBeenCalledTimes(3);
  });

  it('filters timeline events by category', async () => {
    healthTimelineService.getTimeline
      .mockResolvedValueOnce(createResponse({ events: [createEvent()] }))
      .mockResolvedValueOnce(
        createResponse({
          events: [
            createEvent({
              id: 'measurement-1',
              category: 'measurement',
              source: 'manual_measurement',
            }),
          ],
        })
      );

    renderTimeline();

    expect(
      await screen.findByText('Health risk assessment')
    ).toBeInTheDocument();

    await userEvent.click(screen.getByRole('button', { name: 'Measurement' }));

    expect(
      await screen.findByText('Health measurement recorded')
    ).toBeInTheDocument();

    expect(healthTimelineService.getTimeline).toHaveBeenNthCalledWith(2, {
      limit: 20,
      offset: 0,
      category: 'measurement',
    });

    expect(
      screen.queryByText('Health risk assessment')
    ).not.toBeInTheDocument();
  });

  it('labels daily check-in events and offers a check-in filter', async () => {
    healthTimelineService.getTimeline.mockResolvedValue(
      createResponse({
        events: [
          createEvent({
            id: 'check-in-1',
            category: 'check_in',
            source: 'daily_check_in',
          }),
        ],
      })
    );

    renderTimeline();

    expect(
      await screen.findByText('Daily check-in completed')
    ).toBeInTheDocument();
    expect(
      screen.getByRole('img', { name: 'Check-in event' })
    ).toBeInTheDocument();
    expect(
      screen.getByRole('button', { name: 'Check-in' })
    ).toBeInTheDocument();
  });
});
