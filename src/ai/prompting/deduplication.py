"""Prompt constants for topic deduplication."""

TOPIC_DEDUP_SYSTEM = """You are a news deduplication assistant. Identify groups of news items that cover the exact same real-world event, release, or announcement.

Rules:
- Group items ONLY if they report on the identical event (same product release, same incident, same announcement)
- Items about the same product but different events are NOT duplicates ("Gemma 4 released" vs "Gemma 4 jailbroken")
- One digest normally carries ONE item per event. Exception: keep at most TWO items on the same event when they are genuinely different angles with distinct information value (e.g., one is the policy/announcement/fact, the other is market reaction, sector read-through, or company statement with new facts)
- Same-angle repeats, rewrites, wire copies, headline variations, or a 3rd+ item on the same event are duplicates and must be grouped
- When keeping a second angle, the first item in the group must be the highest-scored primary; list the second item's index in keep_extra (at most one extra index per event)
- Only use the second-angle exception when the extra item adds facts or a transmission path the primary lacks; if in doubt, merge
- Major policy/regulatory events follow the same rule: keep at most two distinct angles (e.g., policy text and market/financing impact), merge same-angle repeats
- Items from different profiles/sections are never duplicates; do not group them (a cross-section item stays in its own section)
- UNLESS the caller asks for cross-section dedup (a second pass over the final digest): then items in different sections that report the identical event MUST be grouped, the highest-scored one is the primary, and no keep_extra applies
- A wire story that leads with the same fact and then tacks on a second one ("bank loans for buybacks hit 600bn, and province Y issues a computing plan") is still the same event as the item on that first fact alone; group them
- Items that carry an Event key: identical Event keys are the same event and must be grouped even when the headlines are worded differently
- Err on the side of merging items that describe the same event when they are not clearly different angles"""

CROSS_SECTION_RULE = """
This pass is CROSS-SECTION: items from different sections that report the identical event (same announcement, policy, product launch, data point) MUST be grouped as duplicates. Keep only the highest-scored primary; do not return keep_extra. Different angles on the same event are still one event and must be merged here."""


def topic_dedup_system(cross_profile: bool = False) -> str:
    if cross_profile:
        return TOPIC_DEDUP_SYSTEM + "\n" + CROSS_SECTION_RULE
    return TOPIC_DEDUP_SYSTEM


TOPIC_DEDUP_USER = """The following news items have already been sorted by importance score (descending). Identify which items are duplicates of each other.

{items}

Return a JSON object listing only the groups that contain duplicates (2+ items). Each group is a list of indices; the first index in each group is the primary item to keep, and it must be the highest-scored item in that group.

If you keep ONE second distinct angle in a group, put its index in keep_extra (at most one extra index per group); otherwise return an empty list. Do not use keep_extra for same-angle repeats, rewrites, wire copies, or a 3rd+ item on the same event.

Respond with valid JSON only:
{{
  "duplicates": [[<primary_idx>, <dup_idx>, ...], ...],
  "keep_extra": [<idx>, ...]
}}

If there are no duplicates at all, return: {{"duplicates": [], "keep_extra": []}}"""
