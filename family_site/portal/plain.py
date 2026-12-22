"""Days as people say them."""


def day_words(day):
    """November 16. No year: every date this site shows is within weeks of today, and people never read an ISO date."""
    return day.strftime('%B ') + str(day.day)
