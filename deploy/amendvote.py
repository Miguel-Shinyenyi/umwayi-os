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
from umwayi import amend, panel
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
    try:
        roles = shadow.judges_for(author, names, seed or _secrets.token_hex(16), f"amend {aid}", root=root)
    except panel.PanelError as e:
        raise amend.AmendError(f"refused: the panel cannot judge ({e}). Nothing was changed.") from e
    judges = [(roles.judges[0], _platform_of(root, names, roles.judges[0])),
              (roles.judges[1], _platform_of(root, names, roles.judges[1]))]
    ask = run or shadow._agent_run
    nonce = _secrets.token_hex(8)
    texts = [ask(str(root), name, amend._judge_prompt(record, nonce)) for name, _p in judges]
    return amend.record_vote(root, aid, judges, texts, nonce, today=today, now=now, send=_send)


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
