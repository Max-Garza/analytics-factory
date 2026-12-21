"""Every number that shapes the data: size, drop-offs and quality problems.

Each drop-off and problem has its own setting here and is applied in one place, so it can be
tuned and tested on its own. Attrition and recruiting settings are probabilities, not quotas,
so the rates seen in the data vary a little with the seed.
"""

from datetime import date

DEFAULT_SEED = 42
START = date(2022, 1, 1)
AS_OF = date(2026, 11, 30)
REORGANIZATION = date(2024, 4, 1)
MIN_SCALE = 0.01
MAX_SCALE = 10.0

# Size at full scale.
OPENING_HEADCOUNT = 900
CLOSING_HEADCOUNT = 1200
OPEN_REQUISITIONS = 45
OTHER_APPLICANTS = (28, 48)

# Monthly chance of leaving, and what multiplies it.
VOLUNTARY_EXIT = 0.0066
INVOLUNTARY_EXIT = 0.0024
EARLY_TENURE_MONTHS = (6, 18)
EARLY_TENURE_EFFECT = 2.8
LOW_PAY_SHARE = 0.19
LOW_PAY_POSITION = 0.25
LOW_PAY_EFFECT = 1.7
OVERDUE_PROMOTION_MONTHS = 30
OVERDUE_PROMOTION_EFFECT = 2.5
MANAGER_CHANGE_MONTHS = 6
MANAGER_CHANGE_EFFECT = 1.65

# Changes that drive those factors.
MANAGER_ROTATION = 0.009
PROMOTION = 0.042
MERIT_RAISE_PERCENT = 2
PROMOTION_FLOOR_PERCENT = 30

# Hiring drop-offs.
SLOW_SCHEDULING_DAYS = 14
FAST_TEAM_SLOW_SHARE = 0.2
SLOW_TEAM_SLOW_SHARE = 0.55
WITHDRAWAL = 0.08
WITHDRAWAL_AFTER_SLOW_SCHEDULING = 0.24
OFFER_DECLINE = 0.10
HIGH_DECLINE_LOCATION = "LOC-OST"
HIGH_OFFER_DECLINE = 0.28
NEVER_STARTED = 0.05

# Data quality problems.
UNMATCHABLE_EMAIL = 0.115
DUPLICATE_CANDIDATE = 0.05
REPEAT_APPLICANT = 0.08
REHIRE = 0.07
REASON_MISSING = 0.15
REASON_VAGUE = 0.20
LATE_ENTRY = 0.085
RETIRED_CODE = 0.06
