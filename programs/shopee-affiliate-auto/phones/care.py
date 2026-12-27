"""What a run leaves on a phone, and putting it right later: our own clips, and the settings a run changed.

One small book per phone, ``phone-care/phone-<serial>.json`` in the data folder, written before each change
so that a cable pulled out half way still leaves a note of what is there:

* ``clips``: ``{name: {"at", "state"}}``. How long each is kept, by state:
    pushed   the run ended with nothing sent: removed at once
    sent     30 minutes, because the app may still be uploading from the file after its screen closed
    draft / unclear   7 days, because the app may still need the file
    A clip a draft (or an unclear send) may still need keeps its 7 days when the same task is sent again.
* ``settings`` and ``keyboard``: what the phone had before a run changed it (screen awake, animations, the
  keyboard in use). Put back when the run ends; when the phone was gone by then, the next time it is here.
  A note is only crossed out once the phone took the value. Without it the next run would take the changed
  values for the person's own.

``tidy`` also finds our clips no book knows (an older version, another computer) once a day, a week old or
more. Only files with this program's exact name shape in the push folder are ever removed.

Whoever calls ``tidy`` or ``mend`` holds the phone's lane, so there is one writer per book.
"""
from pathlib import Path
import re
import time

from . import ime, journal, media
from .locks import lane_file

KEEP = dict(pushed=0, sent=30 * 60, draft=7 * 86400, unclear=7 * 86400)
LOOK_EVERY = 86400          # for clips no book knows
_VALUE = re.compile(r"[0-9.]{1,8}")


class Book:
    def __init__(self, root, serial, clock=time.time):
        self.path = Path(root) / "phone-care" / f"phone-{lane_file(serial)}.json"
        self.clock = clock

    def read(self):
        found = journal.read(self.path)
        found = found if isinstance(found, dict) else {}
        clips = found.get("clips") if isinstance(found.get("clips"), dict) else {}
        settings = [s for s in found.get("settings") or [] if isinstance(s, list) and len(s) == 3]
        keyboard = found.get("keyboard")
        return dict(clips={n: c for n, c in clips.items() if media.OUR_CLIP_RE.match(n) and isinstance(c, dict)
                           and isinstance(c.get("at"), (int, float))},
                    settings=settings, keyboard=keyboard if ime.a_persons(keyboard) else "",
                    looked=found.get("looked") or 0)

    def save(self, **change):
        try:
            journal.write(self.path, {**self.read(), **change})
        except OSError:
            pass        # a lost note costs one left-over clip, which the weekly look finds; never a post

    def note(self, name, state):
        """``name`` is on the phone now, in ``state``."""
        clips = self.read()["clips"]
        old = clips.get(name, {})
        since = old.get("needed") or (old["at"] if state == "pushed" and old.get("state") in ("draft", "unclear") else 0)
        self.save(clips={**clips, name: dict(at=self.clock(), state=state, **(dict(needed=since) if since else {}))})

    def gone(self, name):
        self.save(clips={n: c for n, c in self.read()["clips"].items() if n != name})

    def expired(self):
        now = self.clock()
        return [n for n, c in self.read()["clips"].items()
                if now - c["at"] >= KEEP.get(c.get("state"), KEEP["unclear"])
                and now - (c.get("needed") or 0) >= KEEP["draft"]]

    def due(self):
        """Is there anything to do on this phone? Asked from the file alone, before the phone is taken."""
        kept = self.read()
        return bool(self.expired() or kept["settings"] or kept["keyboard"] or self.clock() - kept["looked"] >= LOOK_EVERY)


def tidy(device, book, keep=""):
    """Remove our clips whose time is over, never ``keep``. Returns the names proven gone. Raises PhoneGone."""
    names = set(book.expired())
    if book.clock() - book.read()["looked"] >= LOOK_EVERY:
        names |= {n for n in media.old_clips(device) if n not in book.read()["clips"]}
        book.save(looked=book.clock())
    gone = []
    for name in sorted(names - {keep}):
        if media.remove(device, name):
            book.gone(name)
            gone.append(name)
    return gone


def put_back(device, settings):
    """Each setting as it was. True when the phone took every one."""
    done = True
    for space, key, value in settings:
        if value and _VALUE.fullmatch(value):
            command = f"settings put {space} {key} {value}"
        else:
            command = f"settings delete {space} {key}"
        try:
            rc, _, _ = device.shell(command)
            done = done and rc == 0
        except Exception:       # the phone may be gone, and that is said elsewhere
            done = False
    return done


def keyboard_back(device, book):
    """The person's own keyboard in front again. Its note is crossed out once the phone says so."""
    keyboard = book.read()["keyboard"]
    if ime.release_stranded(device, keyboard) and keyboard:
        book.save(keyboard="")


def mend(device, book):
    """A run was cut off on this phone: give the person their keyboard and their settings back."""
    kept = book.read()
    if not (kept["settings"] or kept["keyboard"]):
        return
    keyboard_back(device, book)
    if put_back(device, kept["settings"]):
        book.save(settings=[])


def look_after(root, adb, locks, serial, clock=time.time):
    """The background round for one phone that is here and idle. Never waits for a phone in use: None then."""
    from .input import Device
    book = Book(root, serial, clock)
    if not book.due():
        return []
    lane, _ = locks.try_take(serial)
    if not lane:
        return None
    with lane:
        device = Device(adb, serial)
        mend(device, book)
        return tidy(device, book)
