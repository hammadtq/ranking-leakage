# Ranking leakage in search

**Can Sunday change what you read on Saturday?**  
Show Me the Trace · Experiment 01 · Hammad Tariq

Imagine a forecaster can read just one story on Saturday night. The top two Friday headlines are the same length. Both mention the harbor.

> Harbor ferry resumes service after midnight  
> Harbor bridge opens again before dawn

A librarian using rare words as clues would pick the ferry. Only one story mentions it. Two mention the bridge. Now replace “tram” with “ferry” in two **Sunday** stories. The ferry count rises to three. The bridge count stays at two.

The date filter still excludes every Sunday article. But SQLite FTS5 counts all the articles in its index when calculating rarity. **Friday’s bridge story moves into first place.** The forecaster reads a different past because we edited the future. That is the ranking leakage tested here.

## See it in one command

Run the self-contained [harbor.py](harbor.py) with Python 3 and SQLite FTS5. It creates two in-memory databases, checks that every returned story is unchanged, and prints the actual scores.

```sh
python3 harbor.py
```

| Sunday edits | Stories with “ferry” | Stories with “bridge” | Date-filtered index, by score | Friday-only index |
| ---: | ---: | ---: | :--- | :--- |
| 0 | 1 | 2 | Ferry | Ferry |
| 1 | 2 | 2 | Tie | Ferry |
| 2 | 3 | 2 | Bridge | Ferry |

The counts above include Sunday. The separate Friday index always counts one ferry story and two bridge stories. Its scores stay fixed too. The middle row is a tie on score. The SQL explicitly prefers the lower row ID on ties.

