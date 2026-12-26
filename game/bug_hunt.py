#!/usr/bin/env python3
"""Original community Bug Hunt game for a GitHub profile README.

Moves arrive as GitHub issues. The workflow passes the issue title and actor
through environment variables; this script strictly allowlists the title
format and never evaluates untrusted text.
"""

from __future__ import annotations

import argparse
import copy
import json
import os
import re
import sys
from pathlib import Path
from urllib.parse import quote

BOARD_SIZE = 5
WIN_LENGTH = 4
TEAMS = {
    "bug": {"label": "Bug", "symbol": "🐛"},
    "fix": {"label": "Fix", "symbol": "✅"},
}
START_MARKER = "<!-- bug-hunt:start -->"
END_MARKER = "<!-- bug-hunt:end -->"
REPO_ISSUES_URL = "https://github.com/Hanshuk/Hanshuk/issues/new"
MOVE_TITLE_RE = re.compile(
    r"^bug-hunt\|move\|g(?P<game>[1-9][0-9]*)\|t(?P<turn>0|[1-9][0-9]*)\|"
    r"(?P<row>[1-5])(?P<col>[A-E])$"
)
ACTOR_RE = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,37}[A-Za-z0-9])?$")


def initial_state() -> dict:
    return {
        "version": 1,
        "game_id": 1,
        "turn": 0,
        "next_team": "bug",
        "board": [None] * (BOARD_SIZE * BOARD_SIZE),
        "last_player": None,
        "stats": {
            "games_completed": 0,
            "bug_wins": 0,
            "fix_wins": 0,
            "draws": 0,
            "total_moves": 0,
        },
        "last_result": None,
        "history": [],
    }


def validate_state(state: dict) -> None:
    if state.get("version") != 1:
        raise ValueError("unsupported Bug Hunt state version")
    if not isinstance(state.get("game_id"), int) or state["game_id"] < 1:
        raise ValueError("invalid game_id")
    if not isinstance(state.get("turn"), int) or not 0 <= state["turn"] <= 25:
        raise ValueError("invalid turn")
    if state.get("next_team") not in TEAMS:
        raise ValueError("invalid next_team")
    board = state.get("board")
    if (
        not isinstance(board, list)
        or len(board) != BOARD_SIZE * BOARD_SIZE
        or any(cell not in (None, "bug", "fix") for cell in board)
    ):
        raise ValueError("invalid board")
    if sum(cell is not None for cell in board) != state["turn"]:
        raise ValueError("turn does not match board")
    stats = state.get("stats")
    if not isinstance(stats, dict) or any(
        not isinstance(stats.get(key), int) or stats[key] < 0
        for key in (
            "games_completed",
            "bug_wins",
            "fix_wins",
            "draws",
            "total_moves",
        )
    ):
        raise ValueError("invalid stats")
    if not isinstance(state.get("history"), list):
        raise ValueError("invalid history")


def coordinate(row: int, col: int) -> str:
    return f"{row + 1}{chr(ord('A') + col)}"


def has_win(board: list, team: str) -> bool:
    directions = ((0, 1), (1, 0), (1, 1), (1, -1))
    for row in range(BOARD_SIZE):
        for col in range(BOARD_SIZE):
            if board[row * BOARD_SIZE + col] != team:
                continue
            for d_row, d_col in directions:
                end_row = row + d_row * (WIN_LENGTH - 1)
                end_col = col + d_col * (WIN_LENGTH - 1)
                if not (0 <= end_row < BOARD_SIZE and 0 <= end_col < BOARD_SIZE):
                    continue
                if all(
                    board[(row + d_row * step) * BOARD_SIZE + col + d_col * step]
                    == team
                    for step in range(WIN_LENGTH)
                ):
                    return True
    return False


def _outcome(status: str, message: str, changed: bool = False) -> dict:
    return {"status": status, "message": message, "changed": changed}


