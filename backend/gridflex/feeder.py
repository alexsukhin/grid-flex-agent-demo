"""The invented feeder and the times of day the agents work to."""

# National demand is scaled so that 38,500 MW would fill the feeder.
LIMIT_KW = 15_000
KW_PER_MW = LIMIT_KW / 38_500
ISSUED = 28  # the plan is made at 14:00
LAST = 43  # and covers every half hour up to 22:00
SETTLED = LAST + 1  # when dispatch asks what was delivered
OVERNIGHT = range(4, 10)  # 02:00 to 05:00, when batteries charge
LATE = range(44, 48)  # 22:00 to 24:00, when delayed use happens
