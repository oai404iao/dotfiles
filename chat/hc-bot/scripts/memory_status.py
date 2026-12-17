CLOSED_STATUSES = ('done', 'cancelled')
ACTIVE_STATUSES = ('pending', 'working', 'blocked', *CLOSED_STATUSES, 'unknown')