def process_move(state: dict, title: str, actor: str) -> tuple[dict, dict]:
    """Return (new_state, outcome). Rejected moves return the input state."""
    validate_state(state)

    if not title.startswith("bug-hunt"):
        return state, _outcome("ignore", "Not a Bug Hunt move.")

    match = MOVE_TITLE_RE.fullmatch(title)
    if not match:
        return state, _outcome(
            "rejected",
            "That Bug Hunt move title was not in the expected format, so no move was made. "
            "Please use one of the board links on the profile and do not edit the pre-filled title.",
        )

    if not ACTOR_RE.fullmatch(actor or ""):
        return state, _outcome(
            "rejected", "That move could not be attributed to a valid GitHub user, so no move was made."
        )

    game_id = int(match.group("game"))
    turn = int(match.group("turn"))
    row = int(match.group("row")) - 1
    col = ord(match.group("col")) - ord("A")
    cell_name = coordinate(row, col)

    if game_id != state["game_id"] or turn != state["turn"]:
        return state, _outcome(
            "rejected",
            "That board has already moved on, so this stale move was not applied. "
            "Please refresh the profile and choose a square on the current board.",
        )

    if state["last_player"] and actor.casefold() == state["last_player"].casefold():
        return state, _outcome(
            "rejected",
            "Nice try — the same player cannot make two moves in a row in the same game. "
            "Please wait for someone else to play the next turn.",
        )

    index = row * BOARD_SIZE + col
    if state["board"][index] is not None:
        return state, _outcome(
            "rejected",
            f"Square {cell_name} is already occupied, so no move was made. "
            "Please refresh the profile and pick an empty square.",
        )

    new_state = copy.deepcopy(state)
    team = new_state["next_team"]
    symbol = TEAMS[team]["symbol"]
    label = TEAMS[team]["label"]
    new_state["board"][index] = team
    new_state["turn"] += 1
    new_state["last_player"] = actor
    new_state["stats"]["total_moves"] += 1
    move_entry = f"Game {game_id}: @{actor} played {symbol} {label} at {cell_name}."
    new_state["history"] = (new_state["history"] + [move_entry])[-12:]

    won = has_win(new_state["board"], team)
    drawn = not won and all(cell is not None for cell in new_state["board"])

    if won or drawn:
        new_state["stats"]["games_completed"] += 1
        if won:
            new_state["stats"][f"{team}_wins"] += 1
            result = f"{symbol} {label} wins game {game_id}!"
            detail = f"@{actor} completed four in a row at {cell_name}."
        else:
            new_state["stats"]["draws"] += 1
            result = f"Game {game_id} is a draw."
            detail = "The board filled up without four in a row."
        new_state["last_result"] = f"{result} {detail}"
        new_state["history"] = (
            new_state["history"] + [f"🏁 {result} {detail}"]
        )[-12:]

        # Preserve stats/history/last result, then immediately deal a fresh board.
        new_state["game_id"] += 1
        new_state["turn"] = 0
        new_state["next_team"] = "bug"
        new_state["board"] = [None] * (BOARD_SIZE * BOARD_SIZE)
        new_state["last_player"] = None
        message = (
            f"{result} {detail}\n\n"
            f"A fresh board for game {new_state['game_id']} is ready on the profile. "
            "Thanks for playing Bug Hunt!"
        )
        return new_state, _outcome("accepted", message, changed=True)

    new_state["next_team"] = "fix" if team == "bug" else "bug"
    next_symbol = TEAMS[new_state["next_team"]]["symbol"]
    next_label = TEAMS[new_state["next_team"]]["label"]
    message = (
        f"Move accepted: @{actor} played {symbol} {label} at {cell_name}. "
        f"Next turn: {next_symbol} {next_label}. Thanks for playing Bug Hunt!"
    )
    return new_state, _outcome("accepted", message, changed=True)


def move_url(state: dict, row: int, col: int) -> str:
    title = (
        f"bug-hunt|move|g{state['game_id']}|t{state['turn']}|{coordinate(row, col)}"
    )
    body = (
        "Just press “Submit new issue” to make this Bug Hunt move. "
        "Please do not edit the title — it tells the game which square you picked."
    )
    return (
        f"{REPO_ISSUES_URL}?title={quote(title, safe='')}"
        f"&body={quote(body, safe='')}"
    )


