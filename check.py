"""Recheck with an in-place perturbation and a second connection that never sees future rows."""
import argparse
import json
import math
import sqlite3
from pathlib import Path
import run as lab

def archive(friday):
    con = sqlite3.connect(':memory:')
    con.execute("CREATE VIRTUAL TABLE wire USING fts5(body, stamp UNINDEXED, tokenize='unicode61')")
    con.executemany("INSERT INTO wire(rowid, body, stamp) VALUES (?,?,?)", friday)
    return con

def results(con, query):
    return list(con.execute(lab.SQL, (query, lab.CUT)))

def first_rows(con, query, ranked):
    """Change just the secondary sort. Compare actual top-1 rows, including ties."""
    assert lab.SQL.endswith("rowid ASC")
    other = lab.SQL.removesuffix("ASC") + "DESC"
    first = []
    for sql, direction in ((lab.SQL, 1), (other, -1)):
        row = list(con.execute(sql + " LIMIT 1", (query, lab.CUT)))
        assert row == [min(ranked, key=lambda hit: (hit[3], direction * hit[0]))]
        first.append(row[0][0])
    assert (first[0] != first[1]) == (ranked[0][3] == ranked[1][3])
    return dict(low_id=first[0], high_id=first[1])

def check(case, saved, edit=False):
    body = list(lab.FIRST if case == 'frequency' else lab.SECOND)
    if edit:
        assert case == 'length'
        body[2] += ' near the east pier'
    past = [(i + 1, text, lab.PAST) for i, text in enumerate(body)]
    query = " OR ".join(lab.TERMS[case])
    # Build the control without even generating Sunday's rows.
    old, mixed = archive(past), archive(past)
    old.execute('PRAGMA query_only = 1')
    control = results(old, query)
    control_first = first_rows(old, query, control)
    assert control_first["low_id"] == control_first["high_id"]
    old_state = list(old.execute("SELECT rowid, body, stamp FROM wire ORDER BY rowid"))
    assert old_state == past
    xs = range(3) if case == "frequency" else range(1,65)
    leaders, series = [], []
    for i,x in enumerate(xs):
        future = lab.build(case, x)[len(body):]
        assert len(future) == 2 and all(d > lab.CUT for _, _, d in future)
        if not i:
            mixed.executemany("INSERT INTO wire(rowid,body,stamp) VALUES(?,?,?)", future)
        else:
            mixed.executemany("UPDATE wire SET body=? WHERE rowid=? AND stamp=?",
                              [(s, k, d) for k, s, d in future])
        mixed.commit()
        # No row below the date boundary is updated.
        assert list(mixed.execute("SELECT rowid, body, stamp FROM wire WHERE stamp<=? ORDER BY rowid",
                                  (lab.CUT,))) == past
        assert results(old, query) == control
        assert first_rows(old, query, control) == control_first
        rr = results(mixed, query)
        assert sorted(h[:3] for h in rr) == sorted(h[:3] for h in control)
        first = first_rows(mixed, query, rr)
        avg,df,_,pred=lab.independently_score(case, past+future)
        assert all(math.isclose(v,pred[row],abs_tol=1e-12,rel_tol=1e-12) for row,_,_,v in rr)
        if not edit:
            for mode, actual in [('global',rr),('snapshot',control)]:
                record=saved[case,x,mode]
                want=[(ord(h['id'])-64,h['body'],h['stamp'],h['score']) for h in record['hits']]
                assert len(actual)==len(want)
                assert all(a[:3]==b[:3] and math.isclose(a[3],b[3],abs_tol=1e-12,rel_tol=1e-12)
                           for a,b in zip(actual,want))
        scores={i:v for i,_,_,v in rr}
        diff=scores[2]-scores[1]
        lead=0 if abs(diff)<1e-12 else (1 if diff>0 else 2)
        leaders.append(lead)
        if case=='length':
            assert df=={'ferry':2} and len(past+future)==8
        else:
            assert avg==6 and df=={'harbor':2, 'ferry':x+1,'bridge':2}
        series.append(dict(x=x,avg=avg,raw_A=scores[1],raw_B=scores[2],delta=diff,
                           winner=lead,first=first))
    assert list(old.execute("SELECT rowid, body, stamp FROM wire ORDER BY rowid")) == old_state
    old.close()
    mixed.close()
    if case=='frequency':
        assert leaders==[2,0,1]
    else:
        tie=30 if edit else 32
        assert leaders==[1]*(tie-1)+[0]+[2]*(64-tie)
    # Primary contrast uses two strict winners. Neither conclusion relies on ties.
    assert series[0]["first"] == control_first
    assert all(series[0]["first"][k] != series[-1]["first"][k] for k in control_first)
    return {"case":case,"edited_friday":edit,"friday_sentences":body,
            "snapshot_first":control_first,
            "snapshot_rows":[dict(id=t[0],score=t[3]) for t in control],
            "distinct_snapshot_rankings_with_scores":1,"sweep":series}

def main(root):
    if not __debug__:raise SystemExit("Run without -O so assertions stay enabled.")
    saved = {(r['case'],r['x'],r['mode']):r for r in json.loads((root/'trace.json').read_text())['records']}
    result=[check('frequency',saved),check('length',saved),check('length',saved,True)]
    (root/'in-place.json').write_text(json.dumps(result,indent=2)+'\n')
    print('67 original conditions reproduced, including all returned scores. 3 read-only snapshots invariant.')
    print('Changing one past sentence moves the tie from 32 to 30. All 64 additional levels checked.')

if __name__=='__main__':
    arg=argparse.ArgumentParser(description=__doc__)
    arg.add_argument('--out',type=Path,default=Path(__file__).parent/'results')
    main(arg.parse_args().out)

