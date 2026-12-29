-- 093: the Prediction Agent bets every market of a game, not only the exact score.
--
-- The operator's correction (2026-12-09): a prediction is a probability for every
-- score, so the result, the goal lines, both teams to score, a team's goals and
-- the handicaps all have a fair price, and the agent bets whichever pays most over
-- it (arm "best", agent/prediction_agent.py; test H-ALL-MARKETS in
-- agent/prediction_backtest.py).
--
-- prediction_positions.kind said which exact-score cell a bet was on. It now also
-- says which kind of market: result, goals (a total), btts, team_goals, handicap.
-- `side` keeps its meaning for Yes/No markets and, for the others, says which of
-- the two listed outcomes was bought: 'yes' the first (Over, the named team),
-- 'no' the second. `cell` holds the outcome in words ("Over 2.5", "Both score").

begin;
set local lock_timeout = '5s';

alter table public.prediction_positions drop constraint if exists prediction_positions_kind_check;
alter table public.prediction_positions add constraint prediction_positions_kind_check
    check (kind in ('a', 'b', 'draw', 'other', 'result', 'goals', 'btts', 'team_goals', 'handicap', 'score'));

commit;

-- The two tests behind the arms, with their verdicts (applied 2026-12-09).
begin;
update public.research_hypotheses
   set status = 'rejected', verdict_at = now(),
       verdict = 'Test half (2026-11-01 to 12-08, real CLOB books at T-10): every arm below zero. YES10 -7.4% on 228 [-51, +42]; NO2 -6.6% on 5; the Grok way (Yes on the most likely score, every game) -8.3% on 3,260 [-15.1, -0.8]. The model predicts exact scores better than the exact-score books (log loss 0.1721 vs 0.1761) by less than the half-spread plus fee: a taker does not collect it. Method, not market: next is the model as a maker''s fair price, fills from the trade tape.'
 where title like 'H-EXACT-SCORE%' and status = 'pre_registered';

insert into public.research_hypotheses (title, description, rationale, source, status, verdict, verdict_at, created_by)
select 'H-ALL-MARKETS — a score prediction, from prices or from form, bet in whichever market pays most',
       'Predict the score distribution three ways (the Dixon-Coles fit to the game''s own 1X2 and O/U 2.5; Dixon-Coles on both teams'' league results, half-life 90 days; half and half), price both outcomes of every market of the game from it (result, half-line totals and team totals, handicaps, both teams to score, exact score), and buy the one outcome with the highest expected return after the 5% fee if it is 3%+ (5%, 10% secondary). Same books, split and gate as H-EXACT-SCORE (agent/prediction_backtest.py allmarkets, pre-registered in its docstring).',
       'The operator''s correction (2026-12-09): Grok read the teams (form, absences, the ground), and once a score is predicted any market can be bet, whichever pays best against the predicted probability.',
       'user', 'rejected',
       'Games the form model could read (1,731 of 8,700; test half): prices -9.1% on 514 [-36, +21]; form -24.7% on 782 [-48, +0.2]; blend -22.1% on 773 [-42, -1]. Form predicted every market worse than its own book (test log loss: result 0.588 vs 0.570, goals 0.359 vs 0.340, both score 0.700 vs 0.681); the price fit matched the books (0.571, 0.341, 0.681). The best-paying market is almost always a longshot the fit disagrees with structurally (Under 0.5, 0-0, deep handicaps). Method, not market: team form as Dixon-Coles reads it is already in the price and carries no news (absences, line-ups); next is a source for the news itself.',
       now(), 'claude'
where not exists (select 1 from public.research_hypotheses where title like 'H-ALL-MARKETS%');
commit;
