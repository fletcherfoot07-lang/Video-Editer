"""Edit decision list for the "Redefining the Blueprint" podcast promo.

Each entry: (clip, in, out) in source seconds. Cut points were picked from a
transcript of the raw footage, then snapped to gaps in the speech energy so
no word is clipped.
"""
EDL = [
    ("C9449", 14.40, 19.85),  # Wake up, clock in, clock out, repeat. That's the blueprint we're all sold on.
    ("C9450", 1.20, 5.45),    # But more and more young people are really asking, is the 9-5 dead?
    ("C9452", 2.72, 8.40),    # People my age are starting their own brands, side hustles, businesses from their phone.
    ("C9453", 3.62, 6.70),    # On this podcast, I sit down with people who have done it
    ("C9453", 24.85, 29.45),  # to talk about the wins, the downs and the real story of their journey.
    ("C9454", 2.35, 6.85),    # This is Redefining the Blueprint. Out soon.
]
END_HOLD = 2.2  # extra seconds of end card after the footage runs out


def timeline():
    """Start time of each EDL entry on the output timeline, and total length."""
    t, starts = 0.0, []
    for _, a, b in EDL:
        starts.append(t)
        t += b - a
    return starts, t + END_HOLD
