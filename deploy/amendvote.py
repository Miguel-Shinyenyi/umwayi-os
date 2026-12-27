"""An amendment's vote (muse try 6, step 1): drawing the judges and asking them is panel work.

`umwayi amend` keeps the proposal, the evidence, the record, the rules and the parsing (`umwayi/amend.py`,
standard library only). This module stands on it, the way `deploy/panelstep.py` stands on the core: it draws
the judges with `deploy.shadow.judges_for` (never the author), asks each one for its text, and records the
vote with `amend.record_vote`, passing the owner's notice sender in.

    python3 -m deploy.amendvote ROOT AID --author NAME --panel A B C [--seed HEX] [--date YYYY-MM-DD]

Refusals exit 2 with the fixed sentence; usage errors exit 64. Nothing is written but the vote itself.
"""
from __future__ import annotations

import secrets as _secrets
import sys
from pathlib import Path

from deploy import notify, shadow
from umwayi import amend, needsyou, panel, panelbackup
from umwayi.errors import UmwayiError

USAGE = ("usage: python3 -m deploy.amendvote ROOT AID --author NAME --panel A B C [--seed HEX] "
         "[--date YYYY-MM-DD]")


def _platform_of(root, names, judge: str) -> str:
    try:
        plats = shadow.platforms_of(root, names)
    except Exception:
        plats = []
    table = dict(zip(list(names), list(plats)))
    platform = table.get(judge)
    if platform not in panel.PANEL_PLATFORMS:
        raise amend.AmendError("refused: every judge is of a panel platform. Nothing was changed.")
    return platform


def _send(key: str, kind: str, text: str) -> bool:
    return bool(notify.send(notify.Message(key, kind, text)))


def start_vote(root, aid: str, author: str, names: list, run=None, seed: str | None = None,
               today: str | None = None, now: float | None = None, out=print) -> dict:
    """Ask the panel's judges for their vote, as the panel judges a plan. `run` asks one judge for its text.

    The judges are drawn by `deploy.shadow.judges_for` (never the author), each gets the fixed judge lines
    of `amend.judge_lines`, and their answers are recorded with `amend.record_vote`, which tells the owner
    through `deploy.notify`. This writes nothing but the vote itself."""
    root = Path(root)
    if amend.stopped(root):
        raise amend.AmendError(f"refused: {amend.VETO_FILE} stops all amendments. Nothing was changed.")
    record = amend.show(root, aid)
    if record["status"] != amend.OPEN:
        raise amend.AmendError(f"refused: amendment {aid} is not open for a vote ({record['status']}). "
                               "Nothing was changed.")
    shadow_mode = _shadow(root)
    try:
        roles = shadow.judges_for(author, names, seed or _secrets.token_hex(16), f"amend {aid}", root=root)
    except panel.PanelError as e:
        roles = _fallback_roles(root, author, names, aid) if shadow_mode else None  # G-0706b (NEW-A-06): the same fallback as the queue and plan votes
        if roles is None:
            _keep(root, aid, shadow_mode)
            raise amend.AmendError(f"refused: the panel cannot judge ({e}). Nothing was changed."
                                   + (" The vote is kept and asked first in the next slice." if shadow_mode else "")) from e
    ask = run or shadow._agent_run
    nonce = _secrets.token_hex(8)
    prompt = amend._judge_prompt(record, nonce)
    judges = list(roles.judges)
    texts = [ask(str(root), name, prompt) for name in judges]
    if shadow_mode:
        for _round in range(needsyou.MAX_RESEATS + 1):  # G-0706b: a silent seat is replaced by another model of the roster, as the other panel votes do
            silent = [j for j, t in zip(judges, texts) if panel.parse_verdict(t, nonce) is None]
            if not silent:
                break
            new = _reseat(root, author, names, judges, silent)
            if new == judges:
                break
            out(f"Amendment {aid}: judge {', '.join(silent)} was silent; {', '.join(n for n in new if n not in judges)} sits in (same roster).")
            judges = new
            texts = [ask(str(root), name, prompt) for name in judges]
        silent = [j for j, t in zip(judges, texts) if panel.parse_verdict(t, nonce) is None]
        if silent:
            _keep(root, aid, True)
            raise amend.AmendError(f"refused: judge {', '.join(silent)} gave no verdict and no seat of the roster was free to sit in. "
                                   "Nothing was changed. The vote is kept and asked first in the next slice.")
        shadow.undefer_vote(root, aid)
    # G-0716q (E42-32, e2e 42: `Amendment A-0014 waits for your veto` for a rule of rules.yaml that is never written without the owner's Yes, in a mode with no
    # owner to veto): in shadow mode no veto notice is sent. The open question of the accepted amendment (`amend.owner_question`) is the one notice.
    return amend.record_vote(root, aid, [(n, _platform_of(root, names, n)) for n in judges], texts, nonce, today=today, now=now, send=None if shadow_mode else _send,
                             same_platform_ok=True)  # G-0710c: the draw seats agents of one helper only in the short case; every judge must still accept


