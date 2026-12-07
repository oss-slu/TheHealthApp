# Goal Definitions

## Purpose

This document defines the goal types, targets, frequencies, dates, and completion rules that the goal API (#185) and the goal screens build on. The backend definitions live in `backend/src/models.py` (the `Goal*` models and helpers). The frontend constants live in `frontend/src/types/goals.js`.

Target limits only catch typing mistakes. They are not health advice, and default targets are starting suggestions that the user can change.

## 1. Goal Types and Units

Each built-in goal type has one fixed unit. A request may leave `unit` out, and the backend fills it in. A request that names a different unit is rejected.

| Goal type | Unit | Default target (frontend) | Largest daily target |
|---|---|---:|---:|
| `steps` | `steps` | 10,000 a day | 100,000 |
| `exercise` | `minutes` | 30 a day | 1,440 |
| `water` | `ml` | 2,000 a day | 10,000 |
| `sleep` | `hours` | 8 a day | 24 |
| `medication` | `doses` | None | 50 |
| `custom` | Named by the user | None | 1,000,000 |

- `medication` has no default target because the right number of doses depends on the user's prescriptions.
- `custom` has no default target because its unit is chosen by the user, for example "pages" or "glasses". Custom goals must name a unit of 1 to 20 characters.
- Unit codes such as `minutes` are stored as codes and shown through the `goals` translation namespace (`units.minutes`). A custom unit is the user's own text and is shown as typed.

## 2. Targets

- `target_value` must be a finite number greater than 0.
- Weekly targets may be up to 7 times the largest daily target, and monthly targets up to 31 times. For example, a weekly sleep goal may be at most 168 hours.

## 3. Frequencies and Periods

A goal's frequency sets the period that progress is counted over. Periods use the user's local calendar date.

| Frequency | Period |
|---|---|
| `daily` | One calendar day |
| `weekly` | Monday to Sunday |
| `monthly` | One calendar month |

`goal_period_bounds(frequency, on)` returns the first and last day of the period that contains a date.

## 4. Dates

- `start_date` and `end_date` are calendar dates (`YYYY-MM-DD`), not timestamps.
- If `start_date` is left out when a goal is created, the API sets it to the user's local today.
- `end_date` is optional. If it is set, it must be on or after `start_date`. The same day for both is allowed.
- An update may send `end_date: null` to remove the end date. No other field may be set to `null`.

## 5. Completion Rules

- `current_value` is the progress made in the current period. It starts again from 0 when a new period begins.
- The target for a period is met when `current_value` is greater than or equal to `target_value`. Responses return this as `target_met`.
- `progress_percentage` is `current_value / target_value * 100`, rounded down to a whole number and capped at 100. Rounding down means a goal never shows 100% before its target is met.
- Meeting a period's target does not change the goal's `status`.

## 6. Status

| Status | Meaning |
|---|---|
| `active` | Progress is being tracked. New goals start here. |
| `paused` | The user stopped tracking for now. Periods are not counted. |
| `completed` | The goal is finished: the user marked it done, or its `end_date` has passed. |
| `archived` | Hidden from the main goal list but kept in the user's history. |

## 7. Ownership, Consent, and API Rules (#185)

- Every goal stores the `user_id` of its owner. Users can only read and change their own goals, and the API sets `user_id` from the signed-in user, never from the request body.
- Goal endpoints must follow the same health-data consent check as other health features.
- Create and update requests reject unknown fields.
- Because an update may change only one field, the API must check the merged goal again with `validate_goal_definition` and the date rule before saving it.

## 8. Empty and Failure States

- A user with no goals gets an empty list, not an error.
- Invalid goal definitions are rejected with the standard validation error response (HTTP 422) and are not saved.
