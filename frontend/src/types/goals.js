/**
 * Goal definitions shared by the goal screens. They match the backend
 * `Goal*` models; see docs/goal-definitions.md for the rules.
 *
 * Labels come from the `goals` translation namespace, for example
 * t(`goals:types.${GOAL_TYPES.STEPS}`) or t(`goals:units.${unit}`).
 */
export const GOAL_TYPES = Object.freeze({
  STEPS: 'steps',
  EXERCISE: 'exercise',
  WATER: 'water',
  SLEEP: 'sleep',
  MEDICATION: 'medication',
  CUSTOM: 'custom',
});

export const GOAL_FREQUENCIES = Object.freeze({
  DAILY: 'daily',
  WEEKLY: 'weekly',
  MONTHLY: 'monthly',
});

export const GOAL_STATUSES = Object.freeze({
  ACTIVE: 'active',
  PAUSED: 'paused',
  COMPLETED: 'completed',
  ARCHIVED: 'archived',
});

/** Unit codes for built-in goal types. Custom goals name their own unit. */
export const GOAL_TYPE_UNITS = Object.freeze({
  [GOAL_TYPES.STEPS]: 'steps',
  [GOAL_TYPES.EXERCISE]: 'minutes',
  [GOAL_TYPES.WATER]: 'ml',
  [GOAL_TYPES.SLEEP]: 'hours',
  [GOAL_TYPES.MEDICATION]: 'doses',
});

/**
 * Suggested starting targets. Medication and custom goals have none: the
 * right medication target depends on the user's prescriptions, and custom
 * goals use the user's own unit.
 */
export const DEFAULT_GOAL_CONFIGS = Object.freeze({
  [GOAL_TYPES.STEPS]: Object.freeze({
    defaultTarget: 10000,
    unit: GOAL_TYPE_UNITS[GOAL_TYPES.STEPS],
    frequency: GOAL_FREQUENCIES.DAILY,
  }),
  [GOAL_TYPES.EXERCISE]: Object.freeze({
    defaultTarget: 30,
    unit: GOAL_TYPE_UNITS[GOAL_TYPES.EXERCISE],
    frequency: GOAL_FREQUENCIES.DAILY,
  }),
  [GOAL_TYPES.WATER]: Object.freeze({
    defaultTarget: 2000,
    unit: GOAL_TYPE_UNITS[GOAL_TYPES.WATER],
    frequency: GOAL_FREQUENCIES.DAILY,
  }),
  [GOAL_TYPES.SLEEP]: Object.freeze({
    defaultTarget: 8,
    unit: GOAL_TYPE_UNITS[GOAL_TYPES.SLEEP],
    frequency: GOAL_FREQUENCIES.DAILY,
  }),
});
