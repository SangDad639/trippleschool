"""Play licensed Opus Motion loops behind the current Thai narration."""
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parent / "opus"
# The source slug, caption centre and highlight colour are fixed per scene.
SCENES = {
    "OpusPaperCritterRig": ("paper-critter-rig", 565, "#ffd48b"),
    "OpusFlatPersonDesk": ("flat-person-desk", 594, "#ffdc49"),
    "OpusPixelSpriteScene": ("pixel-sprite-scene", 648, "#bdeaff"),
    "OpusMascotThinking": ("mascot-thinking", 375, "#86efe4"),
    "OpusBoxBot": ("box-bot", 1440, "#ffda87"),
    "OpusSilhouetteRunner": ("silhouette-runner", 1390, "#ffb566"),
    "OpusPaperDiorama": ("paper-diorama", 542, "#ffe7ac"),
    "OpusStickmanRig": ("stickman-rig", 480, "#ffcf68"),
    "OpusToyTownTraffic": ("toy-town-traffic", 1340, "#feeb95"),
    "OpusOutrunGrid": ("outrun-grid", 1270, "#ff99dd"),
    "OpusCityRooftopsRainWindow": ("city-rooftops-rain-window", 700, "#ffe4a5"),
    "OpusForestParallaxMist": ("forest-parallax-mist", 1320, "#ffe7ad"),
    "OpusFishSchool": ("fish-school", 510, "#7cffe2"),
    "OpusFallingPetals": ("falling-petals", 920, "#ffd5de"),
    "OpusFireworks": ("fireworks", 1310, "#ffe19f"),
    "OpusStarfieldWarp": ("starfield-warp", 990, "#91efff"),
    "OpusGrassField": ("grass-field", 770, "#ffde8d"),
    "OpusVinylSpinLabel": ("vinyl-spin-label", 1430, "#ffbd6d"),
    "OpusFireflyMeadowNight": ("firefly-meadow-night", 780, "#dcff88"),
    "OpusPaperCutoutLayers": ("paper-cutout-layers", 490, "#ffdb96"),
}


class OpusStage:
    """One sequential decoder per rendering worker. WebP can coalesce still frames."""

    def __init__(self, mode):
        slug, self.y, _ = SCENES[mode]
        self.clip = Image.open(ROOT / (slug + ".webp"))
        self.start = self.end = 0
        self.frame = None

    def at(self, seconds):
        ms = round(seconds * 1000) % 6000
        if ms < self.start:
            self.clip.seek(0)
            self.end = 0
        if ms >= self.end:
            while True:
                if self.end:
                    self.clip.seek(self.clip.tell() + 1)
                self.clip.load()
                self.start = self.clip.info["timestamp"]
                self.end = self.start + self.clip.info["duration"]
                if self.clip.tell() == self.clip.n_frames - 1:
                    self.end = 6000
                if ms < self.end:
                    break
            self.frame = self.clip.convert("RGBA").resize((1080, 1920), Image.Resampling.BILINEAR)
        return self.frame.copy()
