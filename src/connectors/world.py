"""One isolated two-agent episode. Only JSON data crosses the replay boundary."""

from random import Random
from time import monotonic

DIRECTIONS = {"north": (0, -1), "east": (1, 0), "south": (0, 1), "west": (-1, 0)}
BASE = (5, 5)
START = ((4, 5), (6, 5))
RESOURCES = (*START, (5, 4))
SIZE = 12


def _action(value):
    if not isinstance(value, dict):
        raise ValueError("Expected action object")
    if value.get("type") == "move" and value.keys() == {"type", "direction"}:
        if isinstance(value["direction"], str) and value["direction"] in DIRECTIONS:
            return value.copy()
    if value.keys() == {"type"} and value["type"] in ("collect", "place", "wait"):
        return value.copy()
    raise ValueError("Unknown action or extra parameters")


class Episode:
    def __init__(self, seed: int, limit: int = 100):
        if type(seed) is not int or not 0 <= seed < 2**32:
            raise ValueError("Seed must be an unsigned 32-bit integer")
        if type(limit) is not int or not 1 <= limit <= 100:
            raise ValueError("Use 1 to 100 turns")
        self.seed, self.limit = seed, limit
        self.positions = list(START)
        self.inventory = [0, 0]
        self.resources = set(RESOURCES)
        # Keep the delivery route open for every seed.
        free = [(x, y) for x in range(SIZE) for y in range(SIZE)
                if (x, y) not in (*RESOURCES, BASE)]
        self.walls = set(Random(seed).sample(free, 18))
        self.delivered = 0
        self.log = []
        self.status = "running"

    def _cell(self, point):
        if not all(0 <= n < SIZE for n in point):
            return "boundary"
        if point in self.positions:
            return "occupied"
        if point in self.walls:
            return "obstacle"
        if point in self.resources:
            return "resource"
        return "base" if point == BASE else "empty"

    def observe(self):
        agent = len(self.log) % 2
        x, y = self.positions[agent]
        return dict(turn=len(self.log), agent=agent + 1, position=[x, y], inventory=self.inventory[agent],
                    resource=(x, y) in self.resources, base=(x, y) == BASE,
                    delivered=self.delivered, remaining=self.limit - len(self.log),
                    neighbors={key: self._cell((x + dx, y + dy))
                               for key, (dx, dy) in DIRECTIONS.items()})

    def step(self, action):
        if self.status != "running":
            raise ValueError("Episode already stopped")
        action = _action(action)
        agent = len(self.log) % 2
        point = self.positions[agent]
        reason = "ok"
        match action["type"]:
            case "move":
                dx, dy = DIRECTIONS[action["direction"]]
                target = point[0] + dx, point[1] + dy
                cell = self._cell(target)
                if cell in ("occupied", "obstacle", "boundary"):
                    reason = cell
                else:
                    self.positions[agent] = target
            case "collect":
                if point in self.resources:
                    self.resources.remove(point)
                    self.inventory[agent] += 1
                else:
                    reason = "no_resource"
            case "place":
                if point != BASE:
                    reason = "not_at_base"
                elif not self.inventory[agent]:
                    reason = "empty_inventory"
                else:
                    self.inventory[agent] -= 1
                    self.delivered += 1
        self.log.append(dict(agent=agent + 1, action=action, reason=reason,
                             position=list(self.positions[agent]), inventory=self.inventory[agent],
                             delivered=self.delivered))
        if self.delivered == 3:
            self.status = "goal"
        elif len(self.log) == self.limit:
            self.status = "limit"

    def snapshot(self):
        return dict(seed=self.seed, rules=dict(version=1, size=SIZE, goal=3, limit=self.limit,
                                              order=[1, 2], base=list(BASE)),
                    initial=dict(positions=list(map(list, START)), resources=list(map(list, RESOURCES)),
                                 obstacles=list(map(list, sorted(self.walls)))),
                    actions=[{**entry, "position": entry["position"].copy(),
                              "action": entry["action"].copy()} for entry in self.log],
                    result=dict(status=self.status, turns=len(self.log), delivered=self.delivered,
                                positions=list(map(list, self.positions)), inventory=self.inventory.copy(),
                                resources=list(map(list, sorted(self.resources)))))


def play(seed, limit, decide, deadline):
    """decide(observation, monotonic_deadline) must respect the same deadline."""
    episode = Episode(seed, limit)
    while episode.status == "running":
        if monotonic() >= deadline:
            episode.status = "timeout"
            break
        try:
            action = decide(episode.observe(), deadline)
        except TimeoutError:
            episode.status = "timeout"
            break
        if monotonic() >= deadline:
            episode.status = "timeout"
            break
        episode.step(action)
    return episode.snapshot()


def replay(record):
    """Recompute every effect without calling the original decision maker."""
    episode = Episode(record["seed"], record["rules"]["limit"])
    for entry in record["actions"]:
        episode.step(entry["action"])
    if episode.status == "running" and record["result"]["status"] == "timeout":
        episode.status = "timeout"
    actual = episode.snapshot()
    if actual != record:
        raise ValueError("Replay mismatch")
    return actual


def demo_agent(observation, deadline):
    """Deterministic local example including one occupied-cell conflict."""
    # The second agent tries to enter the base before the first has left.
    plans = (("collect", "east", "place", "north", "collect", "wait", "south", "place"),
             ("collect", "west", "wait", "west", "place", "east"))
    index = observation["agent"] - 1
    # Position and inventory alone are ambiguous after a conflict.
    turn = observation["turn"] // 2
    command = plans[index][turn] if turn < len(plans[index]) else "wait"
    if command in DIRECTIONS:
        return dict(type="move", direction=command)
    return dict(type=command)
