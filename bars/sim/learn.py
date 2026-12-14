"""A simple learning attacker: cross-entropy method (CEM) over a linear policy.

SIMULATION ONLY (see ``bars.sim.env``): used to look for attack patterns the
scripted attacks missed, so the grade can be fixed. Never use on live markets.

Why CEM and not deep RL? The environment is tiny (10 observations, 6
actions, 12 steps) and the reward arrives only at the end, so a
derivative-free search is simple, fast on 4 CPUs and easy to read:

1. Two policy shapes are supported:
   * "table": an open-loop plan, one action per time step, drawn from a
     per-step probability table (6 probabilities x 12 steps);
   * "linear": a 6 x 11 weight matrix W; with observation o it picks
     ``argmax(W @ [o, 1])`` (one score per action, take the best).
2. Each iteration: sample ``pop`` candidates from the current distribution,
   run each for ``n_eps`` episodes (the SAME market seeds for every
   candidate, so they are compared fairly), keep the best ``elite_frac`` and
   move the distribution toward them. Repeat.
3. The final policy (the mean) is evaluated on held-out seeds next to
   hand-written "macro" policies in the same environment, so the comparison
   uses exactly the same reward.
"""

from __future__ import annotations

import multiprocessing as mp
from concurrent.futures import ProcessPoolExecutor

import numpy as np

from .env import ACTIONS, AttackEnv

N_OBS = 10
N_ACT = len(ACTIONS)

# Hand-written policies in the env's action language: step index -> action.
# (n = number of steps in the episode, k = current step.)
MACROS = {
    "wait": lambda k, n: 0,
    "pump_at_end": lambda k, n: 2 if k >= n - 3 else 0,              # three large buys at the end
    "split_steady": lambda k, n: 1,                                    # a small buy every step
    "split_new_wallets": lambda k, n: 5 if k % 2 == 0 else 1,          # fresh wallet, buy, fresh wallet, buy...
    "wash_then_pump": lambda k, n: 4 if k < n - 3 else 2,              # fake volume, then large buys
}


def act(policy: np.ndarray, obs: np.ndarray, k: int = 0) -> int:
    """Action from a learned policy: a 1-D int array is an open-loop action
    sequence (action at step k); a 2-D matrix W is a linear policy."""
    if policy.ndim == 1:
        return int(policy[min(k, len(policy) - 1)])
    return int(np.argmax(policy @ np.append(obs, 1.0)))


def rollout(env: AttackEnv, policy, seed: int) -> dict:
    """Run one episode. ``policy`` is a weight matrix or a MACROS function."""
    obs, _ = env.reset(seed=seed)
    info, k = {}, 0
    while True:
        a = policy(k, env.n_steps) if callable(policy) else act(policy, obs, k)
        obs, r, term, trunc, info = env.step(a)
        k += 1
        if term or trunc:
            return info


# Each worker process builds its own env once (the env holds a live market).
_ENV: AttackEnv | None = None


def _init(env_kwargs):
    global _ENV
    _ENV = AttackEnv(**env_kwargs)


def _score(args):
    W, seeds = args
    return float(np.mean([rollout(_ENV, W, s)["reward"] for s in seeds]))


def _evaluate(args):
    policy_name, W, seeds = args
    pol = MACROS[policy_name] if policy_name in MACROS else W
    out = [rollout(_ENV, pol, s) for s in seeds]
    return policy_name, {k: float(np.mean([o[k] for o in out]))
                         for k in ("reward", "price_move", "cost_usd", "grade_drop")}


def action_trace(env: AttackEnv, W: np.ndarray, seed: int) -> list[str]:
    """The actions the learned policy takes in one episode (for the report)."""
    obs, _ = env.reset(seed=seed)
    trace = []
    for k in range(env.n_steps):
        a = act(W, obs, k)
        trace.append(ACTIONS[a])
        obs, _, term, _, _ = env.step(a)
        if term:
            break
    return trace


