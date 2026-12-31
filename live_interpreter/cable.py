from dataclasses import dataclass


@dataclass(frozen=True)
class Cable:
    output: int  # sounddevice index we play into
    microphone: str  # what the user picks in Teams, Zoom, ...
    hidden: bool = False  # must be shown while running (Windows, Sonic Studio)
