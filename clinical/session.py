"""Remembers what one researcher has been told, so safe answers cannot be combined into an unsafe one.

Example: 70 and 66 are both allowed counts. If the 66 people are part of the 70,
subtracting them reveals a group of 4. So whichever answer comes second is refused."""
from .query import MINIMUM, Answer

LINKED = f"Refused: together with an earlier answer, this would reveal a group of fewer than {MINIMUM} patients."


def _gap(a, b):
    """The people left over when one group sits inside the other. Empty if neither does, or if equal."""
    if a < b:
        return b - a
    return a - b if b < a else frozenset()


class ResearchSession:
    def __init__(self, data):
        self.data = data
        self._answered = set()   # groups whose count was given
        self._known = set()      # those groups, and the groups found by subtracting or adding two of them

    @property
    def answers_given(self):
        return len(self._answered)

    def count_patients(self, **filters):
        """Same filters as ClinicalData.count_patients."""
        group = self.data.matching(**filters)
        answer = self.data.protect(len(group))
        if answer.refused:
            return answer

        # Everything this answer would let someone work out by one subtraction or one addition
        new = {group} | {_gap(group, earlier) for earlier in self._answered}
        new |= {group | earlier for earlier in self._answered if not group & earlier}  # women + men = everyone
        new.discard(frozenset())
        if any(len(g) < MINIMUM for g in new) or \
                any(0 < len(_gap(g, known)) < MINIMUM for g in new for known in self._known):
            return Answer(None, LINKED)
        self._answered.add(group)
        self._known |= new
        return answer