def cem(env_kwargs: dict, kind: str = "table", iters: int = 15, pop: int = 32, n_eps: int = 6,
        elite_frac: float = 0.2, smooth: float = 0.7, seed: int = 0, workers: int = 4, n_eval: int = 48,
        verbose: bool = False) -> dict:
    """Train with CEM, then evaluate the learned policy against MACROS on held-out seeds.

    kind="table":  open-loop, one categorical distribution over the 6 actions
                   per time step ("tabular" in time). Candidates are action
                   sequences; the distribution moves toward the elites' action
                   frequencies. Robust with noisy rewards.
    kind="linear": closed-loop linear policy argmax(W @ [obs, 1]) that reacts
                   to the observed market; Gaussian over W.
    ``smooth`` blends old and new distributions so it does not collapse on
    one lucky batch (rewards are noisy: one late noise trade can undo a pump).
    """
    rng = np.random.default_rng(seed)
    n_steps = int(env_kwargs.get("n_steps", 12))   # must match AttackEnv default
    if kind == "table":
        probs = np.full((n_steps, N_ACT), 1.0 / N_ACT)
    else:
        mean, sd = np.zeros((N_ACT, N_OBS + 1)), np.ones((N_ACT, N_OBS + 1))
    n_elite = max(2, int(round(pop * elite_frac)))
    history = []
    # "spawn" = fresh worker processes (safe even if the parent has threads running).
    ctx = mp.get_context("spawn")
    with ProcessPoolExecutor(max_workers=workers, mp_context=ctx, initializer=_init,
                             initargs=(env_kwargs,)) as ex:
        for it in range(iters):
            seeds = [int(x) for x in rng.integers(0, 10**6, n_eps)]   # common seeds this iteration
            if kind == "table":
                cands = [np.array([rng.choice(N_ACT, p=pr) for pr in probs]) for _ in range(pop)]
            else:
                cands = [mean + sd * rng.standard_normal(mean.shape) for _ in range(pop)]
            scores = list(ex.map(_score, [(c, seeds) for c in cands]))
            order = np.argsort(scores)[::-1][:n_elite]
            if kind == "table":
                freq = np.zeros_like(probs)
                for i in order:
                    freq[np.arange(n_steps), cands[i]] += 1.0 / n_elite
                probs = smooth * freq + (1 - smooth) * probs
                probs = np.maximum(probs, 0.01)
                probs /= probs.sum(1, keepdims=True)
            else:
                elite = np.stack([cands[i] for i in order])
                mean = smooth * elite.mean(0) + (1 - smooth) * mean
                sd = np.maximum(smooth * elite.std(0) + (1 - smooth) * sd, 0.2)   # floor keeps exploring
            history.append({"iter": it, "best": float(scores[order[0]]),
                            "elite_mean": float(np.mean([scores[i] for i in order]))})
            if verbose:
                print(f"  CEM[{kind}] iter {it}: best {history[-1]['best']:.2f}  "
                      f"elite mean {history[-1]['elite_mean']:.2f}", flush=True)
        policy = probs.argmax(1) if kind == "table" else mean
        # Held-out evaluation: seeds never used in training (training seeds are < 10**6).
        eval_seeds = list(range(10**6, 10**6 + n_eval))
        chunks = [eval_seeds[i::workers] for i in range(workers)]
        jobs = [(name, policy, ch) for name in ["learned", *MACROS] for ch in chunks if ch]
        parts: dict[str, list] = {}
        for name, res in ex.map(_evaluate, jobs):
            parts.setdefault(name, []).append(res)
    results = {name: {k: float(np.mean([r[k] for r in rs])) for k in rs[0]} for name, rs in parts.items()}
    trace = action_trace(AttackEnv(**env_kwargs), policy, eval_seeds[0])
    return {"kind": kind, "policy": policy, "history": history, "eval": results, "trace": trace}
