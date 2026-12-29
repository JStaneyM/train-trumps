from . import anniversary, card_of_day, higher_lower, poll, record, top_list

BUILDERS = {
    "card": card_of_day.build,
    "top_list": top_list.build,
    "record": record.build,
    "anniversary": anniversary.build,
    "poll": poll.build,
    "higher_lower": higher_lower.build,
}
