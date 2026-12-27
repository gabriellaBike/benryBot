import asyncio
import time
from collections import defaultdict, deque

MESSAGES = 8
SECONDS = 10
WAITING_PER_PERSON = 5
WAITING_TOTAL = 30

PLAYER_MESSAGES = 5
PLAYER_SECONDS = 5


class ChatQueue:
    def __init__(self):
        self.waiting = deque()
        self.sent = deque(maxlen=MESSAGES)
        self.added = asyncio.Event()

    def add(self, person, item):
        theirs = sum(1 for who, _ in self.waiting if who == person)
        if theirs >= WAITING_PER_PERSON or len(self.waiting) >= WAITING_TOTAL:
            return False
        self.waiting.append((person, item))
        self.added.set()
        return True

    async def next(self):
        while not self.waiting:
            self.added.clear()
            await self.added.wait()
        if len(self.sent) == MESSAGES:
            await asyncio.sleep(max(0, self.sent[0] + SECONDS - time.monotonic()))
        self.sent.append(time.monotonic())
        return self.waiting.popleft()[1]


class PlayerLimit:
    def __init__(self):
        self.recent = defaultdict(lambda: deque(maxlen=PLAYER_MESSAGES))

    def allow(self, name):
        times = self.recent[name]
        now = time.monotonic()
        if len(times) == PLAYER_MESSAGES and now - times[0] < PLAYER_SECONDS:
            return False
        times.append(now)
        return True
