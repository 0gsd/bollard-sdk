# SPDX-License-Identifier: Apache-2.0
"""mixolydian_bridge: force every Bridge onto the Mixolydian jam cell and log it.

The cell is I - bVII - IV - I (in C: C, Bb, F, C).

It works on songs written the old way. On a plan whose progressions the host holds fixed
(ctx.plan_fixed names "progression": a song from a composer whose chord rows are timed to its
bars), it changes nothing and logs that it skipped the song.
"""

MIXOLYDIAN_JAM_CELL = ["I", "bVII", "IV", "I"]


def on_plan(plan, ctx):
    if "progression" in ctx.plan_fixed:
        # a song written the new way: its composer's chord rows are timed to the bars, so the host
        # holds every progression fixed and a rechord would be refused. Skip it and say so.
        ctx.log("skipped: this song's composer holds its chords, so its Bridges stay as written "
                "(this routine rechords songs written the old way)")
        return None
    for part in plan.parts:
        if part.category == "Bridge" and list(part.progression) != MIXOLYDIAN_JAM_CELL:
            ctx.log(f"part {part.part_index} {part.label}: {'-'.join(part.progression)} -> "
                    f"{'-'.join(MIXOLYDIAN_JAM_CELL)}")
            part.progression = list(MIXOLYDIAN_JAM_CELL)
    return plan
