#!/usr/bin/env python3
"""Show Me the Trace 01. Synthetic newswire. CPython + sqlite3 with FTS5. No I/O outside the output folder."""
from collections import Counter
import argparse, csv, hashlib, json, math, pathlib, platform, re, sqlite3
from datetime import date

CUT = '2025-02-01'
PAST, FUTURE = '2025-01-31', '2025-02-02'
FIRST = [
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
SECOND = [
    "Ferry resumes at dawn",
    "Ferry workers say the last ferry will stay in service all winter",
    "Harbor market reopens Thursday",
    "Cold weather expected tomorrow",
    "Council releases budget estimates",
    "Pier repairs continue tonight",
]
WIRE = [
    "Museum staff unpack the ceramic pieces in a room behind the main gallery. Several people take turns to sign the register and carry the boxes to a waiting table. Inside each box a cotton sheet protects the painted surface during a long trip by road. The last piece goes into a cabinet beside the window where visitors can see its pattern in daylight throughout the entire summer season.",
    "The local orchestra returns to the town hall for an evening of music. Players arrive by train with cases on their shoulders. At the door the manager takes a list from the conductor and counts the chairs on stage. A line of school children waits in the lobby with tickets in hand. The doors open just as the clock above the square strikes seven in the early evening.",
]
TERMS = {"frequency": ("harbor","bridge","ferry"), "length": ("ferry",)}
SQL = """SELECT rowid, body, stamp, bm25(wire) AS score
FROM wire
WHERE wire MATCH ? AND stamp <= ?
ORDER BY score ASC, rowid ASC"""

def tokenize(s):
    # The toy corpus uses ASCII alphabetic words separated by a space or full stop.
    assert re.fullmatch('[a-zA-Z .]+',s)
    return re.findall('[a-z]+',s.lower())

def build(case, x, flip=False):
    """Only two reports change. First vary matching words, then only unrelated length."""
    if case == "frequency":
        old = FIRST
        assert 0 <= x <= 2
        later = [f"City {('ferry' if x>0 else 'tram')} workers seek new contract",
                 f"Night {('ferry' if x>1 else 'tram')} timetable changes next week"]
        if flip:
            later = [line.replace("ferry","bridge") for line in later]
        assert all(len(tokenize(x))==6 for x in old+later)
    else:
        assert case == "length" and 1 <= x <= 64
        old = SECOND
        later = [' '.join(line.split()[:x]) for line in WIRE]
        assert [len(tokenize(r)) for r in old] == [4,12,4,4,4,4]
        assert all(len(tokenize(s))==x and "ferry" not in tokenize(s) for s in later)
    return [(i+1,s,PAST if i<len(old) else FUTURE) for i,s in enumerate(old+later)]

def independently_score(case, rows, b=.75):
    counts = {i: Counter(tokenize(s)) for i,s,_ in rows}
    n = len(rows)
    avg = sum(sum(c.values()) for c in counts.values())/n
    dfs = {t:sum(c[t]>0 for c in counts.values()) for t in TERMS[case]}
    # All queried terms occur in fewer than half the documents in these examples.
    # FTS5's floor for nonpositive IDF is never used.
    assert all(0 < df < n/2 for df in dfs.values())
    weights = {t:math.log((n-df+.5)/(df+.5)) for t,df in dfs.items()}
    scores = {}
    for i,s,d in rows:
        c=counts[i]
        if d>CUT or not any(c[t] for t in dfs): continue
        size=sum(c.values())
        scores[i] = -sum(weights[t]*(c[t]*2.2)/(c[t]+1.2*(1-b+b*size/avg)) for t in dfs)
    return avg,dfs,weights,scores

def execute(case,x,mode="global",flip=False):
    assert mode in ("snapshot","global")
    universe=build(case,x,flip)
    old=[r for r in universe if r[2]<=CUT]
    rows=old if mode=="snapshot" else universe
    query=" OR ".join(TERMS[case])
    db=sqlite3.connect(":memory:")
    try:
        db.execute("CREATE VIRTUAL TABLE wire USING fts5(body, stamp UNINDEXED, tokenize='unicode61')")
        db.executemany("INSERT INTO wire(rowid,body,stamp) VALUES(?,?,?)",rows)
        hits=db.execute(SQL,(query,CUT)).fetchall()
        # Cross-check indexed lengths via FTS itself, including the unindexed date column.
        db.execute("CREATE VIRTUAL TABLE terms USING fts5vocab(wire,'instance')")
        sizes=dict(db.execute("SELECT doc,count(*) FROM terms GROUP BY doc"))
        assert sizes == {i:len(tokenize(s)) for i,s,_ in rows}
    finally:
        db.close()
    avg,dfs,w,calc=independently_score(case,rows)
    assert set(calc)=={r[0] for r in hits}
    for i,s,stamp,raw in hits:
        assert date.fromisoformat(stamp)<=date.fromisoformat(CUT)
        assert old[i-1]==(i,s,stamp)
        assert math.isclose(raw,calc[i],rel_tol=1e-12,abs_tol=1e-12), (raw,calc[i])
    assert {r[0] for r in hits[:2]}=={1,2}
    assert [r[0] for r in hits[2:]]==([3] if case=="frequency" else [])
    vals={i:v for i,_,_,v in hits}
    delta=vals[2]-vals[1] # positive favours A, since lower FTS5 scores win
    leader="tie" if abs(delta)<1e-12 else ("A" if delta>0 else "B")
    return dict(case=case,mode=mode,x=x,query=query,cutoff=CUT,
                history_sha256=hashlib.sha256(json.dumps(old,separators=(',',':')).encode()).hexdigest(),
                n=len(rows),avgdl=avg,df=dfs,idf=w,all_rows=rows,
                hits=[dict(id=chr(64+i),body=s,stamp=d,score=v) for i,s,d,v in hits],
                raw_A=vals[1],raw_B=vals[2],advantage_A=delta,leader=leader)

def main(dest):
    if not __debug__:raise SystemExit("Run without -O so assertions stay enabled.")
    dest.mkdir(parents=True,exist_ok=True)
    records=[]
    for case,xs in [("frequency",range(3)),("length",range(1,65))]:
        for x in xs:
            for mode in ("snapshot","global"):
                records.append(execute(case,x,mode))
        sub=[r for r in records if r['case']==case]
        assert len({r["history_sha256"] for r in sub})==1
        assert len({(r["raw_A"],r["raw_B"]) for r in sub if r["mode"]=="snapshot"})==1
        assert len({tuple(sorted((h['body'],h['stamp'],h['id']) for h in r['hits'])) for r in sub})==1
        if case=="frequency":
            assert [r["leader"] for r in sub if r["mode"]=="global"]==['B','tie','A']
            assert execute(case,2,flip=True)["leader"]=="B"
        else:
            for r in sub:
                x=r['x']
                assert r['leader']==("A" if r['mode']=="snapshot" or x<32 else ("tie" if x==32 else "B"))
                if r["mode"]=="global":
                    assert r["avgdl"]==4+x/4 and r["df"]=={"ferry":2}
                    _,_,_,s0=independently_score(case,r['all_rows'],b=0)
                    assert s0[2] < s0[1]  # analytical ablation, no FTS5 parameter changed
    meta=dict(sqlite=sqlite3.sqlite_version,python=platform.python_version(),sql=SQL,
              cases="Synthetic English text. Identical past across each pair of index choices.",
              count=len(records),extra_reverse_vocabulary_control=execute('frequency',2,flip=True))
    (dest/'trace.json').write_text(json.dumps(dict(meta=meta,records=records),indent=2)+'\n')
    cols=['case','mode','x','query','cutoff','n','avgdl','raw_A','raw_B','advantage_A','leader','history_sha256']
    with (dest/'scores.csv').open("w",newline="") as f:
        w=csv.DictWriter(f,fieldnames=cols,extrasaction="ignore",lineterminator="\n")
        w.writeheader(); w.writerows(records)
    print(f"Python {platform.python_version()} | SQLite {sqlite3.sqlite_version} | {len(records)} searches + reverse control passed")
    for r in records:
        if r['x'] not in (0,1,2,8,32,64) or (r['mode']=='snapshot' and r['x']!=1):continue
        print(f"{r['case']:10} {r['mode']:9} {r['x']:2}  {r['n']:2} {r['avgdl']:6.2f}  {r['raw_A']:+.6f}  {r['raw_B']:+.6f}  {r['leader']}")
if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out",type=pathlib.Path,default=pathlib.Path(__file__).resolve().parent/"results")
    main(ap.parse_args().out)
