import { describe, expect, it } from 'vitest';
import {
  DEFAULT_GOAL_CONFIGS,
  GOAL_FREQUENCIES,
  GOAL_STATUSES,
  GOAL_TYPE_UNITS,
  GOAL_TYPES,
} from './goals';

const LOCALES = ['en', 'es', 'hi', 'ar', 'zh'];
const goalLocales = import.meta.glob('../../public/locales/*/goals.json', {
  eager: true,
  import: 'default',
});
const goalStrings = (lang) =>
  goalLocales[`../../public/locales/${lang}/goals.json`];

describe('goal definitions', () => {
  it('gives every built-in goal type a unit, and custom goals none', () => {
    const builtInTypes = Object.values(GOAL_TYPES).filter(
      (type) => type !== GOAL_TYPES.CUSTOM
    );
    expect(Object.keys(GOAL_TYPE_UNITS).sort()).toEqual(builtInTypes.sort());
    expect(GOAL_TYPE_UNITS[GOAL_TYPES.CUSTOM]).toBeUndefined();
  });

  it('suggests valid daily defaults that use each type’s unit', () => {
    for (const [type, config] of Object.entries(DEFAULT_GOAL_CONFIGS)) {
      expect(config.defaultTarget, type).toBeGreaterThan(0);
      expect(config.unit, type).toBe(GOAL_TYPE_UNITS[type]);
      expect(Object.values(GOAL_FREQUENCIES)).toContain(config.frequency);
    }
    expect(DEFAULT_GOAL_CONFIGS[GOAL_TYPES.MEDICATION]).toBeUndefined();
    expect(DEFAULT_GOAL_CONFIGS[GOAL_TYPES.CUSTOM]).toBeUndefined();
  });

  it('cannot be changed at runtime', () => {
    expect(Object.isFrozen(GOAL_TYPES)).toBe(true);
    expect(Object.isFrozen(DEFAULT_GOAL_CONFIGS[GOAL_TYPES.STEPS])).toBe(true);
  });

  it.each(LOCALES)(
    '%s labels every goal type, frequency, status and unit',
    (lang) => {
      const strings = goalStrings(lang);
      const groups = {
        types: Object.values(GOAL_TYPES),
        frequencies: Object.values(GOAL_FREQUENCIES),
        statuses: Object.values(GOAL_STATUSES),
        units: Object.values(GOAL_TYPE_UNITS),
      };
      for (const [group, keys] of Object.entries(groups)) {
        for (const key of keys) {
          expect(strings[group][key], `${lang} goals.${group}.${key}`).toEqual(
            expect.any(String)
          );
        }
      }
    }
  );
});
