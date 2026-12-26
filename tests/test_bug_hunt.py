import copy
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "game"))

import bug_hunt


def board_with(team, cells):
    board = [None] * 25
    for row, col in cells:
        board[row * 5 + col] = team
    return board


class BugHuntTests(unittest.TestCase):
    def test_win_detection_all_directions(self):
        cases = [
            [(0, 0), (0, 1), (0, 2), (0, 3)],  # horizontal
            [(0, 0), (1, 0), (2, 0), (3, 0)],  # vertical
            [(0, 0), (1, 1), (2, 2), (3, 3)],  # diagonal down
            [(3, 0), (2, 1), (1, 2), (0, 3)],  # diagonal up
        ]
        for cells in cases:
            with self.subTest(cells=cells):
                self.assertTrue(bug_hunt.has_win(board_with("bug", cells), "bug"))
                self.assertFalse(bug_hunt.has_win(board_with("bug", cells), "fix"))

    def test_accepted_move_alternates_team(self):
        state, outcome = bug_hunt.process_move(
            bug_hunt.initial_state(), "bug-hunt|move|g1|t0|3C", "alice"
        )
        self.assertEqual(outcome["status"], "accepted")
        self.assertEqual(state["board"][12], "bug")
        self.assertEqual(state["next_team"], "fix")
        self.assertEqual(state["stats"]["total_moves"], 1)

    def test_occupied_cell_rejected_without_change(self):
        state, _ = bug_hunt.process_move(
            bug_hunt.initial_state(), "bug-hunt|move|g1|t0|3C", "alice"
        )
        before = copy.deepcopy(state)
        state, outcome = bug_hunt.process_move(
            state, "bug-hunt|move|g1|t1|3C", "bob"
        )
        self.assertEqual(outcome["status"], "rejected")
        self.assertEqual(state, before)

    def test_wrong_or_stale_game_and_turn_rejected(self):
        state = bug_hunt.initial_state()
        for title in ("bug-hunt|move|g2|t0|1A", "bug-hunt|move|g1|t1|1A"):
            with self.subTest(title=title):
                new_state, outcome = bug_hunt.process_move(state, title, "alice")
                self.assertEqual(outcome["status"], "rejected")
                self.assertEqual(new_state, state)

    def test_same_player_cannot_move_twice_in_a_row(self):
        state, _ = bug_hunt.process_move(
            bug_hunt.initial_state(), "bug-hunt|move|g1|t0|1A", "Alice"
        )
        before = copy.deepcopy(state)
        state, outcome = bug_hunt.process_move(
            state, "bug-hunt|move|g1|t1|1B", "alice"
        )
        self.assertEqual(outcome["status"], "rejected")
        self.assertEqual(state, before)

    def test_invalid_title_rejected_and_unrelated_issue_ignored(self):
        state = bug_hunt.initial_state()
        for title in (
            "bug-hunt|move|g1|t0|9Z",
            "bug-hunt|move|g1|t0|1A; rm -rf /",
            "bug-hunt move please",
        ):
            with self.subTest(title=title):
                new_state, outcome = bug_hunt.process_move(state, title, "alice")
                self.assertEqual(outcome["status"], "rejected")
                self.assertEqual(new_state, state)
        _, outcome = bug_hunt.process_move(state, "Hello there", "alice")
        self.assertEqual(outcome["status"], "ignore")

    def test_win_updates_stats_and_resets_board(self):
        state = bug_hunt.initial_state()
        state["board"] = board_with("bug", [(0, 0), (0, 1), (0, 2)])
        state["board"][5] = "fix"
        state["board"][6] = "fix"
        state["board"][7] = "fix"
        state["turn"] = 6
        state["next_team"] = "bug"
        state["last_player"] = "bob"
        state["stats"]["total_moves"] = 6

        state, outcome = bug_hunt.process_move(
            state, "bug-hunt|move|g1|t6|1D", "alice"
        )
        self.assertEqual(outcome["status"], "accepted")
        self.assertIn("Bug wins game 1", outcome["message"])
        self.assertEqual(state["game_id"], 2)
        self.assertEqual(state["turn"], 0)
        self.assertEqual(state["board"], [None] * 25)
        self.assertIsNone(state["last_player"])
        self.assertEqual(state["stats"]["games_completed"], 1)
        self.assertEqual(state["stats"]["bug_wins"], 1)
        self.assertEqual(state["stats"]["total_moves"], 7)
        self.assertIn("Bug wins game 1", state["last_result"])

    def test_draw_updates_stats_and_resets_board(self):
        # A full pattern with no four-in-a-row for either team; one Bug cell
        # is left empty for the final move.
        rows = [
            "bbffb",
            "ffbbf",
            "bbffb",
            "ffbbf",
            "bbffb",
        ]
        state = bug_hunt.initial_state()
        state["board"] = [
            "bug" if char == "b" else "fix" for row in rows for char in row
        ]
        self.assertFalse(bug_hunt.has_win(state["board"], "bug"))
        self.assertFalse(bug_hunt.has_win(state["board"], "fix"))
        state["board"][0] = None
        state["turn"] = 24
        state["next_team"] = "bug"
        state["last_player"] = "bob"
        state["stats"]["total_moves"] = 24

        state, outcome = bug_hunt.process_move(
            state, "bug-hunt|move|g1|t24|1A", "alice"
        )
        self.assertEqual(outcome["status"], "accepted")
        self.assertIn("draw", outcome["message"])
        self.assertEqual(state["game_id"], 2)
        self.assertEqual(state["board"], [None] * 25)
        self.assertEqual(state["stats"]["draws"], 1)
        self.assertEqual(state["stats"]["games_completed"], 1)

    def test_render_and_replace_only_marked_section(self):
        section = bug_hunt.render_section(bug_hunt.initial_state())
        self.assertIn("bug-hunt%7Cmove%7Cg1%7Ct0%7C1A", section)
        self.assertEqual(section.count("issues/new?title="), 25)
        readme = "# Profile\n\nProfessional content.\n"
        updated = bug_hunt.replace_section(readme, section)
        self.assertIn("Professional content.", updated)
        replaced = bug_hunt.replace_section(updated, section)
        self.assertEqual(replaced.count(bug_hunt.START_MARKER), 1)
        self.assertEqual(replaced.count(bug_hunt.END_MARKER), 1)


if __name__ == "__main__":
    unittest.main()