def _shadow(root) -> bool:
    try:
        return panelbackup.shadow_on(root) is True
    except Exception:  # noqa: BLE001
        return False


def _keep(root, aid, shadow_mode) -> None:
    """G-0706b: the vote no seat could finish is written to the deferred file (`shadow.defer_vote`) so it is asked first next slice. Never raises."""
    try:
        if shadow_mode:
            shadow.defer_vote(root, aid, "no_seat")
    except Exception:  # noqa: BLE001
        pass


def _plat(root, names, name):
    try:
        return dict(zip(list(names), shadow.platforms_of(root, list(names)))).get(name)
    except Exception:  # noqa: BLE001
        return None


def _fallback_roles(root, author, names, aid):
    """G-0706b (NEW-A-06, e2e37 11:20:04: five amendments `the panel cannot judge`): two free seats of the same roster. G-0710c (e2e38 15:20:53, seven
    amendments refused): two platforms first, else two agents of one helper (the short case); every judge must accept either way. None when
    `shadow.judges_fallback` finds fewer than two seats."""
    try:
        roles = shadow.judges_fallback(root, author, names, f"amend {aid}")
    except Exception:  # noqa: BLE001
        return None
    a, b = (_plat(root, names, n) for n in roles.judges)
    return roles if a and b else None


def _reseat(root, author, names, judges, silent) -> list:
    """The judges with each silent seat given to another agent of the roster (another helper first, G-0710c: else another agent of one helper). `judges` when none is free."""
    roles = panel.Roles(author, tuple(judges))
    new = shadow._reseated(root, author, names, roles, silent)
    if new.judges == roles.judges:
        new = shadow.reseated_fallback(root, author, names, roles, silent)
    out = list(new.judges)
    if len(set(out)) != len(out):
        return list(judges)  # never the same agent twice
    return out


def main(argv=None, out=print, **kw) -> int:
    argv = sys.argv[1:] if argv is None else list(argv)
    try:
        if len(argv) < 2:
            raise ValueError
        root, aid = argv[0], argv[1]
        if not Path(root).is_dir():
            raise ValueError

        def opt(name, n=1):
            i = argv.index(name)
            return argv[i + 1] if n == 1 else argv[i + 1:i + 1 + n]

        author = opt("--author")
        panel_names = []
        for tok in argv[argv.index("--panel") + 1:]:
            if tok.startswith("--"):
                break
            panel_names.append(tok)
        seed = opt("--seed") if "--seed" in argv else None
        today = opt("--date") if "--date" in argv else None
        if not author or not panel_names:
            raise ValueError
        record = start_vote(root, aid, author, list(panel_names), seed=seed, today=today, **kw)
        out(f"Amendment {record['id']}: {record['status']}.")
        if record["status"] == amend.ACCEPTED:
            out(f"It waits for the owner's veto. Veto with: umwayi amend veto {record['id']}")
        else:
            out(f"Reason: {record.get('refuse_reason')}. Nothing was changed.")
        return 0
    except (ValueError, IndexError):
        out(USAGE)
        return 64
    except amend.AmendError as e:
        sys.stderr.write(f"umwayi: error: {e}\n")
        return 2
    except (UmwayiError, Exception) as e:  # noqa: BLE001
        try:
            sys.stderr.write(f"umwayi: amend vote: stopped by an unexpected error ({type(e).__name__}). "
                             "Nothing was changed.\n")
        except Exception:
            pass
        return 2


if __name__ == "__main__":
    sys.exit(main())
