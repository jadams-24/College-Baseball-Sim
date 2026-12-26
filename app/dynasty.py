"""Dynasty mode (2026-10-08): one full season of the engine's Phase 7 world, driven game by game so the user's
games can go through the manager screen while every other game is simmed, and the result equals the engine's own
season run (engine.season.simulate_season) for the same seed and decisions.

What makes that possible without touching the engine:
  * simulate_season spawns one seed per scheduled game from the season seed, independent of play order, and plays
    the schedule in date order; the dynasty plays the same list in the same order with the same seeds, each game
    through PlayerGameEngine.play (AI both sides) or, for the user's games, through app.connector.GameRunner on
    the same engine, Decider and seed (the connector's game equals the engine's: tests/test_app_connector.py);
  * the postseason (engine.world.World: conference tournaments, selection, bracket, NCAA tournament) calls a
    synchronous play_game; the dynasty runs that pipeline with a play_game that returns recorded results for the
    games already played, plays new games with the engine, and raises when it reaches a game of the user's team
    that the user wants to play. After that game ends, the pipeline is re-run from the start (same World seed,
    same call order, so the same committee draws) and continues from the recorded results: snapshot and replay at
    the tournament level, the same idea as the connector's.

Not exposed by the engine (listed, not reimplemented): per-batter runs and RBI outside a logged game (the simmed
games' box scores have no R/RBI columns; the user's games, narrated from the log, do), stolen bases per player,
pitcher wins/losses/saves, a player's class or year, handedness (Phase 3), an availability verdict for a pitcher
(the AI's rest rule is internal: the roster shows the last outing's date and pitches), fielder positioning.
"""
from __future__ import annotations

import functools
import pickle
import time
import zlib
from collections import Counter

import numpy as np

from app.connector import GameRunner, MANAGER_STATIC, _Pickler, _Unpickler
from app.timeline import box_score as runner_box, pitching_line, batting_line
from app.world import player_json, staff
from config import phase7
from engine.game2 import B_NCOL, P_NCOL, GameSession, PlayerGameEngine
from engine.league import build_league
from engine.control import AIController
from engine.manager import Manager
from engine.rpi import rpi as rpi_of
from engine.schedule import make_schedule
from engine.world import World as SeasonWorld, cancel_mask, schedule_mask

SAVE_VERSION = 1
STAGES = ("regular", "conf", "selection", "ncaa", "done")
from app import identity, calendar, schools, world_steps
from app import recruiting as app_recruiting
from app.world_steps import PauseEvent, StepContext

SIM_TARGETS = ("game", "day", "week", "regular", "conf", "selection", "end")
STOPS = ("week_end", "postseason", "selection")      # the auto-pause moments (Settings): stop there on a longer sim
POST_OFF = phase7.POST_OFFSETS


def _copy_seq(seq: np.random.SeedSequence) -> np.random.SeedSequence:
    """A fresh copy of a SeedSequence: its spawn counter restarts, so the k-th spawn is the same every run."""
    return np.random.SeedSequence(seq.entropy, spawn_key=seq.spawn_key, pool_size=seq.pool_size)


def _child(seq: np.random.SeedSequence, k: int) -> np.random.SeedSequence:
    """The (k+1)-th child seq.spawn would give: spawn_key extended by k."""
    return np.random.SeedSequence(seq.entropy, spawn_key=tuple(seq.spawn_key) + (k,), pool_size=seq.pool_size)


RISK_MIN_GAMES = 10                      # display: a team's games before its players' playing-time pace is read
BAT_DEV, PIT_DEV = ("contact", "power", "eye", "avoid_k", "speed", "glove", "arm"), ("stuff", "control", "movement", "stamina")      # the ratings that develop (config.phase8.DEV_RATES)
UPSIDE_HIGH, UPSIDE_MEDIUM = 4.0, 1.5    # display cuts of the Upside level on the mean projected gain, rating points
RISK_LOW, RISK_MEDIUM = .75, .55         # display cuts of the Risk of Leaving level on the chance to return


class UserGame(Exception):
    """The postseason pipeline reached a game of the user's team: (call index, home, away, date, neutral, stage)."""

    def __init__(self, k, h, a, date, neutral, stage):
        super().__init__("user game")
        self.k, self.h, self.a, self.date, self.neutral, self.stage = k, h, a, date, neutral, stage


class StopAt(Exception):
    """The pipeline reached the stage the sim target stops before."""


class _Adapter:
    """What GameRunner needs from a world: the engine, the config, team lookup, the players of a game."""

    def __init__(self, dyn: "Dynasty"):
        self.dyn = dyn

    @property
    def eng(self):
        return self.dyn.eng

    @property
    def cfg(self):
        return self.dyn.cfg

    @property
    def seed(self):
        return self.dyn.seed

    @property
    def league(self):
        return self.dyn.league

    def team(self, tid: int):
        return self.dyn.league.teams[tid]

    def game_pids(self, home, away) -> list:
        return [p.pid for t in (home, away) for p in t.batters + staff(t)]

    def season_stats(self, p, rows) -> dict | None:
        """The player's season line before the game in progress (the accumulator rows at the game's creation)."""
        if rows is None:
            return None
        b, pr = rows
        return _bat_stats(b) if p.side == "bat" else _pit_stats(pr)


def _game_record(g, st, i, box, user_played: bool) -> dict:
    line = {"away": [], "home": []}
    for inn, half, runs, _ in st.half_innings:
        line["away" if half == "T" else "home"].append(int(runs))
    return {"i": i, "date": int(g.date), "week": int(g.week), "day": int(g.day), "weekend": bool(g.weekend),
            "home": int(g.home), "away": int(g.away), "hr": int(st.score["home"]), "ar": int(st.score["away"]),
            "inning": int(st.inning), "run_rule": bool(st.ended_by_run_rule), "line": line,
            "hits": {s: int(st.hits[s]) for s in ("away", "home")}, "errors": {s: int(st.errors[s]) for s in ("away", "home")},
            "box": box, "user": user_played, "stage": "regular", "neutral": False}


class PreferredLineupController(AIController):
    """The user's team when the AI plays its game with a preferred lineup set (the Lineup tab, 2026-11-26): the
    AI manager answers every decision but the starting lineup, which is the user's nine in his batting order. The
    engine positions each decision's random stream by itself, so skipping the AI's lineup draw moves no later draw.
    A preferred player who is no longer on the roster sends the whole decision back to the AI."""

    def __init__(self, decider, pids):
        super().__init__(decider)
        self.pids = list(pids)

    def answer(self, kind: str, state, rng, *args):
        if kind == "lineup":
            tm = state.team_obj[args[0]]
            by = {p.pid: p for p in tm.batters}
            if len(self.pids) == 9 and all(pid in by for pid in self.pids):
                if getattr(self.dec, "start_markov", None):
                    self.dec.last_lineup[tm.tid] = set(self.pids)      # the AI's start persistence reads the last starters
                return [by[pid] for pid in self.pids]
        return super().answer(kind, state, rng, *args)


