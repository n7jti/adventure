import contextlib
import io
import unittest

from tools import maze


class DifferentMazeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.database = maze.parse_database(maze.DEFAULT_DATABASE)
        cls.solver = maze.MazeSolver(cls.database, maze.MAZES["different"])

    def walk(self, start, path):
        room = start
        for direction, expected in path:
            room = maze.room_exits(self.database, room)[direction]
            self.assertEqual(room, expected)
        return room

    def test_finds_maze_rooms_and_ends(self):
        self.assertEqual(self.solver.rooms, [107, 112, *range(131, 140)])
        self.assertEqual((self.solver.entrance, self.solver.goal), (61, 140))

    def test_shortest_path_to_vending_machine(self):
        path = self.solver.shortest_path(61, 140)
        self.assertEqual(len(path), 4)
        self.assertEqual(self.walk(61, path), 140)

    def test_every_room_reaches_both_ends(self):
        for start in self.solver.rooms:
            for end in (61, 140):
                with self.subTest(start=start, end=end):
                    path = self.solver.shortest_path(start, end)
                    self.assertEqual(self.walk(start, path), end)

    def test_room_lookup(self):
        find = self.solver.find_rooms
        self.assertEqual(
            find("You are in a maze of little  TWISTY passages all different"),
            [139])
        self.assertEqual(find("twisting maze of little"), [133])
        self.assertEqual(find("136"), [136])
        self.assertGreater(len(find("all different")), 1)
        self.assertEqual(find("pirate"), [])

    def test_cli_rejects_ambiguous_room(self):
        errors = io.StringIO()
        with contextlib.redirect_stderr(errors):
            self.assertEqual(maze.main(["all different"]), 1)
        self.assertIn("Ambiguous room", errors.getvalue())


class AlikeMazeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.database = maze.parse_database(maze.DEFAULT_DATABASE)
        cls.solver = maze.MazeSolver(cls.database, maze.MAZES["alike"])

    def test_finds_maze_rooms_and_dead_ends(self):
        self.assertEqual(self.solver.rooms, [
            *range(42, 59), *range(80, 88), 114])

    def test_every_room_reaches_all_destinations(self):
        self.assertEqual(self.solver.ends, (41, 114, 57))
        for start in self.solver.area:
            for end in self.solver.ends:
                with self.subTest(start=start, end=end):
                    room = start
                    for move, expected in self.solver.shortest_path(start, end):
                        room = maze.room_exits(self.database, room)[move]
                        self.assertEqual(room, expected)
                    self.assertEqual(room, end)

    def test_follows_moves(self):
        path = self.solver.shortest_path(41, 114)
        self.assertEqual(self.solver.follow([move for move, _ in path]), 114)
        self.assertEqual(maze.parse_moves("south, up NE"), ["S", "U", "NE"])
        self.assertIsNone(maze.parse_moves("dead end"))
        # Room 42 has no NE exit, and its north exit returns to itself.
        self.assertEqual(self.solver.follow(["S", "NE", "N"]), 42)
        # Up returns to the hall of mists; north from there leaves the maze.
        with self.assertRaisesRegex(ValueError, "Move 3"):
            self.solver.follow(["S", "U", "N"])

    def test_default_run_shows_chest_and_brink(self):
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            self.assertEqual(maze.main(["--maze", "alike"]), 0)
        text = output.getvalue()
        self.assertEqual(text.count("From: "), 2)
        self.assertIn("To:   Dead end (room 114)", text)
        self.assertIn("(room 57)\nMoves (7):", text)

    def test_cli_accepts_separate_moves(self):
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            self.assertEqual(maze.main(["--maze", "alike", "s", "e"]), 0)
        self.assertIn("you are in: You are in a maze of twisty little "
                      "passages, all alike. (room 43)", output.getvalue())


if __name__ == "__main__":
    unittest.main()
