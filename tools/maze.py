"""Find shortest paths through the mazes in the Adventure database."""

import argparse
import re
import sys
from collections import deque
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

DEFAULT_DATABASE = (Path(__file__).resolve().parent.parent
                    / "adventure_pdp11_patched" / "advent.txt")

# Motion verb numbers from section 4 of the database, in search order.
DIRECTIONS = {
    45: "N", 47: "NE", 43: "E", 48: "SE", 46: "S",
    49: "SW", 44: "W", 50: "NW", 29: "U", 30: "D",
}


@dataclass
class Database:
    descriptions: dict  # room -> long description
    travel: dict        # room -> [(encoded destination, [verbs])]
    objects: dict       # object -> initial room


def parse_database(path):
    descriptions, travel, objects = {}, {}, {}
    section = None
    for line in Path(path).read_text(encoding="latin-1").splitlines():
        fields = line.split(",")
        key = fields[0].strip()
        if section is None:
            if key.isdigit():
                section = int(key)
                if section == 0:
                    break
        elif key == "-1":
            section = None
        elif section == 1:
            room, text = line.split(",", 1)
            descriptions.setdefault(int(room), []).append(text.strip())
        elif section == 3:
            travel.setdefault(int(key), []).append(
                (int(fields[1]), [int(verb) for verb in fields[2:] if verb.strip()]))
        elif section == 7:
            objects[int(key)] = int(fields[1])
    return Database(
        {room: " ".join(lines) for room, lines in descriptions.items()},
        travel, objects)


def room_exits(database, room):
    """Return {direction: room} for the exits that always work for the player."""
    first_match = {}
    for destination, verbs in database.travel.get(room, []):
        for verb in verbs:
            first_match.setdefault(verb, destination)
    exits = {}
    for verb, name in DIRECTIONS.items():
        if verb not in first_match:
            continue
        condition, target = divmod(first_match[verb], 1000)
        # Condition 100 only restricts dwarves. Targets above 300 are special
        # code or messages rather than rooms.
        if condition in (0, 100) and target <= 300:
            exits[name] = target
    return exits


DIRECTION_WORDS = {
    **{name: name for name in DIRECTIONS.values()},
    "NORTH": "N", "NORTHEAST": "NE", "EAST": "E", "SOUTHEAST": "SE",
    "SOUTH": "S", "SOUTHWEST": "SW", "WEST": "W", "NORTHWEST": "NW",
    "UP": "U", "DOWN": "D",
}


@dataclass(frozen=True)
class Maze:
    entrance: int
    goal: Callable[[Database], int]
    is_member: Callable[[Database, int], bool]
    extra_ends: tuple = ()


def has_all_exits(database, room):
    return len(room_exits(database, room)) == len(DIRECTIONS)


# West end of the hall of mists, brink of the pit, and the dead end that
# advent.bas hardcodes as the location of the pirate's chest.
HALL_OF_MISTS, PIT_BRINK, PIRATE_CHEST = 41, 57, 114


def is_alike_room(database, room):
    description = database.descriptions[room]
    # Two parts of the maze are only connected through the brink of the pit.
    # Dead ends count only when reached from another member.
    return ("all alike" in description or description == "Dead end"
            or room == PIT_BRINK)


MAZES = {
    # South of the west end of the long hall; object 38 is the vending machine.
    "different": Maze(entrance=61, goal=lambda database: database.objects[38],
                      is_member=has_all_exits),
    "alike": Maze(entrance=HALL_OF_MISTS, goal=lambda database: PIRATE_CHEST,
                  is_member=is_alike_room, extra_ends=(PIT_BRINK,)),
}


