"""Compact activities, with units in the field names.

Everything here works for any activity. What only holds for one sport is in `sports`.
"""

from garmin_sync.activities.best_efforts import best_efforts
from garmin_sync.activities.overview import activity_details, activity_part, activity_summary

__all__ = ["activity_details", "activity_part", "activity_summary", "best_efforts"]