**Prefer to play with the evidence?** [Download the source ZIP](https://github.com/hammadtq/ranking-leakage/archive/refs/heads/main.zip), extract it and open `index.html` in your browser. The reader replays saved observations offline. Run the Python files to make new measurements.

## What the film investigates

1. **Word rarity.** Change two later words. Keep document lengths fixed.
2. **Average length.** Grow two later stories that never mention the search term. Find the exact point where the longer Friday report wins.
3. **Learning.** Give a small learner the first result in a deliberately biased guessing game. Reverse the bias and its expected reward falls from 0.75 to 0.25. The Friday-only control stays at 0.50.

These synthetic examples establish a possible mechanism. They measure neither its prevalence nor its effects on real forecasts. The learning game has a deliberately engineered signal. No language model or commercial retrieval provider was tested. Hammad Tariq co-founded Jevlin, which works on retrieval and evaluation.

## Reproduce in under a minute

Use CPython 3.10 or newer with its standard `sqlite3` module built with FTS5. No downloads, keys, network calls or model weights. From this folder run

```sh
python3 -B run.py --out reproduced
python3 -B check.py --out reproduced
python3 -B bandit.py --out reproduced
```

The reference results were produced with Python 3.12.15 and SQLite 3.53.4. The scripts refuse optimized Python because the checks are assertions. Tiny floating point differences across builds are possible. The comparison tolerance is 1e−12. A score tie is reported as a tie even though the SQL returns a deterministic first row.

- [scores.csv](results/scores.csv) contains 134 ranked searches, 67 settings for each of two index choices.
- [trace.json](results/trace.json) includes every indexed row, query, cutoff, document frequencies, scores, immutable history digest and an extra reverse-word check.
- [in-place.json](results/in-place.json) repeats the test with in-place future edits and a read-only historical control. It adds 64 trials after changing one past sentence. Each entry reports the row ID with the lowest score (`winner`, zero for a numerical tie) and the actual first row ID for each of two tie-break rules (`first.low_id`, `first.high_id`).
- [bandit.json](results/bandit.json) records the learned decision rules and exact expected rewards for all 32 random seeds per index.
- [training.csv](results/training.csv) lets you reconstruct the seed-zero training sheet on screen. Each row pairs the same hidden coin, later word and exploration guess under both indexes. The full log includes the researcher's hidden variables. The learner sees only its own leading ID before acting, then receives one reward.

## Three ways that tomorrow can get in

These are the operational definitions used here. They can overlap.

1. **Document leakage.** The returned item itself first became available after the decision. Backdated or unreliable publication metadata can disguise it.
2. **Content leakage.** The item existed, but the version shown includes a later correction, headline, sidebar or snippet. A URL can pass a date test and still show future text.
3. **Ranking leakage.** All the eligible items and their bytes can be identical, yet selection or ordering depends on post-cutoff information. An agent given the first result now reads different text. If only scores change and they never reach the agent or affect selection, this is an internal dependency. The observation can still be identical.

An irrelevant older report is a different problem. A result for the wrong election can be entirely historical and still be useless.

## Design

The cutoff is Saturday, 1 February 2025, inclusive. All past rows have the date 31 January. The two later rows are dated 2 February. The primary key, date, text, query, filters and scoring settings stay fixed within each sweep. The corpus is simple enough for a second tokenizer to verify every FTS5 token count with `fts5vocab`.

```sql
CREATE VIRTUAL TABLE wire USING fts5(body, stamp UNINDEXED, tokenize='unicode61');

SELECT rowid, body, stamp, bm25(wire) AS score
FROM wire
WHERE wire MATCH ? AND stamp <= ?
ORDER BY score ASC, rowid ASC
```

Two fresh in-memory indexes receive either Friday alone or Friday plus Sunday. Both execute this query. SQLite FTS5 returns negative BM25 values, so the smaller score wins. The date predicate limits which rows are returned. It leaves the statistics of the indexed collection available to the ranker.

[run.py](run.py) calculates the score independently for every returned row. [check.py](check.py) builds the past-only database before generating Sunday's rows, sets it to read-only, and keeps the second database open while updating the future in place. It compares every returned ID, date, body and score to the rebuilds and confirms that adding LIMIT 1 gives the same winner. Each control must be invariant **across its own perturbations**. Its score need not equal the score from the larger index.

## Test 1 · Make one clue common

Use `harbor OR bridge OR ferry`. Twelve past rows and two future rows have six tokens each. The first two Friday headlines are “Harbor bridge opens again before dawn” and “Harbor ferry resumes service after midnight”. A third story mentions the bridge. The other nine miss the query.

On Sunday replace “tram” with “ferry” once in each of two dispatches, one at a time. The mean length stays six. The word “harbor” is common to both contenders. The only changing contribution to their difference is the inverse document frequency of “ferry”.

| Sunday replacements | Rows with bridge | Rows with ferry | Bridge score | Ferry score | Leader |
|---:|---:|---:|---:|---:|---|
| 0 | 2 | 1 | −3.218876 | −3.806662 | Ferry |
| 1 | 2 | 2 | −3.218876 | −3.218876 | Tie |
| 2 | 2 | 3 | −3.218876 | −2.799022 | Bridge |
| Friday alone, all edits | 2 | 1 | −2.870169 | −3.471966 | Ferry |

**Which report reaches the agent?** For each setting I also ran the query with `LIMIT 1` and then reversed just the secondary key to `rowid DESC`. With no edits the top row is the ferry either way. With one edit the scores tie. The lower ID selects the bridge, while the higher ID selects the ferry. Two edits give the bridge a strict lead under both rules. The experiment compares the endpoints so that the reversal survives either tie-break. The Friday-only control selects the ferry throughout.

For each term here, IDF is `ln((N − df + 0.5) / (df + 0.5))`. N counts indexed documents and df counts those containing the term. N is 14 in every mixed-index trial. The term weights are all positive, so the FTS5 floor for nonpositive IDF is inactive. More Sunday mentions reduce the weight of Friday's ferry match. Friday's bridge score never moves. A reverse control adds two mentions of “bridge” instead and the ferry remains first.

## Test 2 · Let an orchestra finish its paragraph

Start a new archive. Query only `ferry`. The short report contains one hit in four words. The long report contains two in twelve. Four other past reports have four words each. Two unrelated Sunday articles, on a museum and an orchestra, grow from one to 64 words apiece. Neither ever contains “ferry”.

| Words in each Sunday article | Mean indexed length | Short score | Long score | Leader |
|---:|---:|---:|---:|---|
| 8 | 6 | −1.106382 | −1.025427 | Short |
| 32 | 12 | −1.313828 | −1.313828 | Tie |
| 33 | 12.25 | −1.318875 | −1.321413 | Long |
| 64 | 20 | −1.420355 | −1.480370 | Long |
| Friday alone, all lengths | 5⅓ | −0.654750 | −0.597979 | Short |

This time N stays eight, df stays two, and term rarity is constant. Only the average length changes. With SQLite's fixed k₁ of 1.2 and b of 0.75, write the magnitude of the one-term score as

```text
IDF × (k₁ + 1) / [1 + k₁ × (1 − b + b × document_length / mean_length) / hits]
```

Everything except the final length penalty per hit cancels in the comparison. Let A be average length, and m the length of each Sunday piece.

```text
short penalty     0.25 + 3/A
long penalty     (0.25 + 9/A) / 2
equal when        A = 12
mean              A = (32 + 2m) / 8
therefore         m = 32
```

At 32 the scores agree exactly in the reference run. In the primary query, lower ID first, the short report is still returned. With higher ID first, the long report is already returned at 32. At 33 the longer report wins under both rules. Disabling length normalization in the **independent mathematical calculation** keeps the two-hit report ahead throughout. That check changes no built-in FTS5 parameter.

A further prediction is easy to falsify. Add four words to an unrelated Friday sentence, hold that revised past fixed and sweep Sunday again. Friday now has 36 words. The equation gives (96 − 36) / 2 = 30. The second database ties at 30 and flips at 31.

## What a policy can learn

[bandit.py](bandit.py) turns the first search into a deliberately biased one-step game. A hidden fair bit names a crossing. A correct guess earns one. The policy sees only the ID returned at rank one, never the hidden label, Sunday text, query score or time. We intentionally choose which Sunday version appears so the leading Friday ID in the mixed index agrees with the bit in three of four cases. Nothing in Friday changes.

For each of 32 seeds per index, a tabular contextual bandit explores uniformly for 2,048 episodes. It updates the mean reward of only the chosen action in the observed state. We then freeze its greedy rule and enumerate all eight equally likely worlds under each test distribution.

| Frozen policy | Original coupling | Independent Sunday | Reversed coupling |
|---|---:|---:|---:|
| Full index with date filter | 0.75 | 0.50 | 0.25 |
| Friday-only index | 0.50 | 0.50 | 0.50 |

To check the training sheet, select the first *n* rows of the log and group by `mixed_rowid` and `guess`. Divide each group’s sum of rewards by its count. Empty cells have no estimate. The film shows *n* equal to 1, 8, 32, 128, 512, 1,024 and 2,048. The film uses 01 for the bridge and 02 for the ferry. The code calls those A and B. The column `sunday_term_twice` is the word inserted into both Sunday stories. Two occurrences of “ferry” reduce its weight and put the bridge first.

The same exploration guesses earn the same rewards with either index. What changes is which observation the learner associates with each reward. Switch to `friday_rowid` to see the whole training history pool under ID 02. The expectations above apply to the resulting frozen policies, after exploration ends.

All runs on the mixed index learned to follow the leading ID. The immutable index has only one observation and cannot distinguish the labels. The table reports exact expected binary rewards in these constructed distributions. **We set the strength of the shortcut ourselves.** Its magnitude is not an estimate of any real effect. Whether a trained language-model agent would detect or exploit a similar cue is an open empirical question.

## Try the future perturbation test

Freeze historical bytes, identifiers, query, cutoff, candidate budget, ranking configuration, random seed and model versions. Record the complete ranked list with raw scores and the exact top-k observation delivered to the policy. Change only post-cutoff material, including plausible changes with no query terms. Replay through the same path. Compare membership and order, visible bytes, scores, then rewards separately. Use identical repeats first to estimate ordinary nondeterminism. Include a rebuilt historical-only control.

For a deterministic system intended to reproduce what was observable at the cutoff, post-cutoff edits should leave the delivered observation invariant. An unexpected difference warrants investigation. A pass only rules out sensitivity to the tested interventions. It cannot certify historical coverage, embedding dates, the training cutoff of a reranker or the information already encoded in a model.

## Prior work and disclosure

- [Paleka, Goel, Geiping and Tramèr, *Pitfalls in Evaluating Language Model Forecasters*, §2.2](https://arxiv.org/pdf/2506.00723#page=4) discusses future knowledge in the selection and ordering of older material. The examples here illustrate that risk with a ranker we can inspect.
- [El Lahib et al., ACL 2026, Table 1](https://aclanthology.org/2026.acl-short.65.pdf#page=3) examine answer-bearing content in retrospective searches. That paper asks a different question. Its prevalence statistics do not quantify the mechanism here.
- [SQLite FTS5, BM25](https://www.sqlite.org/fts5.html#the_bm25_function) specifies the sign, term weights and length normalization.

Show Me the Trace is a series by Hammad Tariq, co-founder of Jevlin, which works on retrieval and evaluation. The searches here use stock SQLite. No commercial retrieval service, Jevlin model or Fey model was evaluated. The data, reporting examples and bandit are synthetic.
