"""An optional, deliberately contaminated one-step training example. No language model."""
import argparse, csv, json, random
from fractions import Fraction
from pathlib import Path
from run import execute

def observe():
    # Matrix of top-1 document IDs from the two real FTS5 search conditions.
    lookup = {}
    for mode in ('snapshot','global'):
        for stamp in ('A','B'):
            # Document A is bridge. Adding two ferry mentions promotes A.
            row=execute('frequency',2 if stamp=='A' else 0,mode)
            lookup[mode,stamp]=row['hits'][0]['id']
    assert lookup=={('global','A'):'A',('global','B'):'B',
                    ('snapshot','A'):'B',('snapshot','B'):'B'}
    return lookup

def worlds(n_agree):
    """Equally likely worlds. The hidden event is fair. Later copy is assigned by construction."""
    return [(event,event if k<n_agree else other) for event,other in [('A','B'),('B','A')] for k in range(4)]

def best(obs,q):
    # Fixed treatment for ties and unvisited observations. No label is passed to the policy.
    return 'A' if q[obs,'A']>=q[obs,'B'] else 'B'

def train(mode,seed,episodes,lookup,trace=None):
    # Uniform random exploration. Only the chosen action's scalar reward is observed.
    rng=random.Random(seed)
    q={(obs,a):0. for obs in 'AB' for a in 'AB'}
    count=q.copy()
    training=worlds(3)
    for _ in range(episodes):
        event,stamp=rng.choice(training)
        obs=lookup[mode,stamp]
        action=rng.choice('AB')
        reward=int(action==event)
        count[obs,action]+=1
        q[obs,action]+=(reward-q[obs,action])/count[obs,action]
        if trace is not None:
            # This write-only audit log is invisible to the learner.
            trace.append((event,stamp,obs,action,reward))
    return {obs:best(obs,q) for obs in 'AB' if count[obs,'A']+count[obs,'B']>0}

def evaluate(mode,policy,lookup,p):
    # Enumerate the entire distribution after training. There is no sampling error here.
    ws=worlds(p)
    correct=sum(policy[lookup[mode,s]]==y for y,s in ws)
    return float(Fraction(correct,len(ws)))

def ledger(root,lookup,trained):
    """Replay the same exploration draws with each index. Export numbers from the film."""
    mixed,friday=[],[]
    for mode,record in [('global',mixed),('snapshot',friday)]:
        policy=train(mode,0,2048,lookup,record)
        expected=next(r for r in trained if r['seed']==0 and r['index']==mode)
        assert policy==expected['actions']
    assert len(mixed)==len(friday)==2048
    assert mixed[0]==('B','B','B','B',1)
    side={'A':'bridge','B':'ferry'}
    row={'A':1,'B':2}
    term={'A':'ferry','B':'tram'}
    with (root/'training.csv').open('w',newline='',encoding='utf-8') as out:
        w=csv.writer(out,lineterminator='\n')
        w.writerow(['trial','coin','sunday_term_twice','mixed_rowid','friday_rowid','guess','reward'])
        for trial,(a,b) in enumerate(zip(mixed,friday),1):
            event,stamp,obs,action,reward=a
            # The same uniform action is taken in either index. The observation
            # assigning its reward to a bin can differ.
            assert b==(event,stamp,'B',action,reward)
            assert obs==stamp and reward==int(action==event)
            w.writerow([trial,side[event],term[stamp],row[obs],row[b[2]],side[action],reward])

def main(root):
    if not __debug__:raise SystemExit('Run without -O.')
    lookup=observe()
    outcomes=[]
    for mode in ('global','snapshot'):
        for seed in range(32):
            policy=train(mode,seed,2048,lookup)
            rates=[evaluate(mode,policy,lookup,n) for n in [3,2,1]]
            outcomes.append(dict(seed=seed,index=mode,actions=policy,
                                 coupled=rates[0],independent=rates[1],reversed=rates[2]))
        sub=[r for r in outcomes if r['index']==mode]
        print(mode,'| exact mean reward under 3/4, 2/4 and 1/4 alignment')
        for col in ['coupled','independent','reversed']:
            v=[r[col] for r in sub]
            print(col, min(v),sum(v)/len(v),max(v))
        if mode=='snapshot':
            assert all(r['independent']==r['coupled']==r['reversed']==.5 for r in sub)
        else:
            assert all(r['actions']=={'A':'A','B':'B'} for r in sub)
            assert all((r['coupled'],r['independent'],r['reversed'])==(.75,.5,.25) for r in sub)
    out=dict(label='Constructed contextual bandit. Future correlation imposed. No LLM.',
             policy='Uniform exploration, per-observation sample-mean reward, greedy evaluation',
             episodes_per_run=2048,action_A='bridge',action_B='ferry',
             observation='Only the ID of the first eligible document',
             results=outcomes)
    root.mkdir(parents=True,exist_ok=True)
    ledger(root,lookup,outcomes)
    (root/'bandit.json').write_text(json.dumps(out,indent=2)+'\n')

if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--out',type=Path,default=Path(__file__).parent/'results')
    main(ap.parse_args().out)