class MazeSolver:
    def __init__(self, database, maze):
        self.database = database
        self.entrance = maze.entrance
        self.goal = maze.goal(database)
        self.ends = (self.entrance, self.goal, *maze.extra_ends)

        members = set()
        queue = deque([maze.entrance])
        while queue:
            for target in room_exits(database, queue.popleft()).values():
                if target not in members and maze.is_member(database, target):
                    members.add(target)
                    queue.append(target)
        self.rooms = sorted(members)
        self.area = members | {self.entrance, self.goal}

    def shortest_path(self, start, end):
        """Return [(direction, room), ...] from start to end, or None."""
        paths = {start: []}
        queue = deque([start])
        while queue:
            room = queue.popleft()
            if room == end:
                return paths[room]
            for direction, target in room_exits(self.database, room).items():
                if target in self.area and target not in paths:
                    paths[target] = paths[room] + [(direction, target)]
                    queue.append(target)
        return None

    def find_rooms(self, query):
        """Match a room number, full description, or description fragment."""
        rooms = sorted(self.area)
        if query.strip().isdigit():
            return [room for room in rooms if room == int(query)]
        wanted = normalize(query)
        if not wanted:
            return []
        text = {room: normalize(self.database.descriptions[room])
                for room in rooms}
        exact = [room for room in rooms if text[room] == wanted]
        return exact or [room for room in rooms
                         if f" {wanted} " in f" {text[room]} "]

    def follow(self, moves):
        """Return the room reached by making moves from the entrance."""
        room = self.entrance
        for number, move in enumerate(moves, 1):
            # A direction without an exit leaves the player where they are.
            room = room_exits(self.database, room).get(move, room)
            if room not in self.area:
                raise ValueError(f"Move {number} ({move}) leaves the maze.")
        return room

    def label(self, room):
        return f"{self.database.descriptions[room]} (room {room})"


def normalize(text):
    return " ".join(re.findall(r"[a-z0-9]+", text.lower()))


def parse_moves(text):
    """Return the directions in text, or None if it is not a list of moves."""
    words = [word for word in re.split(r"[\s,]+", text.upper()) if word]
    if words and all(word in DIRECTION_WORDS for word in words):
        return [DIRECTION_WORDS[word] for word in words]
    return None


def format_path(solver, start, end):
    lines = [f"From: {solver.label(start)}", f"To:   {solver.label(end)}"]
    path = solver.shortest_path(start, end)
    if path is None:
        lines.append("No path.")
    elif not path:
        lines.append("Already there.")
    else:
        lines.append(f"Moves ({len(path)}): {', '.join(d for d, _ in path)}")
        lines.extend(f"  {number}. {direction:<2} -> {solver.label(room)}"
                     for number, (direction, room) in enumerate(path, 1))
    return "\n".join(lines)


def format_map(solver):
    blocks = []
    for room in solver.rooms:
        lines = [solver.label(room)]
        lines.extend(
            f"  {direction:<2} -> {solver.label(target)}"
            for direction, target in room_exits(solver.database, room).items())
        blocks.append("\n".join(lines))
    return "\n\n".join(blocks)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "room", nargs="*",
        help="room number, description (or unique part of one), or the moves "
             "made since leaving the entrance; shows the way from there to "
             "the maze's destinations")
    parser.add_argument("--map", action="store_true",
                        help="list every maze room and its exits")
    parser.add_argument("--maze", choices=MAZES, default="different")
    parser.add_argument("--database", type=Path, default=DEFAULT_DATABASE)
    args = parser.parse_args(argv)
    if args.map and args.room:
        parser.error("--map cannot be combined with a room")

    solver = MazeSolver(parse_database(args.database), MAZES[args.maze])
    if args.map:
        print(format_map(solver))
    elif not args.room:
        print("\n\n".join(format_path(solver, solver.entrance, end)
                          for end in solver.ends if end != solver.entrance))
    else:
        query = " ".join(args.room)
        moves = parse_moves(query)
        if moves:
            try:
                start = solver.follow(moves)
            except ValueError as error:
                print(error, file=sys.stderr)
                return 1
            print(f"After {', '.join(moves)} you are in: {solver.label(start)}")
            print()
        else:
            matches = solver.find_rooms(query)
            if len(matches) != 1:
                problem = "Ambiguous room" if matches else "No such maze room"
                print(f"{problem}: {query!r}. Candidates:", file=sys.stderr)
                for room in matches or sorted(solver.area):
                    print(f"  {solver.label(room)}", file=sys.stderr)
                if len(matches) > 1:
                    print("Use a room number, or the moves made since "
                          "entering the maze.", file=sys.stderr)
                return 1
            start = matches[0]
        print("\n\n".join(format_path(solver, start, end)
                          for end in solver.ends))
    return 0


if __name__ == "__main__":
    sys.exit(main())