def render_section(state: dict) -> str:
    validate_state(state)
    next_team = state["next_team"]
    next_symbol = TEAMS[next_team]["symbol"]
    next_label = TEAMS[next_team]["label"]
    stats = state["stats"]

    lines = [
        START_MARKER,
        "## 🎮 Bug Hunt",
        "",
        "A tiny community game, played right here on my profile. "
        "**🐛 Bug** and **✅ Fix** take turns claiming squares — "
        "first team to get **four in a row** horizontally, vertically or diagonally wins.",
        "",
        "**How to play:** click an empty square, then press **Submit new issue** without editing "
        "the pre-filled title. A GitHub Action will make the move, reply, and close the issue. "
        "The same player cannot move twice in a row in the same game.",
        "",
    ]
    if state.get("last_result"):
        lines.extend([f"> 🏁 **Last result:** {state['last_result']}", ""])
    lines.extend(
        [
            f"**Game {state['game_id']} · Move {state['turn'] + 1} · "
            f"Next turn: {next_symbol} {next_label}**",
            "",
            "| | A | B | C | D | E |",
            "|---|---|---|---|---|---|",
        ]
    )
    for row in range(BOARD_SIZE):
        cells = []
        for col in range(BOARD_SIZE):
            cell = state["board"][row * BOARD_SIZE + col]
            if cell is None:
                cells.append(f"[⬜]({move_url(state, row, col)})")
            else:
                cells.append(TEAMS[cell]["symbol"])
        lines.append(f"| **{row + 1}** | " + " | ".join(cells) + " |")

    lines.extend(
        [
            "",
            f"**Stats:** {stats['games_completed']} games completed · "
            f"🐛 {stats['bug_wins']} Bug wins · ✅ {stats['fix_wins']} Fix wins · "
            f"🤝 {stats['draws']} draws · {stats['total_moves']} total moves",
        ]
    )
    if state["history"]:
        lines.extend(["", "**Recent moves**", ""])
        lines.extend(f"- {entry}" for entry in reversed(state["history"][-8:]))
    lines.extend(["", END_MARKER])
    return "\n".join(lines)


def replace_section(readme: str, section: str) -> str:
    start = readme.find(START_MARKER)
    end = readme.find(END_MARKER)
    if start != -1 and end != -1 and start < end:
        end += len(END_MARKER)
        return readme[:start] + section + readme[end:]
    if start != -1 or end != -1:
        raise ValueError("Bug Hunt markers are incomplete; refusing to rewrite README")
    return readme.rstrip() + "\n\n---\n\n" + section + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--state", default="game/state.json")
    parser.add_argument("--readme", default="README.md")
    parser.add_argument("--comment-file", default="")
    parser.add_argument("--render-only", action="store_true")
    args = parser.parse_args(argv)

    state_path = Path(args.state)
    readme_path = Path(args.readme)
    state = json.loads(state_path.read_text(encoding="utf-8"))
    validate_state(state)

    if args.render_only:
        outcome = _outcome("rendered", "Bug Hunt section rendered.", changed=True)
        new_state = state
    else:
        title = os.environ.get("ISSUE_TITLE", "")
        actor = os.environ.get("ISSUE_ACTOR", "")
        new_state, outcome = process_move(state, title, actor)

    if outcome["changed"]:
        state_path.write_text(
            json.dumps(new_state, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
        readme = readme_path.read_text(encoding="utf-8")
        readme_path.write_text(
            replace_section(readme, render_section(new_state)), encoding="utf-8"
        )

    if args.comment_file:
        Path(args.comment_file).write_text(outcome["message"] + "\n", encoding="utf-8")

    github_output = os.environ.get("GITHUB_OUTPUT")
    if github_output:
        with open(github_output, "a", encoding="utf-8") as handle:
            handle.write(f"status={outcome['status']}\n")
            handle.write(f"changed={'true' if outcome['changed'] else 'false'}\n")

    print(outcome["status"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
