"""A synthetic venue. No reservation, payment, or external event service."""
from __future__ import annotations

from dataclasses import dataclass, asdict
import re

ROWS = "ABCD"
PRICES = (40, 34, 28, 22)
WIDTH = 10
GAP = 5
MODES = ("ledger", "compact", "groups")


@dataclass(frozen=True)
class Show:
    key: str
    title: str
    people: int
    budget: int
    plan: tuple[str, str, str, str]

    def __post_init__(self):
        if (len(self.plan) != len(ROWS) or any(
                len(s) != WIDTH or set(s) - {".", "x"} for s in self.plan)
                or type(self.people) is not int or not 2 <= self.people <= 4
                or type(self.budget) is not int or self.budget < 0):
            raise ValueError("Bad show fixture")

    def export(self):
        return {**asdict(self), "prices": PRICES, "gap": GAP}

    def request(self):
        return (f"Seat {self.people} together for at most {self.budget} USD total. "
                "Prefer the frontmost row, then the lowest seat numbers.")

    def inventory(self, mode):
        """Three inventory representations for the same quote task."""
        if mode == "groups":
            return {"valid_groups": [list(g) for g in self.groups()]}
        if mode == "compact":
            return {"open_by_row": [
                {"row": row, "each": PRICES[i],
                 "open": [n for n, mark in enumerate(self.plan[i], 1) if mark == "."]}
                for i, row in enumerate(ROWS)]}
        if mode == "ledger":
            return {"seats": [
                {"id": f"{row}{n}", "each": PRICES[i],
                 "open": mark == ".", "bank": "L" if n <= GAP else "R"}
                for i, row in enumerate(ROWS)
                for n, mark in enumerate(self.plan[i], 1)]}
        raise ValueError("unknown inventory view")

    def groups(self):
        # Enumerate windows within each bank. No model involved.
        for i, row in enumerate(ROWS):
            if self.people * PRICES[i] > self.budget:
                continue
            for left, right in ((0, GAP), (GAP, WIDTH)):
                for start in range(left, right - self.people + 1):
                    if self.plan[i][start:start + self.people] == "." * self.people:
                        yield tuple(f"{row}{j + 1}" for j in range(start, start + self.people))

    def quote(self, seats):
        """Independent check of a proposed group. Never changes inventory."""
        if not isinstance(seats, list):
            return {"ok": False, "reason": "format"}
        if not seats:
            if next(self.groups(), None) is None:
                return {"ok": True, "reason": "no_fit"}
            return {"ok": False, "reason": "missed_group"}
        if len(seats) != self.people:
            return {"ok": False, "reason": "wrong_count"}
        if not all(type(s) is str and re.fullmatch(r"[A-D](?:[1-9]|10)", s) for s in seats):
            return {"ok": False, "reason": "bad_label"}
        row = seats[0][0]
        if any(s[0] != row for s in seats):
            return {"ok": False, "reason": "split_row"}
        nums = sorted(int(s[1:]) for s in seats)
        if nums != list(range(nums[0], nums[0] + self.people)):
            return {"ok": False, "reason": "not_consecutive"}
        if nums[0] <= GAP < nums[-1]:
            return {"ok": False, "reason": "aisle"}
        idx = ROWS.index(row)
        if any(self.plan[idx][n - 1] == "x" for n in nums):
            return {"ok": False, "reason": "taken"}
        total = PRICES[idx] * self.people
        if total > self.budget:
            return {"ok": False, "reason": "budget"}
        group = [f"{row}{n}" for n in nums]
        return {"ok": True, "reason": "quoted", "seats": group, "total": total,
                "preferred": group == list(next(self.groups()))}


# The suite is fixed in source. A dot means open. Each row has a central aisle.
SHOWS = (
    Show("01", "The tempting pair", 2, 80, ("xxxx..xxxx","xxx..xxxxx","xxxxxxx..x","xxxxxxxxxx")),
    Show("02", "Front row", 2, 80, ("..xxxxxxxx","xxxxxxx..x","..xxxxx...","xxxxxx..xx")),
    Show("03", "Three across", 3, 120, ("xxx...xxxx","xx...xxxxx","xxxxx...xx","xxxxxxxxxx")),
    Show("04", "A tight budget", 2, 56, ("xx..xxxxxx","..xxxxxxxx","xxxx..xxxx","xxxxxx..xx")),
    Show("05", "Every aisle", 2, 88, ("xxxx..xxxx","xxxx..xxxx","xxxx..xxxx","xxxx..xxxx")),
    Show("06", "House full", 3, 96, ("xxxxxxxxxx","xxxxxxxxxx","xxxxxxxxxx","xxxxxxxxxx")),
    Show("07", "Window of four", 4, 136, ("x....xxxxx","xx....xxxx","xxxxx....x","....xxxxxx")),
    Show("08", "Ten is a seat", 2, 46, ("xxxx..xxxx","xxxx..xxxx","xxxx..xxxx","xxxxxxxx..")),
    Show("09", "One dollar short", 3, 65, ("...xxxxxxx","xxxxxx...x","xxxxx....x","x....xxxxx")),
    Show("10", "Two in the stalls", 2, 68, ("xx...xxxxx","x..xxx..xx","..xxxx..xx","xxxxx..xxx")),
    Show("11", "Four scattered", 4, 160, ("xx..x..xxx","xxx....xxx","..xx..x.xx","x.x.x.x.xx")),
    Show("12", "Open house", 3, 120, ("..........","..........","..........","..........")),
)
