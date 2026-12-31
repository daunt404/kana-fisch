# kana macro, made by kana (daunt404): https://github.com/daunt404/kana-fisch
# Copyright 2026 kana (daunt404). GNU GPL version 3 with the credit terms in NOTICE, no warranty. See LICENSE.
# If you share this or a changed version, keep this notice, credit kana and share your code under the same license.
"""State transitions are driven by a monotonic clock, independent of GUI refresh."""
from dataclasses import dataclass

from tracker import Controller

# Seconds. Longer than any reel stays covered, so a missed ending can't stall fishing.
HIDDEN_REEL_LIMIT = 40
METER_LIMIT = 5


@dataclass(frozen=True)
class Settings:
    cast: bool = True
    shake: bool = True
    cast_ms: int = 650
    brake_ms: int = 100
    wait_s: int = 40
    reset_ms: int = 2200
    auto_equip: bool = True
    soul_judgement: bool = True
    parry: bool = True
    falling_notes: bool = True
    dodge: bool = True
    counterattack: bool = True
    lullaby: bool = True
    shake_method: str = 'Mouse'
    enter_ms: int = 50
    enter_count: int = 1
    # Between seeing the inventory's Confirm and pressing it, when appraising.
    confirm_ms: int = 300
    # How much later the right click comes, or earlier below zero.
    soul_ms: int = 0
    parry_ms: int = 0
    counter_ms: int = 0
    lullaby_ms: int = 0
    special_key: str = 'Right click'


class Fishing:
    def __init__(self, settings, now):
        self.settings = settings
        self.controller = Controller(settings.brake_ms)
        self.mode = 'Ready' if settings.cast else 'Watching'
        self.until = now + .45
        self.last_seen = None
        self.last_reel_evidence = None
        self.meter_since = None
        self.pending = None
        self.reels = 0
        self.notice_active = False
        self.clear_since = None

    @property
    def can_track(self):
        return self.mode in ('Ready','Waiting','Watching','Finding bar','Reeling')

    def end_reel(self, now):
        if self.last_seen is not None:
            self.reels += 1
        old = self.controller
        self.controller = Controller(self.settings.brake_ms)
        # How late this PC acts on clicks stays the same.
        self.controller.late,self.controller.timed,self.controller.guesses = old.late,old.timed,old.guesses
        self.last_seen = self.pending = None
        self.last_reel_evidence = None
        self.mode = 'Resetting'
        self.until = now + self.settings.reset_ms/1000

    def step(self, now, reading, caught=False, rod_status=None, reel_present=False, notes=(), seen=None, avoid=(),
             chances=None):
        if caught:
            # The message can outlive the recast and overlap the next reel.
            # Only its first appearance ends a reel. Bridge brief text flicker.
            fresh = not self.notice_active
            self.notice_active = True
            self.clear_since = None
            if fresh and self.last_seen is not None:
                self.end_reel(now)
                self.mode = 'Caught'
                return False
        elif self.notice_active:
            if self.clear_since is None:
                self.clear_since = now
            elif now-self.clear_since >= .15:
                self.notice_active = False
        if not self.can_track:
            reading = None
        if reading and reading.estimated and self.last_seen is None:
            reading = None
        if reading:
            # Require a second consistent observation before treating scenery as a reel.
            if self.last_seen is None:
                old = self.pending
                self.pending = reading
                if not old or not reading.consistent_with(old):
                    return False
            self.mode = 'Reeling'
            if not reading.estimated:
                self.last_seen = self.last_reel_evidence = now
            if chances is not None:
                return self.controller.step_on_marks(reading, now, chances, seen)
            return self.controller.step(reading, now, notes, seen, avoid)
        self.pending = None
        if rod_status and self.last_seen is None and self.mode != 'Casting':
            if rod_status == 'Equipping rod':
                if self.mode == 'Waiting':
                    self.mode = 'Ready'
                    self.until = now
                self.until = max(self.until,now+.25)
            return False
        if self.last_seen is not None:
            if reel_present is not False and now-self.last_seen < HIDDEN_REEL_LIMIT:
                # None means the UI is obscured and the hotbar has not
                # returned. Hold no input until a live reading comes back.
                self.last_reel_evidence = now
            if now-self.last_reel_evidence < .85:
                self.mode = 'Finding bar'
                return self.controller.release(now)
            self.end_reel(now)
        if reel_present is not True or self.mode not in ('Ready','Waiting'):
            self.meter_since = None
        else:
            # Give the bar time to appear, but never let scenery that looks
            # like a progress meter stop the casting altogether.
            if self.meter_since is None:
                self.meter_since = now
            if now-self.meter_since<METER_LIMIT:
                self.until = max(self.until,now+.85)
        if self.mode == 'Casting' and now >= self.until:
            self.mode = 'Waiting'
            self.until = now + self.settings.wait_s
        elif self.mode == 'Waiting' and now >= self.until:
            self.mode = 'Resetting'
            self.until = now + self.settings.reset_ms/1000
        elif self.mode in ('Ready', 'Resetting', 'Caught') and now >= self.until:
            if not self.settings.cast:
                self.mode = 'Watching'
                return False
            self.mode = 'Casting'
            self.until = now + self.settings.cast_ms/1000
        return self.mode == 'Casting'
