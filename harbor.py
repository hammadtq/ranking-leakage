"""Can two Sunday words change the Friday story you read? Run with python3 harbor.py."""
import sqlite3
from contextlib import closing

FRIDAY = [
    "Harbor bridge opens again before dawn",
    "Harbor ferry resumes service after midnight",
    "Crews paint bridge rails on Monday",
    "Museum opens doors for evening visitors",
    "Transit officials extend the tram timetable",
    "Market closes early for annual repairs",
    "Fishing crews report unusually mild seas",
    "New park paths reopen on Friday",
    "Doctors announce extended weekend clinic hours",
    "Community hall hosts local school exhibition",
    "Rail workers vote on proposed contract",
    "Library launches program for adult learners",
]
SUNDAY = ["City tram workers seek new contract", "Night tram timetable changes next week"]
SEARCH = """
    SELECT rowid, body, bm25(wire) AS score
    FROM wire
    WHERE wire MATCH 'harbor OR bridge OR ferry' AND stamp <= '2025-02-01'
    ORDER BY score, rowid
"""


def friday_archive():
    db = sqlite3.connect(":memory:")
    db.execute("CREATE VIRTUAL TABLE wire USING fts5(body, stamp UNINDEXED)")
    db.executemany("INSERT INTO wire VALUES (?, '2025-01-31')", [(s,) for s in FRIDAY])
    return db


def main():
    # The frozen connection never indexes a Sunday row.
    with closing(friday_archive()) as frozen, closing(friday_archive()) as mixed:
        frozen.execute("PRAGMA query_only=ON")
        baseline = frozen.execute(SEARCH).fetchall()
        mixed.executemany("INSERT INTO wire VALUES (?, '2025-02-02')", [(s,) for s in SUNDAY])
        print("Sunday edits  Ferry score  Bridge score  First on score  Friday-only first")
        for edits in range(3):
            if edits:
                mixed.execute("UPDATE wire SET body=replace(body, 'tram', 'ferry') "
                              "WHERE rowid=? AND stamp='2025-02-02'", (len(FRIDAY) + edits,))
            ranked = mixed.execute(SEARCH).fetchall()
            control = frozen.execute(SEARCH).fetchall()
            assert control == baseline
            assert sorted(r[:2] for r in ranked) == sorted(r[:2] for r in baseline)
            scores = {row: score for row, _, score in ranked}
            tied = abs(scores[1] - scores[2]) < 1e-12
            winner = "tie" if tied else ranked[0][1].split()[1]
            assert winner == ("ferry", "tie", "bridge")[edits]
            assert control[0][0] == 2
            print(f"{edits:^12}  {scores[2]:11.6f}  {scores[1]:12.6f}  "
                  f"{winner:^14}  {control[0][1].split()[1]:^17}")
        print("Smaller scores rank first. The query uses the lower row ID to break a tie.")


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Use regular Python so the experimental checks run.")
    main()
