# Backlog

## History page and rating filters

- **Status:** Deferred; revisit after the initial reader feedback loop is working in production.
- Add a separate History page for revisiting older stories, including liked stories.
- Offer filters: **All · Like · Ok · Skip · Unrated**.
- Keep history separate from the main feed, which shows best picks from a rolling 7-day window, includes rated and unrated stories, and hides Skip-rated stories.
- This is not part of the current implementation scope. Detailed history behavior remains to be agreed when revisited.

## Automated feedback-driven prompt tuning

- **Status:** Deferred; separate future task, outside the current session's scope.
- Explore using historical human ratings to improve future scoring automatically, with measurable held-out evaluation before adopting changes.
- Keep prompt tuning manual for now; collecting ratings does not automatically alter prompts or scoring inputs.
- Revisit the existing `add-rating-informed-scoring` proposal when defining this task; do not assume its proposed approach is approved.