class Dynasty:
    """One dynasty: the D1 world of a seed, the user's team, the season in progress, its results and the saves."""

    def __init__(self, cfg, seed: int, name: str = ""):
        self.cfg, self.seed, self.name = cfg, int(seed), name
        ss = np.random.SeedSequence(self.seed)
        s_league, s_sched, s_games = ss.spawn(3)
        self.league = build_league(cfg, np.random.Generator(np.random.PCG64(s_league)))
        self._s_sched, self._s_games = s_sched, s_games
        self._s_cancel, self._s_post, self._s_len = ss.spawn(3)
        self.real_conf = {tid: c for tid, (_, c, _) in enumerate(cfg.teams)}
        self.tid: int | None = None
        self.year = 1
        self.created = time.time()
        self.schedule = []
        self.skip = np.zeros(0, bool)
        self.persuade: dict = {}                 # pid -> whether the offseason's persuasion attempt kept him (Players Leaving)
        self.rotation = False                    # the user set his own rotation this season (the Lineup tab): his weekend starters go in order
        self.juniors = None                      # last year's board of high-school juniors, this year's seniors (app/recruiting.py)
        self.recruit: dict | None = None         # this year's recruiting boards (app/recruiting.py)
        self.archive: dict | None = None         # what the dynasty remembers across years (app/history.py)
        self.pref_lineup: list | None = None     # the user's preferred starting nine in batting order (the Lineup tab); None: the AI picks
        self.dropped = np.zeros(0, bool)         # the midweek slots a team never scheduled (engine.world.schedule_mask): part of skip, never shown
        self.seeds: list = []
        self.pos = 0
        self.results: dict = {}          # schedule index -> game record
        self.reg_games: list = []        # (date, home, away, hr, ar, False, "regular") in play order (engine.world.World)
        self.post_calls: list = []       # recorded postseason play_game results, in call order
        self.post: dict = {}             # the postseason's computed pieces as they become known
        self.stage = "regular"
        self.today = 0                   # the world's date (days since the opening week's Monday): the day loop's position
        self.steps_done: list = []       # world steps finished today (a paused step is not; it resumes on the next call)
        self.last_pause: dict | None = None   # the auto-pause event the last advance stopped on
        self.stop_requested = False           # "Stop at next pause" (app): the advance loop stops at its next clean point
        self.pending: dict | None = None # the user's game waiting to be played or simmed
        self.runner: GameRunner | None = None
        self.news: list = []
        self.splits: dict = {}           # pid -> {"L": row, "R": row}: plate appearances by the opponent's hand, counted from the game logs
        self.eng = self.mgr = None
        self.bstats = self.pstats = None
        self.adapter = _Adapter(self)

    # ---- construction ------------------------------------------------------------------------
    def start(self, tid: int) -> None:
        """The user's team is picked: build the season (schedule, the games each team drops, cancellations)."""
        if self.tid is not None:
            raise ValueError("the dynasty has started")
        self.tid = int(tid)
        if app_recruiting.active(self):
            app_recruiting.name_players(self)
            app_recruiting.shape_players(self)
        self._start_season()
        ensure_money(self)

    def _start_season(self) -> None:
        """The season of this year's league from this year's seeds: schedule, the games each team drops, the engine."""
        cfg, league = self.cfg, self.league
        self.schedule = make_schedule(cfg, league, np.random.Generator(np.random.PCG64(self._s_sched)))
        dropped = schedule_mask(self.schedule, len(league.teams), np.random.Generator(np.random.PCG64(self._s_len)))
        # no canceled games in dynasty play (owner decision 2026-11-26, config.phase7.DYNASTY_CANCELLATIONS); the
        # realism reports keep the real rates
        if phase7.DYNASTY_CANCELLATIONS:
            canceled = cancel_mask(self.schedule, np.random.Generator(np.random.PCG64(self._s_cancel))) & ~dropped
        else:
            canceled = np.zeros(len(self.schedule), bool)
        self.skip = canceled | dropped
        self.dropped = dropped
        self.seeds = self._s_games.spawn(len(self.schedule))
        self.today = int(self.schedule[0].date) if self.schedule else 0
        self._build_engine()

    # ---- the next year (Phase 8: class years and turnover, engine/roster.py) ---------------------------------
    def camp_open(self) -> bool:
        """The offseason has run and the user's cuts are still to make (engine.roster camps)."""
        return self.tid in getattr(self.league, "camps", {})

    def begin_offseason(self) -> dict:
        """After Omaha: the offseason up to the user's cuts. Every player returns with the rate of his class, role and
        playing time and moves up a class on the five-year clock, returners develop, the others leave and newcomers
        take their roster slots; every program brings extra players to camp and the AI programs cut back at once
        (engine.roster apply_offseason). The user's camp stays open for `finish_offseason`. The finished year goes to
        `history`. Returns the user's team's departures and arrivals."""
        from engine import roster
        if self.stage != "done":
            raise ValueError("the season is not over")
        if self.camp_open():
            raise ValueError("the offseason has run: make your cuts")
        if any(getattr(t, "tb", None) is None for t in self.league.teams) or not all(getattr(p, "year", "") for p in self.league.players):
            raise ValueError("this dynasty was started before class years existed: start a new dynasty to play Year 2")
        done = summary_json(self)
        self._money_recs = money_records(self)                 # the finished year's records: winning moves the pools (program.money)
        hist = getattr(self, "history", [])
        hist.append({k: done[k] for k in ("year", "team", "record", "conf_record", "rpi_rank", "result", "conference_champion", "champion", "runner_up")})
        self.history = hist
        nxt = self.year + 1
        plan, kept = self.off_plan(), {pid for pid, ok in self.persuade.items() if ok}
        self._uid_before = {p.pid: p.uid for p in self.team.batters}
        from app import history
        history.close_season(self, plan, kept, self._money_recs)       # careers, awards, records and where the leavers went
        s_apply = self._off_seeds(nxt)[1]
        off_rng = np.random.Generator(np.random.PCG64(s_apply))
        if app_recruiting.active(self):                         # Phase 9: the newcomers are the players who chose each program
            info = app_recruiting.finish(self, plan, kept, off_rng, self._money_recs)
        else:
            info = roster.apply_offseason(self.cfg, self.league, plan, off_rng, kept=kept, hold={self.tid}, records=self._money_recs)      # the season's results move the programs too
        self.persuade, self._plan, self._risk = {}, None, None
        self.offseason = dict(info["teams"][self.tid], year=nxt, left_by_class=info["left"], arrived_by_class=info["arrived"], returned=info["returned"], persuaded=len(kept), class_rank=info.get("class_rank"), coaches=info.get("coaches") or [], review=done["leaders"])      # the finished year's leaders: newcomers now sit in some of their roster slots
        if not self.camp_open():                 # camp off (config.phase8): nothing to cut
            self._next_season()
        return self.offseason

    def finish_offseason(self, cut_uids=None) -> dict:
        """The user's cuts (the AI's choice when None), then the next season: its own seeds, schedule, engine and
        Decider, and empty stats."""
        from engine import roster
        if not self.camp_open():
            raise ValueError("there is no camp to cut")
        nxt = self.year + 1
        cuts = roster.auto_cuts(self.cfg, self.league, self.tid) if cut_uids is None else [int(u) for u in cut_uids]
        rng = np.random.Generator(np.random.PCG64(np.random.SeedSequence(entropy=self.seed, spawn_key=(8, nxt, 7))))
        before = {x[0] for x in self.offseason["arrived"]} | {n.uid for n in self.league.camps[self.tid] if n.last_dev is None or n.uid not in self._last_uids()}
        from app import history
        cutting = [p for p in roster.camp(self.league, self.tid) if p.uid in set(cuts)]
        gone = roster.cut_roster(self.cfg, self.league, self.tid, cuts, rng)          # raises ValueError on illegal cuts
        history.close_cuts(self, cutting)
        movers = app_recruiting.movers(self, set(self._last_uids()) - set(cuts))
        t = self.team
        self.offseason["cut"] = gone
        self.offseason["arrived"] = [(n.uid, n.name, n.year, n.group, n.pos) for n in t.batters + staff(t) if n.uid in before]
        self.offseason["movers"] = movers
        self._next_season()
        self.news += [{"date": self.date_now(), "text": x} for x in movers]
        from config.phase9 import COACHES
        self.news += [{"date": self.date_now(), "text": f"{dict(COACHES)[role]} {out} takes another job. {came} replaces him."} for role, out, came in self.offseason.get("coaches", [])]
        return self.offseason

    def _last_uids(self) -> set:
        """The players who were on the user's roster in the season just finished (its careers, app/history.py)."""
        from app import history
        return {uid for uid, lines in history.of(self)["careers"].items() if any(x[0] == self.year and x[1] == self.tid for x in lines)}

    def _next_season(self) -> None:
        nxt = self.year + 1
        _, _, self._s_sched, self._s_games, self._s_cancel, self._s_post, self._s_len = self._off_seeds(nxt)
        self.year = nxt
        self.rotation = False                    # new arms, new roles: the staff's order until the coach sets his
        from app import history
        history.prune(self)
        uid_before = getattr(self, "_uid_before", {})
        # the preferred lineup stands only if all nine are back (a newcomer takes a leaver's roster slot)
        if self.pref_lineup and any(self._player(pid).uid != uid_before.get(pid) for pid in self.pref_lineup):
            self.pref_lineup = None
        self.pos, self.results, self.reg_games, self.post_calls, self.post = 0, {}, [], [], {}
        self.stage, self.pending, self.runner, self.news, self.splits = "regular", None, None, [], {}
        self.steps_done, self.last_pause, self.stop_requested, self.board_history = [], None, False, {}
        self.bstats = self.pstats = None
        self.mgr = None
        self._players = None
        self._start_season()
        from program import money
        if getattr(self.league, "money", None) is None:
            ensure_money(self)
        else:
            money.offseason(self.cfg, self.league, self.year, getattr(self, "_money_recs", None))
        self._money_recs = None

    def new_year(self) -> dict:
        """The whole offseason at once, the AI making the user's cuts (tests, and a user who skips camp)."""
        if not self.camp_open():
            self.begin_offseason()
        if self.camp_open():
            self.finish_offseason(None)
        return self.offseason

    # ---- who stays and who leaves (Phase 8: engine/roster.py plan_offseason; plans/phase8_retention_2026-11-26.md) ----
    def _off_seeds(self, nxt: int) -> tuple:
        """The seeds of the offseason into year `nxt` and of that year: (plan, apply, schedule, games, cancellations,
        postseason, schedule length). A function of the dynasty's seed and the year only."""
        ss = np.random.SeedSequence(entropy=self.seed, spawn_key=(8, nxt))        # this year's own seeds, apart from year 1's
        s_turn, *rest = ss.spawn(6)
        return (*s_turn.spawn(2), *rest)

    def _team_games(self) -> tuple:
        """(played, scheduled) regular-season games by team."""
        n = len(self.league.teams)
        played, sched = [0] * n, [0] * n
        for _, h, a, *_ in self.reg_games:
            played[h] += 1; played[a] += 1
        for g, skip in zip(self.schedule, self.skip):
            if not skip:
                sched[g.home] += 1; sched[g.away] += 1
        return played, sched

    def usage(self) -> dict | None:
        """pid -> the season's plate appearances (batters) or batters faced (pitchers), the playing time the stay
        rates read. During the regular season it is the pace over the team's schedule; before a team's tenth game
        there is no pace yet (None: the role-rank buckets). After the regular season, the totals."""
        from engine.game2 import B_PA, P_BF
        played, sched = self._team_games()
        if self.stage == "regular" and 2 * len(self.reg_games) < RISK_MIN_GAMES * len(self.league.teams):
            return None                                       # the league has not averaged ten games a team yet
        out = {}
        for t in self.league.teams:
            f = sched[t.tid] / played[t.tid] if self.stage == "regular" and played[t.tid] else 1.0
            for p in t.batters:
                out[p.pid] = self.bstats[p.pid][B_PA] * f
            for p in staff(t):
                out[p.pid] = self.pstats[p.pid][P_BF] * f
        return out

    def risk(self) -> dict:
        """pid -> (stay rate, playing-time bucket) for every player, as the offseason will read them if the season
        ended on this pace. Cached per game count."""
        from engine import roster
        key = (self.year, len(self.reg_games), len(self.post_calls), self.stage)
        if getattr(self, "_risk", None) is None or self._risk[0] != key:
            b = roster.buckets(self.league, self.usage())
            self._risk = (key, {p.pid: (roster.stay_rate(p, b[p.pid]), b[p.pid]) for p in self.league.players})
        return self._risk[1]

    def off_plan(self) -> dict:
        """The offseason's plan once the season is over (who leaves in the whole league): the same draw every time it
        is asked, so the Players Leaving list, the persuasion and the turnover agree, in this process or after a load."""
        from engine import roster
        if self.stage != "done":
            raise ValueError("the season is not over")
        if self.camp_open():
            raise ValueError("the offseason has run: make your cuts")
        if getattr(self, "_plan", None) is None or self._plan[0] != self.year:
            s_plan = self._off_seeds(self.year + 1)[0]
            self._plan = (self.year, roster.plan_offseason(self.league, np.random.Generator(np.random.PCG64(s_plan)), self.usage(), self.cfg))
        return self._plan[1]

    def persuade_left(self) -> int:
        from config import phase8
        return phase8.PERSUADE_ATTEMPTS - len(self.persuade)

    def persuade_player(self, pid: int) -> bool:
        """One attempt to keep a leaving player of the user's team (owner decision 2026-11-26: one per player, a
        fixed number per offseason). It succeeds with the player's own stay rate (GUESS, config.phase8), drawn from
        the player's own stream so the order of attempts changes nothing."""
        plan = self.off_plan()
        p = self._player(pid)
        if p is None or p.team != self.tid:
            raise ValueError("not a player of your team")
        if plan[pid]["stays"]:
            raise ValueError("he is not leaving")
        if p.year == "5th":
            raise ValueError("his five years are up")
        if (plan[pid].get("draft") or {}).get("signed"):
            raise ValueError("he signed a pro contract")
        if (app_recruiting.boards(self) or {}).get("portal") is not None:
            raise ValueError("the portal is open: the players leaving have left")
        if pid in self.persuade:
            raise ValueError("one attempt per player")
        if self.persuade_left() <= 0:
            raise ValueError("no persuasion attempts left")
        u = np.random.Generator(np.random.PCG64(np.random.SeedSequence(entropy=self.seed, spawn_key=(8, self.year + 1, 9, int(p.uid))))).random()
        self.persuade[pid] = bool(u < plan[pid]["p"])
        return self.persuade[pid]

    def _build_engine(self) -> None:
        n = len(self.league.players)
        if self.bstats is None:
            self.bstats = [[0] * B_NCOL for _ in range(n)]
            self.pstats = [[0] * P_NCOL for _ in range(n)]
        self.eng = PlayerGameEngine(self.cfg, self.league, self.bstats, self.pstats)
        # The engine's per-player-per-opponent trial counts (the Phase 4 report's opponent adjustment) are a
        # preallocated 80 MB array that a season pages in entirely; play only increments it, nothing reads it. A
        # dynasty does not report, so it hands the engine a zero-strided view over one cell: every increment lands
        # there and the memory stays out (the 512 MB host). Not an engine change: the engine's own attribute, replaced.
        ot = self.eng.opp_trials
        self.eng.opp_trials = np.lib.stride_tricks.as_strided(np.zeros(1, dtype=ot.dtype), shape=ot.shape, strides=(0, 0, 0, 0), writeable=True)
        # The report-only accumulators (config.diagnostics, speed pass 2026-10-09) are off for dynasty play (owner
        # decision 2026-11-26): they draw nothing and feed no decision, so the games, box scores, season stats and
        # standings are identical (tests/test_speed.py), and every simmed game is faster. The engine's own attribute,
        # set on this dynasty's engine only: the reports and gates, which need them, build their own engines.
        self.eng.diag = False
        if self.mgr is None:
            self.mgr = Manager(self.cfg)

    # ---- the regular season ------------------------------------------------------------------
    @property
    def team(self):
        return self.league.teams[self.tid]

    def tname(self, tid: int) -> str:
        """Display name of a team: the real school (app/schools.py); the engine's name only without the identity file."""
        return schools.team_name(tid, self.league.teams[tid].name)

    def tabbr(self, tid: int) -> str:
        d = schools.display(tid)
        return d["abbr"] if d else "".join(w[0] for w in self.league.teams[tid].name.split())[:4].upper()

    def mine(self, g) -> bool:
        return self.tid in (g.home, g.away)

    def last_date(self) -> int:
        return max(g.date for g in self.schedule)

    def _rows(self, home, away) -> dict:
        return {p.pid: (list(self.bstats[p.pid]), list(self.pstats[p.pid])) for t in (home, away) for p in t.batters + staff(t)}

    def _box_from_rows(self, before: dict, home, away) -> dict:
        """The game's lines as row differences (the engine's accumulators), int16 arrays: compact for 8,000 games."""
        out = {}
        for side, t in (("home", home), ("away", away)):
            bat, pit = [], []
            for p in t.batters + staff(t):
                b0, p0 = before[p.pid]
                db = [x - y for x, y in zip(self.bstats[p.pid], b0)]
                dp = [x - y for x, y in zip(self.pstats[p.pid], p0)]
                if any(db):
                    bat.append([p.pid] + db)
                if any(dp):
                    pit.append([p.pid] + dp)
            out[side] = {"bat": np.array(bat, dtype=np.int32).reshape(-1, 1 + B_NCOL), "pit": np.array(pit, dtype=np.int32).reshape(-1, 1 + P_NCOL)}
        return out

    def _play_logged(self, rng, home, away, weekend, **kw):
        """The engine's play() (a GameSession run to the end, the AI on both sides) with the game log kept, so the
        plate appearances can be counted by the opponent's hand (the splits, app-side; the draws are the same)."""
        if self.tid in (home.tid, away.tid) and not kw.get("tournament"):
            self._plan_rotation(kw.get("week", 0), weekend)
        ctrl = None
        if getattr(self, "pref_lineup", None) and self.tid in (home.tid, away.tid):
            # the user's preferred lineup when the AI plays his game; no preference: the engine's own default (both sides the AI)
            ctrl = {s: (PreferredLineupController(self.mgr, self.pref_lineup) if t.tid == self.tid else AIController(self.mgr))
                    for s, t in (("home", home), ("away", away))}
        sess = GameSession(self.eng, rng, home, away, weekend, self.mgr, log=True, controllers=ctrl, **kw)
        sess.run()
        self._count_splits(sess.log)
        return sess.st

    # the players by pid and the team each plays for (display lookups; rebuilt on load)
    @property
    def players(self) -> dict:
        if getattr(self, "_players", None) is None:
            self._players = {p.pid: (p, t.tid) for t in self.league.teams for p in t.batters + staff(t)}
        return self._players

    def _count_splits(self, log) -> None:
        """Count each plate appearance of the log for the batter (by the pitcher's hand) and the pitcher (by the
        side the batter hit from): PA, AB, H, 2B, 3B, HR, BB, HBP, K. Display only (the player page's splits)."""
        if not log:
            return
        players = self.players
        for e in log:
            if e[0] != "pa":
                continue
            _, _, bpid, ppid, res, _, _ = e
            batter, pitcher = players[bpid][0], players[ppid][0]
            if not getattr(batter, "bats", "") or not getattr(pitcher, "throws", ""):
                continue
            side = PlayerGameEngine.side_used(batter, pitcher)
            for pid, key in ((bpid, pitcher.throws), (ppid, side)):
                row = self.splits.setdefault(pid, {}).setdefault(key, [0] * 9)
                row[0] += 1
                if res not in ("BB", "HBP", "SF", "SH"):
                    row[1] += 1
                if res in ("1B", "2B", "3B", "HR"):
                    row[2] += 1
                if res == "2B":
                    row[3] += 1
                elif res == "3B":
                    row[4] += 1
                elif res == "HR":
                    row[5] += 1
                elif res == "BB":
                    row[6] += 1
                elif res == "HBP":
                    row[7] += 1
                elif res == "K":
                    row[8] += 1

    def _play(self, i: int, runner: GameRunner | None = None) -> dict:
        """Play scheduled game i: with the engine (AI both sides) or from the user's finished runner."""
        g = self.schedule[i]
        home, away = self.league.teams[g.home], self.league.teams[g.away]
        if runner is None:
            before = self._rows(home, away)
            rng = np.random.Generator(np.random.PCG64(self.seeds[i]))
            st = self._play_logged(rng, home, away, g.weekend, week=g.week, day=g.day, date=g.date)
            box = self._box_from_rows(before, home, away)
            rec = _game_record(g, st, i, box, False)
        else:
            if not runner.over:
                raise ValueError("the game is not over")
            st = runner.base.st
            self._count_splits(runner.base.log)
            box = self._box_from_rows(runner.base_rows, home, away)
            rec = _game_record(g, st, i, box, True)
            rec["full_box"] = runner_box(runner)        # narrated: R, RBI and the play-by-play
        self.results[i] = rec
        self.reg_games.append((g.date, g.home, g.away, rec["hr"], rec["ar"], False, "regular"))
        if self.mine(g):
            self._news_for(rec)
        return rec

    def next_index(self) -> int | None:
        """The next scheduled game not yet played (skipping dropped and canceled ones, and games the background
        sim played ahead of the user's), or None."""
        i = self.pos
        while i < len(self.schedule) and (self.skip[i] or i in self.results):
            i += 1
        return i if i < len(self.schedule) else None

    def background_plan(self) -> list:
        """The games to sim while the user plays the pending one: the rest of that week's games that follow it in
        schedule order and do not depend on it. A game depends on the pending game when one of its teams plays in
        the pending game, or in any earlier game that is itself deferred (the chain: the opponent's next game, the
        opponent of that game's next game, and so on). Everything else involves teams whose state the pending game
        cannot touch (per-game seeds; the engine's accumulators and the Decider's rest history, rotation plans and
        counters are per player or per team), so playing it ahead gives the engine's results
        (tests/test_app_dynasty.py plays the user's games with the background sim running). Postseason games are
        never simmed ahead: a bracket's later games depend on its earlier ones."""
        if self.pending is None or self.pending["stage"] != "regular" or self.stage != "regular":
            return []
        i0 = self.pending["i"]
        g0 = self.schedule[i0]
        week = self._week_of(g0.date)
        waiting = {g0.home, g0.away}            # teams with a deferred game behind them
        out = []
        for i in range(i0 + 1, len(self.schedule)):
            g = self.schedule[i]
            if self._week_of(g.date) != week:
                break
            if self.skip[i] or i in self.results:
                continue
            if g.home in waiting or g.away in waiting:
                waiting.update((g.home, g.away))
                continue
            out.append(i)
        return out

    # ---- the preferred lineup (the Lineup tab) ----------------------------------------------------------
    def default_lineup(self) -> list:
        """The AI's everyday nine in its batting order (the regulars by hitting value); the AI rests some of them
        game to game at the real rates."""
        from config.phase2 import N_REGULARS
        return [p.pid for p in sorted(self.team.batters[:N_REGULARS], key=lambda p: p.bat_order)]

    def set_lineup(self, pids) -> None:
        """Nine distinct batters of the user's team in batting order, or None to hand the lineup back to the AI."""
        if pids is None:
            self.pref_lineup = None
            return
        pids = [int(x) for x in pids]
        own = {p.pid for p in self.team.batters}
        if len(pids) != 9 or len(set(pids)) != 9 or not set(pids) <= own:
            raise ValueError("a lineup is nine different batters of your team, in batting order")
        self.pref_lineup = pids

    # ---- the rotation (the Lineup tab) -------------------------------------------------------------------
    def set_rotation(self, weekend, midweek) -> None:
        """The user's own rotation, or None for the staff's order (by talent). Roles change at once; a weekend series in
        progress keeps the starters already planned for it."""
        from engine import roster
        if self.runner is not None:
            raise ValueError("finish the open game first")
        t = self.team
        if weekend is None:
            q = sorted(staff(t), key=lambda p: (-roster._PIT_QUALITY(p), p.pid))
            sp = [p for p in q if p.group != "rp"]                     # the staff's starters, best first
            n = len(t.weekend_sp)
            roster.set_rotation(self.league, self.tid, [p.pid for p in sp[:n]], [p.pid for p in sp[n:]])
            self.rotation = False
            return
        roster.set_rotation(self.league, self.tid, weekend, midweek)
        self.rotation = True

    def _plan_rotation(self, week: int, weekend: bool, mgr=None) -> None:
        """With the user's own rotation, his weekend starters go in his order: the series plan the Decider would draw is set to it."""
        if getattr(self, "rotation", False) and weekend:
            t = self.team
            (mgr or self.mgr).series_plan.setdefault((self.tid, int(week)), [(p, k + 1) for k, p in enumerate(t.weekend_sp)])

    def my_games(self) -> list:
        return [i for i, g in enumerate(self.schedule) if self.mine(g) and not self.skip[i]]

    def _week_of(self, date: int) -> int:
        return int(date) // 7

    LONG_TARGETS = ("regular", "conf", "selection", "end")

    def sim_goal(self, target: str, pause_mine: bool = True, stops=()) -> int | None:
        """How many regular-season games a sim toward `target` plays before its first stop (the user's next game,
        the end of the day or the week, the end of the regular season), for the loading panel's percent. None
        outside the regular season, where the number of games is not known ahead (the postseason's brackets)."""
        if self.stage != "regular" or not len(self.schedule):
            return None
        todo = [i for i in range(self.pos, len(self.schedule)) if not self.skip[i] and i not in self.results]
        if not todo:
            return None
        ends = [len(todo)]                                                    # the end of the regular season
        mine = next((k for k, i in enumerate(todo) if self.mine(self.schedule[i])), None)
        if mine is not None and (pause_mine or target == "game"):
            ends.append(mine if pause_mine else mine + 1)                     # before the user's game, or through it when the AI plays it
        first = int(self.schedule[todo[0]].date)
        if target == "day":
            ends.append(sum(1 for i in todo if int(self.schedule[i].date) <= max(first, int(self.today))))
        if target == "week" or (target in self.LONG_TARGETS and "week_end" in stops):
            last = int(self.today) + (6 - int(self.today) % 7)
            ends.append(sum(1 for i in todo if int(self.schedule[i].date) <= last))
        return min(ends) or None

    def advance(self, target: str, pause_mine: bool = True, progress=None, stops=()) -> dict:
        """Sim toward `target` (SIM_TARGETS): the next game of the user's team, the end of this day, the end of this
        week, the end of the regular season, the conference tournaments, Selection Monday, the end of the season.
        The regular season runs as a loop over calendar days, each day running the registered world steps in order
        (`app/world_steps.py`; today the D1 games). The user's games pause the loop (pause_mine) so the user plays or
        sims them; otherwise the AI plays them. `stops` (STOPS) are the auto-pause moments a longer sim stops at: the
        end of each week, the start of the postseason, Selection Monday; a stop already reached when the call starts
        does not stop it again. The pause the call stopped on is in the hub (`pause`). Returns the hub state."""
        if target not in SIM_TARGETS:
            raise ValueError(f"target is one of {SIM_TARGETS}")
        if self.pending is not None and self.runner is not None:
            raise ValueError("finish or sim the pending game first")
        if self.pending is not None and pause_mine:
            return self.hub()
        self.pending = None
        self.last_pause = None
        self.stop_requested = False
        long = target in self.LONG_TARGETS
        enabled = (set(stops) & set(STOPS)) if long else set()
        if pause_mine:
            enabled.add("my_game")
        elif target == "game":
            enabled.add("my_game_done")
        if target == "week":
            enabled.add("week_end")
        start_stage = self.stage
        while self.stage == "regular":
            ctx = StepContext(self.today, enabled, target, progress)
            hit = self._run_day(ctx)
            if hit is not None:
                self.last_pause = hit.as_dict()
                break
            if self.stage != "regular":
                break
            week_end = self.today % 7 == 6
            self.today += 1
            self.steps_done = []
            if progress:
                progress(self)
            if self.stop_requested:                      # a clean point: the day is over, nothing is half-played
                self.last_pause = PauseEvent("stopped", "Stopped at your request.", "hub").as_dict()
                self.stop_requested = False
                break
            if target == "day" and ctx.worked:
                break
            if week_end and "week_end" in enabled:
                self.last_pause = PauseEvent("week_end", "The week is over.", "schedule").as_dict()
                break
        if self.last_pause is not None:
            return self.hub()
        if self.stage not in ("regular", "done") and target != "regular":
            post_target = "game" if target in ("day", "week") else target
            if post_target == "end" and "selection" in stops and start_stage in ("regular", "conf"):
                post_target = "selection"           # auto-pause: Selection Monday
            self._run_post(post_target, pause_mine, progress)
            if self.stage == "selection" and post_target == "selection" and target == "end":
                self.last_pause = PauseEvent("selection", "Selection Monday: the field of 64 is set.", "postseason").as_dict()
        return self.hub()

    def _run_day(self, ctx: StepContext):
        """Run today's world steps in order; returns the pause event that stopped the day, or None when it is over."""
        for step in world_steps.steps():
            if step.name in self.steps_done or not step.due(ctx.today, self.year):
                continue
            events = step.run(self, ctx)
            hit = next((e for e in events if e.type in ctx.enabled), None)
            if hit is not None:
                return hit
            self.steps_done.append(step.name)
        return None

    # ---- the user's game -------------------------------------------------------------------------
    def open_game(self, modes: dict | None = None) -> GameRunner:
        """The pending game as a GameRunner on this dynasty's engine, Decider and seed (the manager screen)."""
        if self.pending is None:
            raise ValueError("no game is pending")
        if self.runner is not None:
            return self.runner
        p = self.pending
        user_side = "home" if p["home"] == self.tid else "away"
        if p["stage"] == "regular":
            g = self.schedule[p["i"]]
            seed = self.seeds[p["i"]]
            ex = {"weekend": bool(g.weekend), "week": int(g.week), "day": int(g.day), "date": int(g.date)}
            self._plan_rotation(g.week, bool(g.weekend))
            r = GameRunner.new(self.adapter, p["home"], p["away"], user_side, seed, exhibition=ex, mgr=self.mgr)
        else:
            ex = {"weekend": True, "week": int(p["date"]) // 7, "day": 0, "date": int(p["date"])}
            r = GameRunner.new(self.adapter, p["home"], p["away"], user_side, p["seed"], exhibition=ex, mgr=self.mgr,
                               neutral=bool(p["neutral"]), tournament=True)
        if modes:
            for k, m in modes.items():
                r.set_mode(k, m)
        self.runner = r
        return r

    def probables(self) -> dict | None:
        """The pending game's probable starters: both AIs' picks at first pitch, from the bench coach's dry run on a
        throwaway runner (a copy of the session; the live season's engine rows and Decider state are untouched)."""
        if self.pending is None:
            return None
        r = self.runner if self.runner is not None else self._throwaway_runner()
        if r.base.phase != "pregame":
            st = r.current.st
            return {s: player_json(st.pitcher[s]) for s in ("home", "away") if st.pitcher.get(s) is not None}
        adv = r.recommend()
        user = r.user
        opp = "home" if user == "away" else "away"
        out = {}
        for a in adv:
            if a["kind"] == "starting_pitcher":
                out[user] = player_json(self._player(a["pid"]))
            if a["kind"] == "opponent_starter":
                out[opp] = player_json(self._player(a["pid"]))
        return out

    def _player(self, pid: int):
        return self.league.players[pid]

    def _throwaway_runner(self) -> GameRunner:
        """A runner for the pending game that is not kept (probables); the Decider is a copy so its season state
        (series plans, midweek counts) is not moved by the dry run."""
        import copy
        p = self.pending
        user_side = "home" if p["home"] == self.tid else "away"
        mgr = copy.copy(self.mgr)
        for k, v in list(vars(mgr).items()):
            if k not in MANAGER_STATIC:
                setattr(mgr, k, copy.deepcopy(v))
        if p["stage"] == "regular":
            g = self.schedule[p["i"]]
            ex = {"weekend": bool(g.weekend), "week": int(g.week), "day": int(g.day), "date": int(g.date)}
            self._plan_rotation(g.week, bool(g.weekend), mgr)
            return GameRunner.new(self.adapter, p["home"], p["away"], user_side, self.seeds[p["i"]], exhibition=ex, mgr=mgr)
        ex = {"weekend": True, "week": int(p["date"]) // 7, "day": 0, "date": int(p["date"])}
        return GameRunner.new(self.adapter, p["home"], p["away"], user_side, p["seed"], exhibition=ex, mgr=mgr, neutral=bool(p["neutral"]), tournament=True)

    def finish_game(self) -> dict:
        """The pending game is over (played on the manager screen): record it and move on."""
        if self.runner is None or not self.runner.over:
            raise ValueError("the game is not over")
        rec = self._record_pending(self.runner)
        self.runner = None
        return rec

    def sim_game(self) -> dict:
        """The AI plays the pending game (the same result the engine's season would give)."""
        if self.pending is None:
            raise ValueError("no game is pending")
        if self.runner is not None:
            if self.runner.over:
                return self.finish_game()
            self.runner.step("game")
            return self.finish_game()
        return self._record_pending(None)

    def _record_pending(self, runner) -> dict:
        p = self.pending
        if p["stage"] == "regular":
            rec = self._play(p["i"], runner)
            self.pos = p["i"] + 1
            self.pending = None
            return rec
        # a postseason game: play it now (or take the runner's result) and record it in call order
        home, away = self.league.teams[p["home"]], self.league.teams[p["away"]]
        before = self._rows(home, away)
        if runner is None:
            rng = np.random.Generator(np.random.PCG64(p["seed"]))
            st = self._play_logged(rng, home, away, True, week=p["date"] // 7, day=0, date=p["date"], neutral=p["neutral"], tournament=True)
            box = self._box_from_rows(before, home, away)
            user = False
        else:
            st = runner.base.st
            self._count_splits(runner.base.log)
            box = self._box_from_rows(runner.base_rows, home, away)
            user = True
        rec = self._post_record(p, st, box, user)
        if user:
            rec["full_box"] = runner_box(runner)
        assert p["k"] == len(self.post_calls)
        self.post_calls.append(rec)
        self.pending = None
        self._news_for(rec)
        return rec

    def _post_record(self, p: dict, st, box, user: bool) -> dict:
        class _G:
            pass
        g = _G()
        g.date, g.week, g.day, g.weekend, g.home, g.away = p["date"], p["date"] // 7, 0, True, p["home"], p["away"]
        rec = _game_record(g, st, -1, box, user)
        rec["stage"], rec["neutral"], rec["k"] = p["stage"], bool(p["neutral"]), p["k"]
        return rec

    # ---- the postseason: run the pipeline from the start over the recorded results ----------------
    def _run_post(self, target: str, pause_mine: bool, progress=None) -> None:
        """Conference tournaments, selection, bracket and the NCAA tournament (engine.world.World), the user's
        games pausing the run when pause_mine. Re-run from the start each time: the recorded results answer the
        games already played, so the World's own draws repeat exactly."""
        cfg, league = self.cfg, self.league
        s_world, s_play = (_child(self._s_post, 0), _child(self._s_post, 1))      # what s_post.spawn(2) gives the season run
        w = SeasonWorld(cfg, league, np.random.Generator(np.random.PCG64(s_world)))
        k = [0]
        stop_before = {"conf": "conf", "selection": "regional", "end": None, "game": None}[target]
        dyn = self

        def play_game(h, a, date, neutral, stage):
            idx = k[0]
            k[0] += 1
            if idx < len(dyn.post_calls):
                rec = dyn.post_calls[idx]
                return rec["hr"], rec["ar"]
            if stop_before == stage:
                raise StopAt()
            if getattr(dyn, "stop_requested", False):        # between two games: the recorded results replay next time
                dyn.stop_requested = False
                dyn.last_pause = PauseEvent("stopped", "Stopped at your request.", "hub").as_dict()
                raise StopAt()
            if stage == "regional":
                dyn.stage = "ncaa"
            if dyn.tid in (h, a) and pause_mine:
                raise UserGame(idx, h, a, date, neutral, stage)
            seed = _child(s_play, idx)                                 # the (idx+1)-th s_play.spawn(1)[0] of the season run
            home, away = league.teams[h], league.teams[a]
            before = dyn._rows(home, away)
            rng = np.random.Generator(np.random.PCG64(seed))
            st = dyn._play_logged(rng, home, away, True, week=date // 7, day=0, date=date, neutral=neutral, tournament=True)
            p = {"home": h, "away": a, "date": date, "neutral": neutral, "stage": stage, "k": idx}
            rec = dyn._post_record(p, st, dyn._box_from_rows(before, home, away), False)
            dyn.post_calls.append(rec)
            if progress:
                progress(dyn)
            return rec["hr"], rec["ar"]

        last = self.last_date()
        try:
            conf = w.conference_tournaments(self.reg_games, last + POST_OFF["conf"], play_game)
            self.post["conference"] = conf
            if self.stage == "conf":
                self.stage = "selection"
            autos = {c: v["champion"] for c, v in conf.items()}
            all_games = self.reg_games + [(r["date"], r["home"], r["away"], r["hr"], r["ar"], r["neutral"], "conf") for r in self.post_calls if r["stage"] == "conf"]
            f = w.field(all_games, autos)
            regs = w.bracket(f)
            self.post["field"] = {"auto": f["auto"], "at_large": f["at_large"], "field": f["field"], "seed_order": f["seed_order"],
                                  "national_seeds": f["national_seeds"], "rank": f["rank"], "rpi": {t: f["rpi"][t]["rpi"] for t in f["rpi"]}}
            self.post["regionals"] = regs
            dates = {kk: last + v for kk, v in POST_OFF.items()}
            ncaa = w.ncaa(f, regs, dates, play_game)
            self.post["ncaa"] = ncaa
            self.stage = "done"
            self.news.append({"date": last + POST_OFF["cws"] + 10, "text": f"{self.tname(ncaa['champion'])} win the national championship over {self.tname(ncaa['runner_up'])}."})
        except StopAt:
            pass
        except UserGame as ug:
            self.pending = {"home": ug.h, "away": ug.a, "date": int(ug.date), "weekend": True, "stage": ug.stage, "neutral": bool(ug.neutral),
                            "k": ug.k, "seed": _child(s_play, ug.k)}

    # ---- standings, RPI, news ------------------------------------------------------------------------
    def all_games(self) -> list:
        return self.reg_games + [(r["date"], r["home"], r["away"], r["hr"], r["ar"], r["neutral"], r["stage"]) for r in self.post_calls]

    def records(self, conf_only: bool = False) -> dict:
        return SeasonWorld.records(self.reg_games, self.real_conf if conf_only else None)

    def rpi(self) -> dict:
        games = [(h, a, hr > ar, n) for _, h, a, hr, ar, n, *_ in self.all_games()]
        return rpi_of(games) if games else {}

    def rpi_rank(self) -> dict:
        r = self.rpi()
        order = sorted(r, key=lambda t: -r[t]["rpi"])
        return {t: i + 1 for i, t in enumerate(order)}

    def _news_for(self, rec: dict) -> None:
        me = self.tid
        side = "home" if rec["home"] == me else "away"
        opp = rec["away"] if side == "home" else rec["home"]
        mine, theirs = (rec["hr"], rec["ar"]) if side == "home" else (rec["ar"], rec["hr"])
        won = mine > theirs
        opp_name = self.tname(opp)
        if rec["stage"] != "regular":
            stage = {"conf": "conference tournament", "regional": "regional", "super": "super regional", "cws": "College World Series"}.get(rec["stage"], rec["stage"])
            self.news.append({"date": rec["date"], "text": f"{'Won' if won else 'Lost'} {mine}-{theirs} {'against' if won else 'to'} {opp_name} in the {stage}."})
        elif won and mine - theirs >= 8:
            self.news.append({"date": rec["date"], "text": f"Rout: {mine}-{theirs} over {opp_name}{' by run rule' if rec['run_rule'] else ''}."})
        elif rec["inning"] > 9:
            self.news.append({"date": rec["date"], "text": f"{'Won' if won else 'Lost'} {mine}-{theirs} {'against' if won else 'to'} {opp_name} in {rec['inning']} innings."})
        rec_all = self.records().get(me, [0, 0])
        w, l = rec_all
        if (w + l) % 10 == 0 and w + l:
            rk = self.rpi_rank().get(me)
            self.news.append({"date": rec["date"], "text": f"{w}-{l} after {w + l} games; RPI rank {rk}."})

    # ---- what the screens read ---------------------------------------------------------------------------
    def date_now(self) -> int:
        if self.pending is not None:
            return int(self.pending["date"])
        if self.stage == "regular":
            return int(self.today)
        if self.post_calls:
            return int(self.post_calls[-1]["date"])
        return self.last_date()

    def hub(self) -> dict:
        me = self.tid
        rec = self.records().get(me, [0, 0])
        crec = self.records(True).get(me, [0, 0])
        rank = self.rpi_rank().get(me)
        pend = None
        if self.pending is not None:
            p = self.pending
            pend = dict(p, home_name=self.tname(p["home"]), away_name=self.tname(p["away"]), home_abbr=self.tabbr(p["home"]), away_abbr=self.tabbr(p["away"]),
                        user_side="home" if p["home"] == me else "away", seed=None, open=self.runner is not None,
                        venue=game_venue(self, p["stage"], p["home"], p["away"], bool(p["neutral"])))
            try:
                pend["probables"] = self.probables()
            except Exception:                 # display only: never blocks the hub
                pend["probables"] = None
        try:
            next_game = next_game_json(self)
        except Exception:                 # display only: never blocks the hub
            next_game = None
        return {"id": None, "name": self.name, "seed": self.seed, "year": self.year, "history": getattr(self, "history", []), "offseason": getattr(self, "offseason", None), "tid": me, "team": self.tname(me), "team_abbr": self.tabbr(me), "next_game": next_game,
                "engine_name": self.league.teams[me].name, "conference": schools.conference_of(me, self.real_conf[me]),
                "conference_full": schools.conference_full(schools.conference_of(me, self.real_conf[me])), "tier": self.league.teams[me].tier, "record": rec, "conf_record": crec, "rpi_rank": rank,
                "date": self.date_now(), "week": self._week_of(self.date_now()) + 1, "stage": self.stage, "pending": pend,
                "games_played": len(self.reg_games), "games_total": int((~self.skip).sum()), "news": self.news[-12:][::-1],
                "pause": None if (self.last_pause and self.last_pause.get("type") == "my_game" and self.pending is None) else self.last_pause,   # a "your game is next" pause is over once the game is played
                "recruiting": app_recruiting.hub_json(self),
                "world_steps": world_steps.steps_json(self.year),
                "calendar": calendar.calendar_json(self.schedule, self.year)}


# ---- saves ---------------------------------------------------------------------------------------------
def save_bytes(d: Dynasty) -> bytes:
    """The whole dynasty: league, season, results, the manager's rest history, the pending game. zlib-compressed."""
    import io
    ext = {id(getattr(d.mgr, k)): f"mgr:{k}" for k in MANAGER_STATIC if hasattr(d.mgr, k) and getattr(d.mgr, k) is not None}
    ext[id(d.cfg)] = "cfg"
    buf = io.BytesIO()
    state = {"version": SAVE_VERSION, "seed": d.seed, "name": d.name, "tid": d.tid, "year": d.year, "created": d.created,
             "league": d.league, "schedule": d.schedule, "skip": d.skip, "dropped": d.dropped, "pref_lineup": getattr(d, "pref_lineup", None), "seeds": d.seeds, "pos": d.pos, "results": d.results,
             "reg_games": d.reg_games, "post_calls": d.post_calls, "post": d.post, "stage": d.stage, "pending": d.pending,
             "news": d.news, "bstats": d.bstats, "pstats": d.pstats,
             "today": d.today, "steps_done": d.steps_done, "last_pause": d.last_pause, "splits": d.splits,
             "board_history": getattr(d, "board_history", {}),       # the Draft tab's weekly board snapshots (app/prospects.py)
             # the Decider's season state (rest history, series plans, midweek counts, rankings, last lineups, its generator):
             # everything but the fitted tables, which the live Manager of the loading process supplies
             "mgr_state": {k: v for k, v in vars(d.mgr).items() if k not in MANAGER_STATIC} if d.mgr else {},
             "s": (d._s_sched, d._s_games, d._s_cancel, d._s_post, d._s_len),
             "recruit": getattr(d, "recruit", None), "juniors": getattr(d, "juniors", None), "archive": getattr(d, "archive", None), "rotation": getattr(d, "rotation", False),
             "history": getattr(d, "history", []), "offseason": getattr(d, "offseason", None), "persuade": getattr(d, "persuade", {}),      # Phase 8: finished years, the last offseason's moves
             "runner": d.runner.save_bytes() if d.runner is not None else None}
    _Pickler(buf, ext).dump(state)
    return zlib.compress(buf.getvalue(), 6)


def load_bytes(cfg, data: bytes) -> Dynasty:
    import io
    mgr = Manager(cfg)
    objs = {f"mgr:{k}": getattr(mgr, k) for k in MANAGER_STATIC if hasattr(mgr, k)}
    objs["cfg"] = cfg
    st = _Unpickler(io.BytesIO(zlib.decompress(data)), objs).load()
    if st.get("version") != SAVE_VERSION:
        raise ValueError("unknown dynasty save version")
    d = Dynasty.__new__(Dynasty)
    d.cfg, d.seed, d.name, d.tid, d.year, d.created = cfg, st["seed"], st["name"], st["tid"], st["year"], st["created"]
    d.league = st["league"]
    d._s_sched, d._s_games, d._s_cancel, d._s_post, d._s_len = st["s"]
    d.real_conf = {tid: c for tid, (_, c, _) in enumerate(cfg.teams)}
    d.schedule, d.skip, d.seeds, d.pos = st["schedule"], st["skip"], st["seeds"], st["pos"]
    d.pref_lineup = st.get("pref_lineup")
    d.history, d.offseason, d.persuade = st.get("history", []), st.get("offseason"), st.get("persuade", {})
    d.archive, d.rotation = st.get("archive"), st.get("rotation", False)
    d.recruit = st.get("recruit")
    d.juniors = st.get("juniors")
    d.dropped = st.get("dropped")
    if d.dropped is None:               # a save from before 2026-11-26: the dropped slots redrawn from their own stream (the same draw)
        d.dropped = (schedule_mask(d.schedule, len(d.league.teams), np.random.Generator(np.random.PCG64(d._s_len)))
                     if d.tid is not None and len(d.schedule) else np.zeros(len(d.schedule), bool))
    d.results, d.reg_games, d.post_calls, d.post, d.stage, d.pending, d.news = (st["results"], st["reg_games"], st["post_calls"], st["post"],
                                                                                 st["stage"], st["pending"], st["news"])
    d.bstats, d.pstats = st["bstats"], st["pstats"]
    d.steps_done, d.last_pause = st.get("steps_done", []), st.get("last_pause")
    d.splits = st.get("splits", {})
    d.board_history = {int(k): v for k, v in st.get("board_history", {}).items()}
    d.today = st.get("today")
    if d.today is None:                 # a save from before the day loop: the next game's date
        i = next((j for j in range(d.pos, len(d.schedule)) if not d.skip[j] and j not in d.results), None)
        d.today = int(d.schedule[i].date) if i is not None else (int(max(g.date for g in d.schedule)) if d.schedule else 0)
    d.mgr = mgr
    for k, v in st["mgr_state"].items():
        setattr(mgr, k, v)
    d.eng = None
    d.adapter = _Adapter(d)
    d.runner = None
    if d.tid is not None:
        d._build_engine()
    if st.get("runner") is not None:
        d.runner = GameRunner.load_bytes(d.adapter, st["runner"], mgr=mgr)
    return d


# ---- what the screens read (JSON) --------------------------------------------------------------------
def _ip(outs: int) -> str:
    return f"{outs // 3}.{outs % 3}"


def game_json(d: Dynasty, rec: dict, full: bool = False, me: int | None = None) -> dict:
    """A game for the schedule and results lists; with `full`, its box score (the engine's accumulator lines for
    a simmed game; the narrated box with R, RBI and the play-by-play for a game the user played). `me` is the team
    the side and result are relative to (the user's team by default; a team page's team otherwise)."""
    me = d.tid if me is None else me
    side = "home" if rec["home"] == me else "away" if rec["away"] == me else None
    out = {"i": rec["i"], "k": rec.get("k"), "stage": rec["stage"], "date": rec["date"], "week": rec["week"] + 1, "weekend": rec["weekend"],
           "neutral": rec["neutral"], "home": rec["home"], "away": rec["away"], "home_name": d.tname(rec["home"]),
           "away_name": d.tname(rec["away"]), "home_abbr": d.tabbr(rec["home"]), "away_abbr": d.tabbr(rec["away"]), "hr": rec["hr"], "ar": rec["ar"], "inning": rec["inning"], "run_rule": rec["run_rule"],
           "conf": d.real_conf[rec["home"]] == d.real_conf[rec["away"]], "user": rec["user"], "side": side,
           "venue": game_venue(d, rec["stage"], rec["home"], rec["away"], rec["neutral"])}
    if side:
        mine, theirs = (rec["hr"], rec["ar"]) if side == "home" else (rec["ar"], rec["hr"])
        out["result"] = f"{'W' if mine > theirs else 'L'} {mine}-{theirs}"
    if full:
        out["line"] = rec["line"]; out["hits"] = rec["hits"]; out["errors"] = rec["errors"]
        if "full_box" in rec:
            out["box"] = rec["full_box"]
        else:
            box = {}
            for s in ("away", "home"):
                t = d.league.teams[rec[s]]
                byp = {p.pid: p for p in t.batters + staff(t)}
                bat = [dict(player_json(byp[int(r[0])]), line=batting_line([int(x) for x in r[1:]])) for r in rec["box"][s]["bat"]]
                pit = [dict(player_json(byp[int(r[0])]), line=pitching_line([int(x) for x in r[1:]])) for r in rec["box"][s]["pit"]]
                order = {p.pid: i for i, p in enumerate(t.batters)}
                bat.sort(key=lambda x: order.get(x["pid"], 99))
                box[s] = {"batting": bat, "pitching": pit}
            dec = {"W": None, "L": None, "SV": None, "HLD": []}
            for s in box:
                for r in box[s]["pitching"]:
                    if r["line"]["dec"] in ("W", "L", "SV"):
                        dec[r["line"]["dec"]] = r["pid"]
                    elif r["line"]["dec"] == "HLD":
                        dec["HLD"].append(r["pid"])
            out["box"] = {"teams": {s: d.tname(rec[s]) for s in ("away", "home")}, "score": {"home": rec["hr"], "away": rec["ar"]},
                          "batting": {s: box[s]["batting"] for s in box}, "pitching": {s: box[s]["pitching"] for s in box}, "decisions": dec}
    return out


def schedule_json(d: Dynasty, tid: int | None = None) -> list:
    """A team's season (the user's by default): every scheduled game with its result when played; the midweek slots
    a team never scheduled (dropped) are left out; a canceled game (only in dynasties started before cancellations
    were switched off, 2026-11-26) is marked; postseason games appended as they are played."""
    tid = d.tid if tid is None else tid
    out = []
    for i, g in enumerate(d.schedule):
        if tid not in (g.home, g.away) or d.dropped[i]:
            continue
        row = {"i": i, "date": int(g.date), "week": int(g.week) + 1, "weekend": bool(g.weekend), "home": int(g.home), "away": int(g.away),
               "home_name": d.tname(g.home), "away_name": d.tname(g.away), "home_abbr": d.tabbr(g.home), "away_abbr": d.tabbr(g.away),
               "conf": d.real_conf[g.home] == d.real_conf[g.away], "side": "home" if g.home == tid else "away",
               "status": "canceled" if d.skip[i] else ("played" if i in d.results else ("next" if d.pending and d.pending.get("i") == i else "upcoming")),
               "venue": game_venue(d, "regular", int(g.home), int(g.away), bool(getattr(g, "neutral", False)))}
        if i in d.results:
            row.update({k: v for k, v in game_json(d, d.results[i], me=tid).items() if k in ("hr", "ar", "inning", "run_rule", "result", "user")})
        out.append(row)
    for rec in d.post_calls:
        if tid in (rec["home"], rec["away"]):
            out.append(dict(game_json(d, rec, me=tid), status="played"))
    if tid == d.tid and d.pending and d.pending["stage"] != "regular":
        p = d.pending
        out.append({"k": p["k"], "stage": p["stage"], "date": p["date"], "week": p["date"] // 7 + 1, "weekend": True, "neutral": p["neutral"],
                    "home": p["home"], "away": p["away"], "home_name": d.tname(p["home"]), "away_name": d.tname(p["away"]), "home_abbr": d.tabbr(p["home"]), "away_abbr": d.tabbr(p["away"]),
                    "conf": False, "side": "home" if p["home"] == d.tid else "away", "status": "next",
                    "venue": game_venue(d, p["stage"], p["home"], p["away"], bool(p["neutral"]))})
    return out


def find_game(d: Dynasty, i: int | None, k: int | None) -> dict | None:
    if i is not None and i >= 0:
        return d.results.get(i)
    if k is not None and 0 <= k < len(d.post_calls):
        return d.post_calls[k]
    return None


def recent_json(d: Dynasty, n: int = 6) -> list:
    mine = [r for r in list(d.results.values()) if d.mine(d.schedule[r["i"]])] + [r for r in list(d.post_calls) if d.tid in (r["home"], r["away"])]
    mine.sort(key=lambda r: (r["date"], r.get("k", -1), r["i"]))
    return [game_json(d, r) for r in mine[-n:]][::-1]


def standings_json(d: Dynasty, top: int = 25) -> dict:
    """Every conference's standings (conference record, overall, RPI rank) and the national RPI list."""
    rec, crec, rank = d.records(), d.records(True), d.rpi_rank()
    rp = d.rpi()
    confs: dict = {}
    for tid, c in d.real_conf.items():
        confs.setdefault(schools.conference_of(tid, c), []).append(tid)      # grouped by the identity file's conference (display)
    out = {}
    for c, tids in confs.items():
        rows = []
        for t in tids:
            w, l = rec.get(t, [0, 0]); cw, cl = crec.get(t, [0, 0])
            rows.append({"tid": t, "name": d.tname(t), "abbr": d.tabbr(t), "w": w, "l": l, "cw": cw, "cl": cl, "rpi_rank": rank.get(t),
                         "rpi": round(rp[t]["rpi"], 4) if t in rp else None, "me": t == d.tid})
        rows.sort(key=lambda r: (-(r["cw"] / (r["cw"] + r["cl"]) if r["cw"] + r["cl"] else 0), -(r["w"] / (r["w"] + r["l"]) if r["w"] + r["l"] else 0), r["name"]))
        out[c] = rows
    nat = sorted(rp, key=lambda t: -rp[t]["rpi"])
    national = [{"rank": i + 1, "tid": t, "name": d.tname(t), "abbr": d.tabbr(t), "conference": schools.conference_of(t, d.real_conf[t]), "w": rec.get(t, [0, 0])[0], "l": rec.get(t, [0, 0])[1],
                 "rpi": round(rp[t]["rpi"], 4), "me": t == d.tid} for i, t in enumerate(nat[:max(top, 64)])]
    return {"conferences": out, "mine": schools.conference_of(d.tid, d.real_conf[d.tid]), "national": national, "my_rank": rank.get(d.tid),
            "conference_names": {c: schools.conference_full(c) for c in out}}


# ---- stats, roster, postseason, the season summary ----------------------------------------------------
def _bat_stats(row) -> dict:
    from engine.game2 import B_2B, B_3B, B_AB, B_BB, B_G, B_H, B_HBP, B_HR, B_K, B_PA, B_SF, B_SH, B_ROE
    ab, h, bb, hbp, sf = row[B_AB], row[B_H], row[B_BB], row[B_HBP], row[B_SF]
    tb = h + row[B_2B] + 2 * row[B_3B] + 3 * row[B_HR]
    obp_den = ab + bb + hbp + sf
    avg = h / ab if ab else 0.0
    obp = (h + bb + hbp) / obp_den if obp_den else 0.0
    slg = tb / ab if ab else 0.0
    from engine.game2 import B_CS, B_R, B_RBI, B_SB
    n = len(row)
    return {"g": int(row[B_G]), "pa": int(row[B_PA]), "ab": int(ab), "h": int(h), "2b": int(row[B_2B]), "3b": int(row[B_3B]), "hr": int(row[B_HR]),
            "bb": int(bb), "hbp": int(hbp), "k": int(row[B_K]), "sf": int(sf), "sh": int(row[B_SH]), "roe": int(row[B_ROE]),
            "r": int(row[B_R]) if n > B_R else 0, "rbi": int(row[B_RBI]) if n > B_RBI else 0, "sb": int(row[B_SB]) if n > B_SB else 0,
            "cs": int(row[B_CS]) if n > B_CS else 0,
            "avg": round(avg, 3), "obp": round(obp, 3), "slg": round(slg, 3), "ops": round(obp + slg, 3)}


def _pit_stats(row) -> dict:
    from engine.game2 import P_BB, P_BF, P_ER, P_G, P_GS, P_H, P_HBP, P_HR, P_K, P_OUTS, P_PITCH, P_R
    outs = row[P_OUTS]
    ip = outs / 3
    era = 9 * row[P_ER] / ip if ip else 0.0
    from engine.game2 import P_HLD, P_L, P_SV, P_W
    n = len(row)
    return {"g": int(row[P_G]), "gs": int(row[P_GS]), "ip": _ip(int(outs)), "outs": int(outs), "bf": int(row[P_BF]), "h": int(row[P_H]), "r": int(row[P_R]),
            "er": int(row[P_ER]), "bb": int(row[P_BB]), "hbp": int(row[P_HBP]), "k": int(row[P_K]), "hr": int(row[P_HR]), "pitches": int(row[P_PITCH]),
            "w": int(row[P_W]) if n > P_W else 0, "l": int(row[P_L]) if n > P_L else 0, "sv": int(row[P_SV]) if n > P_SV else 0, "hld": int(row[P_HLD]) if n > P_HLD else 0,
            "era": round(era, 2), "whip": round((row[P_H] + row[P_BB]) / ip, 2) if ip else 0.0, "k9": round(9 * row[P_K] / ip, 1) if ip else 0.0,
            "bb9": round(9 * row[P_BB] / ip, 1) if ip else 0.0}


def ratings_2080(d: Dynasty) -> dict:
    """Every team's offense, run prevention and overall on the 20-80 scale: z-scores of the drawn team talent (log
    runs) across this dynasty's D1, 10 points per SD, 50 the median. Display only (the picker and the hub's next-games
    widget show them); the engine's own numbers are o and d."""
    teams = d.league.teams
    o = np.array([t.o for t in teams]); dd = np.array([t.d for t in teams])
    zo = (o - o.mean()) / o.std(); zd = (dd - dd.mean()) / dd.std()
    return {t.tid: {"off": int(round(50 + 10 * zo[i])), "def": int(round(50 + 10 * zd[i])), "overall": int(round(50 + 10 * (zo[i] + zd[i]) / np.sqrt(2)))}
            for i, t in enumerate(teams)}


def team_line(d: Dynasty, tid: int) -> dict | None:
    """A team's batting average, OPS and ERA from the season accumulators; None before it has a plate appearance."""
    from engine.game2 import B_2B, B_3B, B_AB, B_BB, B_H, B_HBP, B_HR, B_SF, P_ER, P_OUTS
    t = d.league.teams[tid]
    ab = h = bb = hbp = sf = tb = 0
    for p in t.batters:
        r = d.bstats[p.pid]
        ab += r[B_AB]; h += r[B_H]; bb += r[B_BB]; hbp += r[B_HBP]; sf += r[B_SF]
        tb += r[B_H] + r[B_2B] + 2 * r[B_3B] + 3 * r[B_HR]
    outs = er = 0
    for p in staff(t):
        r = d.pstats[p.pid]
        outs += r[P_OUTS]; er += r[P_ER]
    if ab == 0 and outs == 0:
        return None
    obp_den = ab + bb + hbp + sf
    avg = h / ab if ab else 0.0
    obp = (h + bb + hbp) / obp_den if obp_den else 0.0
    slg = tb / ab if ab else 0.0
    return {"avg": round(avg, 3), "ops": round(obp + slg, 3), "era": round(9 * er / (outs / 3), 2) if outs else None}


def _team_form(d: Dynasty) -> dict:
    """Per team from every game played: runs scored and allowed per game, the last ten (wins-losses) and the streak."""
    by: dict = {}
    for date, h, a, hr, ar, *_ in sorted(d.all_games(), key=lambda g: g[0]):
        by.setdefault(h, []).append((date, hr, ar, hr > ar))
        by.setdefault(a, []).append((date, ar, hr, ar > hr))
    out = {}
    for tid, gs in by.items():
        n = len(gs)
        last = gs[-10:]
        streak = 0
        for g in reversed(gs):
            if g[3] == gs[-1][3]:
                streak += 1
            else:
                break
        out[tid] = {"g": n, "rs": round(sum(g[1] for g in gs) / n, 2), "ra": round(sum(g[2] for g in gs) / n, 2),
                    "last10": f"{sum(1 for g in last if g[3])}-{sum(1 for g in last if not g[3])}", "streak": f"{'W' if gs[-1][3] else 'L'}{streak}"}
    return out


def next_games_json(d: Dynasty, n: int = 10) -> dict:
    """The hub's "Next 10 games" widget (owner request 2026-10-10): the user's next games exactly as scheduled (a
    cancellation the engine has drawn for a future game is not shown, nothing hints at an outcome), with the site
    and ballpark, the opponent, the conference-game marker, the opponent's records, RPI rank, runs scored and allowed,
    team batting average, OPS and ERA, last ten and streak, its 20-80 offense and run-prevention ratings, and this
    season's head-to-head. Probable starters come only from the pending game (the engine names no others). Fewer than
    ten left in the regular season: what is there, then the conference-tournament row."""
    me = d.tid
    rows = []
    if d.stage == "regular":
        today = d.date_now()
        upcoming = sorted(((int(g.date), i, g) for i, g in enumerate(d.schedule) if me in (g.home, g.away) and i not in d.results and not d.dropped[i] and int(g.date) >= today), key=lambda x: (x[0], x[1]))[:n]
        rec, crec, rank = d.records(), d.records(True), d.rpi_rank()
        form, ratings = _team_form(d), ratings_2080(d)
        pend_i = d.pending.get("i") if d.pending and d.pending.get("stage") == "regular" else None
        for date, i, g in upcoming:
            home, away = int(g.home), int(g.away)
            opp = away if home == me else home
            side = "home" if home == me else "away"
            disp = schools.display(opp) or {}
            h2h = [0, 0]
            for r in d.results.values():
                if {r["home"], r["away"]} == {me, opp}:
                    mine, theirs = (r["hr"], r["ar"]) if r["home"] == me else (r["ar"], r["hr"])
                    h2h[0 if mine > theirs else 1] += 1
            rows.append({"kind": "game", "i": i, "date": date, "week": int(g.week) + 1, "weekend": bool(g.weekend), "side": side, "neutral": False,
                         "venue": game_venue(d, "regular", home, away, False), "pending": i == pend_i, "played": False,
                         "opp": {"tid": opp, "name": d.tname(opp), "abbr": d.tabbr(opp), "conference": disp.get("conference") or d.real_conf[opp],
                                 "conference_full": disp.get("conference_full") or d.real_conf[opp]},
                         "conf_game": d.real_conf[home] == d.real_conf[away],
                         "record": rec.get(opp, [0, 0]), "conf_record": crec.get(opp, [0, 0]), "rpi_rank": rank.get(opp),
                         "form": form.get(opp), "line": team_line(d, opp), "ratings": ratings[opp],
                         "h2h": h2h if sum(h2h) else None})
        if len(rows) < n:
            rows.append({"kind": "conf_tournament", "text": "Conference tournament: bracket set after the regular season"})
    else:
        rows.append({"kind": "postseason", "text": {"conf": "Conference tournaments in progress: see the postseason screen", "selection": "Selection Monday: the bracket is on the postseason screen",
                                                     "ncaa": "NCAA tournament in progress: see the bracket", "done": "The season is over"}.get(d.stage, "Postseason")})
    return {"tid": me, "stage": d.stage, "n": n, "rows": rows}


def _team_block(d: Dynasty, tid: int, rec: dict, crec: dict, rank: dict, ratings: dict) -> dict:
    disp = schools.display(tid) or {}
    return {"tid": tid, "name": d.tname(tid), "abbr": d.tabbr(tid), "conference": disp.get("conference") or d.real_conf[tid],
            "record": rec.get(tid, [0, 0]), "conf_record": crec.get(tid, [0, 0]), "rpi_rank": rank.get(tid), "ratings": ratings[tid], "me": tid == d.tid}


def _starter_block(d: Dynasty, p, projected: bool) -> dict:
    """A probable starter for the card: name, throws, role, the season line (W-L, ERA, IP, K, BB) and the pitcher's
    key ratings; `projected` marks the rotation-order projection (the engine names starters only on game day)."""
    pj = player_json(p)
    st = _pit_stats(d.pstats[p.pid])
    return {"pid": p.pid, "name": p.name, "throws": pj["throws"] or "", "role": pj["role"], "projected": projected,
            "stats": {"w": st["w"], "l": st["l"], "era": st["era"], "ip": st["ip"], "k": st["k"], "bb": st["bb"], "g": st["g"]},
            "ratings": {k: pj["ratings"].get(k) for k in ("stuff", "control", "movement", "stamina")}}


def _projected_starter(d: Dynasty, tid: int, g) -> dict | None:
    """The next starter in the team's rotation order for a scheduled regular-season game, without a draw: weekend
    game k takes weekend starter k, a midweek game the first midweek starter (engine/league roles)."""
    t = d.league.teams[tid]
    if bool(g.weekend):
        pool = list(t.weekend_sp)
        k = int(g.day)
    else:
        pool = list(t.midweek_sp) or list(t.weekend_sp)
        k = 0
    if not pool:
        return None
    return _starter_block(d, pool[min(k, len(pool) - 1)], True)


def next_game_json(d: Dynasty) -> dict | None:
    """The hub's Next game card: always the user's next scheduled game (the pending game on game day, otherwise the
    first upcoming game exactly as scheduled), with both teams' records, RPI rank and 20-80 ratings, the date, site
    and ballpark, the conference marker, the series context, this season's head-to-head, and the probable starters:
    the engine's own picks on game day (`probables`), the rotation-order projection before it (labeled). None when
    no game of the user's is scheduled (the postseason between games, the season over)."""
    me = d.tid
    rec, crec, rank = d.records(), d.records(True), d.rpi_rank()
    ratings = ratings_2080(d)
    out = None
    if d.pending is not None:
        p = d.pending
        home, away, date, stage, neutral = int(p["home"]), int(p["away"]), int(p["date"]), p["stage"], bool(p["neutral"])
        i = p.get("i")
        g = d.schedule[i] if stage == "regular" and i is not None else None
        try:
            pr = d.probables() or {}
        except Exception:                                       # display only: never blocks the hub
            pr = {}
        probables = {s: (_starter_block(d, d._player(pr[s]["pid"]), False) if pr.get(s) else None) for s in ("home", "away")}
        out = {"pending": True, "open": d.runner is not None, "i": i, "k": p.get("k"), "stage": stage, "date": date, "neutral": neutral,
               "weekend": bool(g.weekend) if g is not None else True, "week": (int(g.week) + 1) if g is not None else date // 7 + 1, "day": int(g.day) if g is not None else None}
    elif d.stage == "regular":
        today = d.date_now()
        upcoming = sorted(((int(g.date), i) for i, g in enumerate(d.schedule) if me in (g.home, g.away) and i not in d.results and not d.dropped[i] and int(g.date) >= today))
        if not upcoming:
            return None
        date, i = upcoming[0]
        g = d.schedule[i]
        home, away, stage, neutral = int(g.home), int(g.away), "regular", False
        probables = {"home": _projected_starter(d, home, g), "away": _projected_starter(d, away, g)}
        out = {"pending": False, "open": False, "i": i, "k": None, "stage": stage, "date": date, "neutral": neutral, "weekend": bool(g.weekend), "week": int(g.week) + 1, "day": int(g.day)}
    else:
        return None
    side = "home" if home == me else "away"
    series = None
    if stage == "regular" and out["weekend"]:
        n = sum(1 for gg in d.schedule if me in (gg.home, gg.away) and bool(gg.weekend) and int(gg.week) == out["week"] - 1 and {int(gg.home), int(gg.away)} == {home, away})
        series = {"game": out["day"] + 1, "of": n}
    opp = away if side == "home" else home
    h2h = [0, 0]
    for r in list(d.results.values()) + list(d.post_calls):
        if {r["home"], r["away"]} == {me, opp}:
            mine, theirs = (r["hr"], r["ar"]) if r["home"] == me else (r["ar"], r["hr"])
            h2h[0 if mine > theirs else 1] += 1
    out.update({"side": side, "user_side": side, "home": home, "away": away, "venue": game_venue(d, stage, home, away, neutral),
                "conf_game": d.real_conf[home] == d.real_conf[away], "series": series, "h2h": h2h if sum(h2h) else None,
                "teams": {"home": _team_block(d, home, rec, crec, rank, ratings), "away": _team_block(d, away, rec, crec, rank, ratings)},
                "probables": probables})
    return out


def team_stats_json(d: Dynasty, tid: int | None = None) -> dict:
    """The team's batting and pitching lines (regular season through today's games, postseason included: the
    accumulators run across the season, the engine's box-score columns included: runs, RBI, SB, CS, W, L, SV, HLD). No per-player
    accumulators."""
    tid = d.tid if tid is None else tid
    t = d.league.teams[tid]
    games = d.records().get(tid, [0, 0])
    bat = [dict(player_json(p), stats=_bat_stats(d.bstats[p.pid])) for p in t.batters if d.bstats[p.pid][1] > 0]
    pit = [dict(player_json(p), stats=_pit_stats(d.pstats[p.pid])) for p in staff(t) if d.pstats[p.pid][0] > 0]
    bat.sort(key=lambda x: -x["stats"]["pa"])
    pit.sort(key=lambda x: -x["stats"]["outs"])
    return {"tid": tid, "team": d.tname(tid), "engine_name": t.name, "games": sum(games), "batting": bat, "pitching": pit, "missing": []}


def leaders_json(d: Dynasty, n: int = 10) -> dict:
    """National leaders among qualified players: batters with at least 2 plate appearances per team game, pitchers
    with at least 1 inning per team game (the NCAA's qualifying floors), counting stats among everyone."""
    rec = d.records()
    tg = {t: sum(v) for t, v in rec.items()}
    rows_b, rows_p = [], []
    for t in d.league.teams:
        g = tg.get(t.tid, 0)
        for p in t.batters:
            row = d.bstats[p.pid]
            if row[1] > 0:
                rows_b.append((p, t, _bat_stats(row), row[1] >= 2 * g and g > 0))
        for p in staff(t):
            row = d.pstats[p.pid]
            if row[0] > 0:
                rows_p.append((p, t, _pit_stats(row), row[3] >= 3 * g and g > 0))
    me = d.tid

    def top(rows, key, qualified, reverse=True):
        pool = [r for r in rows if (r[3] or not qualified)]
        pool.sort(key=lambda r: -key(r[2]) if reverse else key(r[2]))
        return [dict(player_json(r[0]), team=d.tname(r[1].tid), tid=r[1].tid, me=r[1].tid == me, value=key(r[2]), stats=r[2]) for r in pool[:n]]
    return {"batting": {"avg": top(rows_b, lambda s: s["avg"], True), "hr": top(rows_b, lambda s: s["hr"], False), "ops": top(rows_b, lambda s: s["ops"], True),
                        "h": top(rows_b, lambda s: s["h"], False), "bb": top(rows_b, lambda s: s["bb"], False),
                        "r": top(rows_b, lambda s: s["r"], False), "rbi": top(rows_b, lambda s: s["rbi"], False), "sb": top(rows_b, lambda s: s["sb"], False),
                        "cs": top(rows_b, lambda s: s["cs"], False)},
            "pitching": {"era": top(rows_p, lambda s: s["era"], True, reverse=False), "k": top(rows_p, lambda s: s["k"], False),
                         "k9": top(rows_p, lambda s: s["k9"], True), "whip": top(rows_p, lambda s: s["whip"], True, reverse=False), "ip": top(rows_p, lambda s: s["outs"] / 3, False),
                         "w": top(rows_p, lambda s: s["w"], False), "sv": top(rows_p, lambda s: s["sv"], False), "hld": top(rows_p, lambda s: s["hld"], False),
                         "l": top(rows_p, lambda s: s["l"], False)},
            "floors": {"batting": "2 PA per team game", "pitching": "1 IP per team game"}}


def _hand(p) -> str:
    """B/T once the engine's Player carries handedness (Phase 3: bats, throws); a dash until then."""
    b, t = getattr(p, "bats", None), getattr(p, "throws", None)
    return f"{b or '–'}/{t or '–'}" if (b or t) else "–"


def _year(p) -> str:
    """Class or year once the engine's Player carries it (roster rules); a dash until then."""
    y = getattr(p, "year", None) or getattr(p, "class_year", None) or getattr(p, "klass", None)
    return str(y) if y else "–"


def _dev_json(p) -> dict | None:
    """Development as the screens show it (Phase 8): `pot` the potential range of each developed rating (his projected
    rating after his remaining seasons, shown as a band: config.phase8.POTENTIAL_BAND), `upside` the mean projected
    gain over those ratings with a display level (UPSIDE_HIGH, UPSIDE_MEDIUM), and `last` the changes of his
    last offseason (None for a newcomer or in a first year)."""
    from config import phase8
    from engine import roster
    if getattr(p, "dev", None) is None or not getattr(p, "year", ""):
        return None
    pot = roster.potential(p)
    keys = [k for k in (BAT_DEV if p.side == "bat" else PIT_DEV) if k in pot]
    gain = float(np.mean([pot[k] - p.ratings[k] for k in keys]))
    band = phase8.POTENTIAL_BAND * max(len(phase8.CLASSES) - 1 - phase8.CLASSES.index(p.year), 1) ** 0.5
    rng = {k: [int(max(20, min(80, round(pot[k] - band)))), int(max(20, min(80, round(pot[k] + band))))] for k in keys}
    last = getattr(p, "last_dev", None)
    return {"pot": rng, "upside": round(gain, 1), "level": "–" if p.year == "5th" else "High" if gain >= UPSIDE_HIGH else "Medium" if gain >= UPSIDE_MEDIUM else "Low",
            "last": None if not last else {k: round(float(last[k]), 1) for k in keys}, "last_total": None if not last else round(float(sum(last[k] for k in keys)), 1)}


def _risk_json(d: Dynasty, p, risk: dict) -> dict:
    """The Risk of Leaving cell: the chance he is back next year as the offseason will draw it, a level, and the
    reason he would leave. The levels are display cuts (app-side): Low from 75%, Medium from 55%, else High."""
    from config import phase8
    stay, bucket = risk[p.pid]
    final = p.year == "5th"
    level = "Final year" if final else "Low" if stay >= RISK_LOW else "Medium" if stay >= RISK_MEDIUM else "High"
    return {"stay": round(100 * stay), "level": level, "reason": phase8.reason(p.year, bucket),
            "playing_time": {"unknown": "under 50 PA/BF", "t1": "light", "t2": "regular", "t3": "heavy"}[bucket]}


def camp_json(d: Dynasty) -> dict:
    """The cuts stage: everyone in the user's camp (the roster after the offseason and the extras), how many to cut
    on each side, and the AI's suggestion. Keyed by uid: an extra has no roster slot yet."""
    from engine import roster
    if not d.camp_open():
        raise ValueError("there is no camp to cut")
    extras = {n.uid for n in d.league.camps[d.tid]}
    arrived = {x[0] for x in d.offseason["arrived"]}
    rows = []
    for p in roster.camp(d.league, d.tid):
        back = p.uid not in extras and p.uid not in arrived
        line = None
        if back and d.bstats is not None:              # last season's line: a newcomer's roster slot holds the leaver's stats
            line = _bat_stats(d.bstats[p.pid]) if p.side == "bat" else _pit_stats(d.pstats[p.pid])
        rows.append(dict(player_json(p), uid=int(p.uid), year=_year(p), hand=_hand(p), dev=_dev_json(p), line=line,
                         status="camp" if p.uid in extras else "returning" if back else "new"))
    need = {side: sum(1 for n in d.league.camps[d.tid] if n.side == side) for side in ("bat", "pit")}
    return {"year": d.year + 1, "players": rows, "need": need, "roster": len(rows) - sum(need.values()),
            "auto": [int(u) for u in roster.auto_cuts(d.cfg, d.league, d.tid)]}


def leaving_json(d: Dynasty) -> dict:
    """The Players Leaving stage (after Omaha, before the next year): the user's players who intend to leave, why,
    each one's chance to be persuaded, and the attempts left."""
    from config import phase8
    plan = d.off_plan()
    rows = []
    for p in d.team.batters + staff(d.team):
        e = plan[p.pid]
        if e["stays"]:
            continue
        tried = d.persuade.get(p.pid)
        dr = e.get("draft")
        signed = bool(dr and dr["signed"])              # a drafted player who signed is gone: no persuading him
        rows.append(dict(player_json(p), year=_year(p), reason=(f"MLB Draft, round {dr['round']}" if signed else e["reason"]), chance=round(100 * e["p"]),
                         can_ask=p.year != "5th" and not signed and tried is None and d.persuade_left() > 0,
                         status="signed" if signed else "final" if p.year == "5th" else "leaving" if tried is None else "staying" if tried else "refused",
                         line=(_bat_stats(d.bstats[p.pid]) if p.side == "bat" else _pit_stats(d.pstats[p.pid]))))
    rows.sort(key=lambda r: (r["status"] in ("final", "signed"), -r["chance"]))
    n = len(d.team.batters + staff(d.team))
    mine = [dict(pid=int(p.pid), name=p.name, year=_year(p), pos=player_json(p)["pos"], round=plan[p.pid]["draft"]["round"], pick=plan[p.pid]["draft"]["pick"],
                 signed=plan[p.pid]["draft"]["signed"]) for p in d.team.batters + staff(d.team) if plan[p.pid].get("draft")]
    mine.sort(key=lambda x: x["pick"])
    return {"year": d.year, "players": rows, "roster": n, "drafted": mine, "draft_picks": sum(1 for e in plan.values() if e.get("draft")), "returning": n - len(rows) + sum(1 for r in rows if r["status"] == "staying"),
            "attempts": phase8.PERSUADE_ATTEMPTS, "attempts_left": d.persuade_left(), "attempts_max": phase8.PERSUADE_ATTEMPTS_MAX}


def lineup_json(d: Dynasty) -> dict:
    """The Lineup tab: the starting nine in batting order (the user's preferred one, else the AI's everyday nine),
    whether it is the user's, and every batter of the team with ratings and the season line."""
    own = {p.pid for p in d.team.batters}
    pref = d.pref_lineup if d.pref_lineup and set(d.pref_lineup) <= own else None
    default = d.default_lineup()
    # the next game and the opponent's probable starter (the hub card's: the engine's pick on game day, the
    # rotation-order projection before it), so the lineup can be set against his throwing hand
    nxt = None
    try:
        nj = next_game_json(d)
    except Exception:                                           # display only: never blocks the Lineup tab
        nj = None
    if nj:
        opp_side = "away" if nj["side"] == "home" else "home"
        nxt = {"date": nj["date"], "side": nj["side"], "opp": nj["teams"][opp_side], "opp_tid": nj[opp_side], "conf_game": nj["conf_game"],
               "series": nj["series"], "stage": nj["stage"], "starter": (nj.get("probables") or {}).get(opp_side)}
    t = d.team
    rotation = {"weekend": [p.pid for p in t.weekend_sp], "midweek": [p.pid for p in t.midweek_sp], "custom": bool(getattr(d, "rotation", False)), "locked": d.runner is not None,
                "pitchers": [dict(player_json(p), stats=_pit_stats(d.pstats[p.pid]), hand=_hand(p), year=_year(p)) for p in staff(t)]}
    return {"rotation": rotation, "team": d.tname(d.tid), "lineup": list(pref or default), "custom": pref is not None, "default": default, "next": nxt,
            "batters": [dict(player_json(p), stats=_bat_stats(d.bstats[p.pid]), hand=_hand(p), year=_year(p)) for p in d.team.batters]}


# ---- money pools (Phase 8 bookkeeping: program/money.py) ------------------------------------------------------
def ensure_money(d: Dynasty) -> None:
    """Set up the pools and every rostered player's deal (a new dynasty, or a save from before the money pools)."""
    from program import money
    from config import phase8
    if phase8.on("money") and getattr(d.league, "money", None) is None:
        money.setup(d.cfg, d.league, d.seed, d.year)


def money_records(d: Dynasty) -> dict:
    """tid -> {"w", "l", "reach"}: every team's record this season (postseason included) and how far it went."""
    rec = {t.tid: {"w": 0, "l": 0, "reach": None} for t in d.league.teams}
    games = [(g[1], g[2], g[3], g[4]) for g in d.reg_games] + [(r["home"], r["away"], r["hr"], r["ar"]) for r in d.post_calls]
    for h, a, hr, ar in games:
        win, lose = (h, a) if hr > ar else (a, h)
        rec[win]["w"] += 1
        rec[lose]["l"] += 1
    field = (d.post.get("field") or {}).get("field") or []
    for t in field:
        rec[t]["reach"] = "regional"
    for r in d.post_calls:
        if r["stage"] == "super":
            rec[r["home"]]["reach"] = rec[r["away"]]["reach"] = "super"
    for t in (d.post.get("ncaa") or {}).get("cws") or []:
        rec[t]["reach"] = "omaha"
    return rec


def budget_json(d: Dynasty, tid: int | None = None) -> dict:
    """A program's budget (the Budget screen): its pools, what is committed and free, and each player's deal; with
    the median of its tier for comparison. Bookkeeping only until Phase 9 offers."""
    from program import money
    ensure_money(d)
    t = d.team if tid is None else d.league.teams[tid]
    j = money.team_json(d.league, t.tid)
    tier = [money.team_json(d.league, u.tid) for u in d.league.teams if u.tier == t.tier]
    med = lambda f: float(np.median([f(x) for x in tier]))
    role = {"regular": "regular", "bench": "bench", "sp_weekend": "weekend starter", "sp_midweek": "midweek starter", "rp": "reliever"}
    players = []
    for p in money.roster(t):
        m = money.player_json(d.league, p, t.tid)
        if m:
            players.append(dict(m, pid=p.pid, name=p.name, year=_year(p), pos=(p.pos or "P").upper() if p.side == "bat" else "P",
                                role=role.get(p.group, p.group)))
    players.sort(key=lambda x: (-x["total"], x["name"]))
    return {"team": d.tname(t.tid), "tid": t.tid, "tier": t.tier, "budget": j, "players": players,
            "tier_median": {"equivalents": med(lambda x: x["scholarship"]["equivalents"]), "budget": med(lambda x: x["budget"]),
                            "revenue_share": med(lambda x: x["revenue_share"]["pool"]), "nil": med(lambda x: x["nil"]["capacity"])},
            "tier_rank": 1 + sum(1 for x in tier if x["budget"] + x["nil"]["capacity"] > j["budget"] + j["nil"]["capacity"]), "tier_teams": len(tier)}


def roster_json(d: Dynasty, tid: int | None = None) -> dict:
    """A roster (the user's by default) with ratings, position, bats and throws, the season line, and each
    pitcher's last outing (date and pitches) from the Decider's rest history: the facts behind the AI's rest rule,
    which is internal. Class or year: a dash until Phase 8 draws it."""
    t = d.team if tid is None else d.league.teams[tid]
    today = d.date_now()
    try:
        risk = d.risk() if all(getattr(p, "year", "") for p in t.batters) else None
    except Exception:                                           # display only: never blocks the roster
        risk = None
    rk = lambda p: _risk_json(d, p, risk) if risk else None
    bats = [dict(player_json(p), stats=_bat_stats(d.bstats[p.pid]), hand=_hand(p), year=_year(p), risk=rk(p), dev=_dev_json(p)) for p in t.batters]
    pits = []
    for p in staff(t):
        h = d.mgr.history.get(p.pid, [])
        last = h[-1] if h else None
        pits.append(dict(player_json(p), stats=_pit_stats(d.pstats[p.pid]), hand=_hand(p), year=_year(p), risk=rk(p), dev=_dev_json(p),
                         last_outing={"date": int(last[0]), "pitches": int(last[1]), "days_ago": int(today - last[0])} if last else None,
                         outings=len(h)))
    return {"team": d.tname(t.tid), "engine_name": t.name, "batters": bats, "pitchers": pits, "date": today}


def _conf_seeds(d: Dynasty) -> dict:
    """The conference tournament seeds the pipeline uses: the same World seed and call order (sorted conferences)
    reproduce its tie-break draws. Only meaningful once the regular season is over."""
    w = SeasonWorld(d.cfg, d.league, np.random.Generator(np.random.PCG64(_child(d._s_post, 0))))
    out = {}
    for conf, f in sorted(w.formats.items()):
        order = w.seeds(conf, d.reg_games)
        if order:
            teams = order[:f["teams"]]
            host = None                      # the engine's own host rule (engine/world.py conference_tournaments)
            if f["site_detail"] in ("campus", "campus_regular_season_champion"):
                host = teams[0]
            elif f["site_detail"] == "campus_predetermined":
                h = w.member_host.get(conf)
                host = h if h in teams else None
            out[conf] = {"teams": teams, "format": f["format"], "description": f["description"], "site": f["site_detail"], "venue": f.get("venue", ""), "host": host}
    d._conf_seeds_cache = (d.stage, out)
    return out


@functools.lru_cache(maxsize=1)
def _formats() -> dict:
    """The engine's conference tournament formats (data/conf_tournaments/formats_2025.json): site_detail per conference."""
    from engine.world import FORMATS
    return json.loads(FORMATS.read_text())["conferences"]


def conf_hosts(d: Dynasty) -> dict:
    """conference -> (site_detail, host tid or None), from the seeds the pipeline uses (cached per stage)."""
    if d.stage == "regular":
        return {}
    c = getattr(d, "_conf_seeds_cache", None)
    seeds = c[1] if c and c[0] == d.stage else _conf_seeds(d)
    return {conf: (sd["site"], sd["host"]) for conf, sd in seeds.items()}


def game_venue(d: Dynasty, stage: str, home: int, away: int, neutral: bool) -> dict | None:
    """The ballpark of a dynasty game by stage (app/identity.py game_venue): the home park in the regular season, the
    regional host's park, the super host's park (its home team), Omaha for the CWS, and for a conference tournament the
    confirmed 2025 site (neutral formats) or the campus host's park; None when nothing is confirmed (never a guess)."""
    if stage == "regional":
        host = next((reg[0] for reg in d.post.get("regionals", []) if home in reg and away in reg), None)
        return identity.game_venue(stage, home, neutral, host_tid=host)
    if stage == "super":
        return identity.game_venue(stage, home, False, host_tid=home)
    if stage == "conf":
        conf = d.real_conf[home]
        site, host = conf_hosts(d).get(conf, (None, None))
        if site is None:
            site = _formats().get(conf, {}).get("site_detail")
        return identity.game_venue(stage, home, neutral, host_tid=host if host is not None else (None if neutral else home), conference=conf, site_detail=site)
    return identity.game_venue(stage, home, neutral)


def postseason_json(d: Dynasty) -> dict:
    """Conference tournaments (format, seeds, games), Selection Monday (the field, hosts, national seeds, the
    user's status), regionals, supers and the CWS from the recorded games."""
    name = lambda t: d.tname(t)
    out = {"stage": d.stage, "tid": d.tid, "mine_conf": d.real_conf[d.tid]}
    if d.stage == "regular":
        out["note"] = "The postseason begins when the regular season ends."
        return out
    seeds = _conf_seeds(d)
    games = [r for r in d.post_calls]
    gj = lambda r, k: dict(game_json(d, r), k=k)
    conf_done = d.post.get("conference", {})
    out["conference"] = {}
    for conf, sd in seeds.items():
        cg = [gj(r, k) for k, r in enumerate(games) if r["stage"] == "conf" and r["home"] in sd["teams"] and r["away"] in sd["teams"]]
        site = identity.tournament_site(conf) if sd["site"] == "neutral" else None
        host_v = identity.venue(sd["host"]) if sd.get("host") is not None else None
        out["conference"][conf] = {"format": sd["format"], "description": sd["description"], "site": sd["site"], "full": schools.conference_full(conf),
                                   "venue": site["venue"] + (f" · {site['city']}" if site["city"] else "") if site else (host_v["text"] if host_v else None),
                                   "host": {"tid": sd["host"], "name": name(sd["host"])} if sd.get("host") is not None else None,
                                   "seeds": [{"seed": i + 1, "tid": t, "name": name(t), "me": t == d.tid} for i, t in enumerate(sd["teams"])],
                                   "games": cg, "champion": conf_done.get(conf, {}).get("champion"),
                                   "champion_name": name(conf_done[conf]["champion"]) if conf in conf_done else None}
    f = d.post.get("field")
    if f:
        rank = f["rank"]
        national = [{"seed": i + 1, "tid": t, "name": name(t), "rpi_rank": rank.get(t), "me": t == d.tid} for i, t in enumerate(f["national_seeds"])]
        autos = set(f["auto"])
        field = [{"tid": t, "name": name(t), "conference": d.real_conf[t], "rpi_rank": rank.get(t), "auto": t in autos,
                  "national_seed": (f["national_seeds"].index(t) + 1) if t in f["national_seeds"] else None,
                  "line": f["seed_order"].index(t) // 16 + 1, "me": t == d.tid} for t in f["seed_order"]]
        mine = next((x for x in field if x["me"]), None)
        out["selection"] = {"national_seeds": national, "field": field, "my_status": mine or {"in": False, "rpi_rank": rank.get(d.tid)},
                            "in_field": mine is not None}
        regs = d.post.get("regionals", [])
        reg_games = [gj(r, k) for k, r in enumerate(games) if r["stage"] == "regional"]
        out["regionals"] = [{"n": i + 1, "host": name(reg[0]), "teams": [{"seed": j + 1, "tid": t, "name": name(t), "me": t == d.tid} for j, t in enumerate(reg)],
                             "games": [g for g in reg_games if g["home"] in reg and g["away"] in reg], "winner": None} for i, reg in enumerate(regs)]
        out["supers"] = [gj(r, k) for k, r in enumerate(games) if r["stage"] == "super"]
        out["cws"] = [gj(r, k) for k, r in enumerate(games) if r["stage"] == "cws"]
        nc = d.post.get("ncaa")
        if nc:
            for i, row in enumerate(nc["regionals"]):
                out["regionals"][i]["winner"] = name(row["winner"])
            out["super_rows"] = [{"teams": [name(t) for t in s["teams"]], "host": name(s["host"]), "winner": name(s["winner"])} for s in nc["supers"]]
            out["champion"], out["runner_up"] = name(nc["champion"]), name(nc["runner_up"])
            out["cws_teams"] = [name(t) for t in nc["cws"]]
        out["bracket"] = bracket_json(d, regs, reg_games, out["supers"], out["cws"], f)
    return out


def _de_result(teams: list, games: list) -> dict:
    """A four-team double elimination's state from its games in call order: each team's wins and losses, whether
    it is out, and the winner once three teams have two losses (the engine's double_elim plays G1 1v4, G2 2v3,
    G3 losers, G4 winners, G5 the one-loss teams, G6 the final, G7 if the unbeaten team loses G6)."""
    w = {t: 0 for t in teams}; l = {t: 0 for t in teams}
    for g in games:
        win, lose = (g["home"], g["away"]) if g["hr"] > g["ar"] else (g["away"], g["home"])
        w[win] += 1; l[lose] += 1
    out = [t for t in teams if l[t] >= 2]
    alive = [t for t in teams if l[t] < 2]
    winner = alive[0] if len(out) == 3 and len(alive) == 1 else None
    return {"wins": w, "losses": l, "winner": winner, "done": winner is not None}


def bracket_json(d: Dynasty, regs: list, reg_games: list, super_games: list, cws_games: list, f: dict) -> dict:
    """The NCAA tournament as a bracket: 16 regional cards (four teams, double elimination, the host at home), 8 super
    regionals (best of three, regional k against 16 - k), the two Omaha brackets (supers 1, 8, 4, 5 and 2, 7, 3, 6)
    and the best-of-three finals, filled in from the recorded games as they finish."""
    name, abbr = d.tname, d.tabbr
    seed_no = {t: i + 1 for i, t in enumerate(f["national_seeds"])}
    team = lambda t, seed=None: {"tid": t, "name": name(t), "abbr": abbr(t), "me": t == d.tid, "seed": seed, "national_seed": seed_no.get(t)}
    regionals, reg_w = [], []
    for i, reg in enumerate(regs):
        games = [g for g in reg_games if g["home"] in reg and g["away"] in reg]
        for n, g in enumerate(games):
            g["label"] = f"G{n + 1}"
        r = _de_result(list(reg), games)
        regionals.append({"n": i + 1, "host": team(reg[0], 1), "venue": identity.venue_text(identity.venue(reg[0])), "teams": [dict(team(t, j + 1), w=r["wins"][t], l=r["losses"][t], out=r["losses"][t] >= 2) for j, t in enumerate(reg)],
                          "games": games, "winner": team(r["winner"]) if r["winner"] else None, "done": r["done"]})
        reg_w.append(r["winner"])
    supers = []
    sup_w = []
    for k in range(8):
        a, b = reg_w[k], reg_w[15 - k]
        teams = [t for t in (a, b) if t is not None]
        games = [g for g in super_games if a is not None and b is not None and {g["home"], g["away"]} == {a, b}]
        wins = {t: sum(1 for g in games if (g["home"] if g["hr"] > g["ar"] else g["away"]) == t) for t in teams}
        winner = next((t for t in teams if wins.get(t, 0) >= 2), None)
        host = games[0]["home"] if games else (min((a, b), key=lambda t: (seed_no.get(t, 99), t)) if a is not None and b is not None else None)
        supers.append({"n": k + 1, "regionals": [k + 1, 16 - k], "venue": identity.venue_text(identity.venue(host)) if host is not None else None, "teams": [dict(team(t), wins=wins.get(t, 0), host=t == host) for t in (a, b)] if a is not None and b is not None
                       else [dict(team(t), wins=0, host=False) if t is not None else None for t in (a, b)],
                       "games": games, "winner": team(winner) if winner else None, "done": winner is not None})
        sup_w.append(winner)
    b1 = [sup_w[i] for i in (0, 7, 3, 4)]
    b2 = [sup_w[i] for i in (1, 6, 2, 5)]
    brackets, bracket_w = [], []
    for n, b in enumerate((b1, b2)):
        teams = [t for t in b if t is not None]
        games = [g for g in cws_games if g["home"] in teams and g["away"] in teams]
        for j, g in enumerate(games):
            g["label"] = f"G{j + 1}"
        r = _de_result(teams, games) if len(teams) == 4 else {"wins": {t: 0 for t in teams}, "losses": {t: 0 for t in teams}, "winner": None, "done": False}
        order = sorted(teams, key=lambda t: (seed_no.get(t, 99), t))
        brackets.append({"n": n + 1, "supers": [1, 8, 4, 5] if n == 0 else [2, 7, 3, 6],
                         "teams": [dict(team(t, order.index(t) + 1), w=r["wins"][t], l=r["losses"][t], out=r["losses"][t] >= 2) for t in order]
                                  + [None] * (4 - len(teams)),
                         "games": games, "winner": team(r["winner"]) if r["winner"] else None, "done": r["done"]})
        bracket_w.append(r["winner"])
    fa, fb = bracket_w
    fgames = [g for g in cws_games if fa is not None and fb is not None and {g["home"], g["away"]} == {fa, fb}]
    fwins = {t: sum(1 for g in fgames if (g["home"] if g["hr"] > g["ar"] else g["away"]) == t) for t in (fa, fb) if t is not None}
    champion = next((t for t in (fa, fb) if t is not None and fwins.get(t, 0) >= 2), None)
    finals = {"teams": [dict(team(t), wins=fwins.get(t, 0)) if t is not None else None for t in (fa, fb)], "games": fgames,
              "winner": team(champion) if champion else None, "done": champion is not None}
    return {"regionals": regionals, "supers": supers, "cws": {"brackets": brackets, "finals": finals, "venue": f"{identity.OMAHA['name']} · {identity.OMAHA['city']}"}}


def summary_json(d: Dynasty) -> dict:
    """End of Year 1: the final record, the postseason result, team leaders, the national champion."""
    me = d.tid
    rec, crec = d.records().get(me, [0, 0]), d.records(True).get(me, [0, 0])
    mine_post = [r for r in d.post_calls if me in (r["home"], r["away"])]
    stages = [r["stage"] for r in mine_post]
    result = "missed the postseason"
    f = d.post.get("field")
    nc = d.post.get("ncaa")
    if nc and nc["champion"] == me:
        result = "national champions"
    elif nc and nc["runner_up"] == me:
        result = "national runner-up"
    elif "cws" in stages:
        result = "reached the College World Series"
    elif "super" in stages:
        result = "reached a super regional"
    elif "regional" in stages:
        result = "played in a regional"
    elif f and me in f["field"]:
        result = "selected to the field of 64"
    elif "conf" in stages:
        result = "conference tournament"
    conf_champ = any(v.get("champion") == me for v in d.post.get("conference", {}).values())
    ts = team_stats_json(d)
    bat = [b for b in ts["batting"] if b["stats"]["pa"] >= 2 * sum(rec)]
    lead = {"avg": max(bat, key=lambda b: b["stats"]["avg"]) if bat else None, "hr": max(ts["batting"], key=lambda b: b["stats"]["hr"]) if ts["batting"] else None,
            "ops": max(bat, key=lambda b: b["stats"]["ops"]) if bat else None,
            "era": min([p for p in ts["pitching"] if p["stats"]["outs"] >= 3 * sum(rec)] or ts["pitching"], key=lambda p: p["stats"]["era"]) if ts["pitching"] else None,
            "k": max(ts["pitching"], key=lambda p: p["stats"]["k"]) if ts["pitching"] else None}
    return {"year": d.year, "team": d.tname(d.tid), "record": rec, "conf_record": crec, "rpi_rank": (f["rank"].get(me) if f else d.rpi_rank().get(me)),
            "result": result, "conference_champion": conf_champ, "leaders": (d.offseason or {}).get("review") or lead if d.camp_open() else lead,
            "champion": d.tname(nc["champion"]) if nc else None, "runner_up": d.tname(nc["runner_up"]) if nc else None,
            "done": d.stage == "done",
            # Phase 8: Year 2 is playable once every player carries a class year (a dynasty started before does not)
            "camp": d.camp_open(), "next_year": d.year + 1, "can_advance": d.stage == "done" and all(getattr(t, "tb", None) is not None for t in d.league.teams) and all(getattr(p, "year", "") for p in d.league.players),
            "history": getattr(d, "history", []), "awards": _awards(d),
            "portal": app_recruiting.portal_state(d)}


def _awards(d: Dynasty) -> dict | None:
    from app import history
    return history.awards_json(d) or (history.of(d)["awards"].get(d.year) if d.camp_open() else None)


# ---- the player page ---------------------------------------------------------------------------------
def _split_stats(row: list | None) -> dict | None:
    """A split's line: PA, AB, H, 2B, 3B, HR, BB, HBP, K and the rates (no SF in the log's count: OBP uses AB + BB + HBP)."""
    if not row:
        return None
    pa, ab, h, d2, d3, hr, bb, hbp, k = row
    tb = h + d2 + 2 * d3 + 3 * hr
    den = ab + bb + hbp
    return {"pa": pa, "ab": ab, "h": h, "2b": d2, "3b": d3, "hr": hr, "bb": bb, "hbp": hbp, "k": k,
            "avg": round(h / ab, 3) if ab else 0.0, "obp": round((h + bb + hbp) / den, 3) if den else 0.0, "slg": round(tb / ab, 3) if ab else 0.0}


def player_page_json(d: Dynasty, pid: int) -> dict | None:
    """Everything the player page shows: the player with his school, ratings, season line, splits by the opponent's
    hand (counted from the game logs), the game log (every game with a line for him, simmed included) and, for a
    pitcher, his outings with pitch counts."""
    if pid not in d.players:
        return None
    p, tid = d.players[pid]
    t = d.league.teams[tid]
    out = dict(player_json(p), hand=_hand(p), year=_year(p), team=schools.team_fields(t), tid=tid, dev=_dev_json(p))
    out["season"] = _bat_stats(d.bstats[pid]) if p.side == "bat" else _pit_stats(d.pstats[pid])
    from app import history
    out["career"] = history.career_json(d, p)
    sp = d.splits.get(pid, {})
    out["splits"] = {"L": _split_stats(sp.get("L")), "R": _split_stats(sp.get("R")), "vs": "LHP / RHP" if p.side == "bat" else "LHB / RHB"}
    log = []
    recs = [r for _, r in sorted(d.results.items())] + list(d.post_calls)
    for rec in recs:
        side = "home" if rec["home"] == tid else "away" if rec["away"] == tid else None
        if side is None or "box" not in rec:
            continue
        rows = rec["box"][side]["bat" if p.side == "bat" else "pit"]
        hit = [r for r in rows if int(r[0]) == pid]
        if not hit:
            continue
        line = batting_line([int(x) for x in hit[0][1:]]) if p.side == "bat" else pitching_line([int(x) for x in hit[0][1:]])
        opp = rec["away"] if side == "home" else rec["home"]
        mine, theirs = (rec["hr"], rec["ar"]) if side == "home" else (rec["ar"], rec["hr"])
        log.append({"date": rec["date"], "i": rec.get("i"), "k": rec.get("k"), "stage": rec["stage"], "side": side, "opp": opp,
                    "opp_name": d.tname(opp), "opp_abbr": d.tabbr(opp), "result": f"{'W' if mine > theirs else 'L'} {mine}-{theirs}", "line": line})
    out["game_log"] = log
    if p.side == "pit":
        h = d.mgr.history.get(pid, []) if d.mgr else []
        out["outings"] = [{"date": int(x[0]), "pitches": int(x[1])} for x in h]
    return out


# ---- the team page ------------------------------------------------------------------------------------
def team_page_json(d: Dynasty, tid: int) -> dict | None:
    """Any school's page: identity, record and RPI, the roster with ratings and season lines, the schedule and
    results, its conference standing and its report card (Omaha Contender from this dynasty's draw)."""
    if not 0 <= tid < len(d.league.teams):
        return None
    t = d.league.teams[tid]
    rec, crec, rank = d.records().get(tid, [0, 0]), d.records(True).get(tid, [0, 0]), d.rpi_rank().get(tid)
    st = standings_json(d)
    conf = schools.conference_of(tid, d.real_conf[tid])
    card = schools.report_card(tid, schools.omaha_grades(d.league.teams).get(tid)) if schools.available() else None
    return {"team": schools.team_fields(t), "tid": tid, "record": rec, "conf_record": crec, "rpi_rank": rank, "me": tid == d.tid,
            "roster": roster_json(d, tid), "schedule": schedule_json(d, tid),
            "standing": {"conference": conf, "conference_full": schools.conference_full(conf), "rows": st["conferences"].get(conf, [])}, "report_card": card,
            "games_played": sum(rec), "history": program_history(d, tid), "ratings": ratings_2080(d)[tid]}


def program_history(d: Dynasty, tid: int) -> list:
    from app import history
    return history.program_json(d, tid)
