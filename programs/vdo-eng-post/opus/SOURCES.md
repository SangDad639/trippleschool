# Opus Motion Library

Copyright (c) 2026 Govindu Sasanka. See LICENSE and THIRD_PARTY_NOTICES.md.

Source revision [7bde15a](https://github.com/GovinduSasanka/opus-motion-library/tree/7bde15aa904671fb0a1a06c2d88e7012dbab2069/src/motions).

The WebP loops are rendered adaptations at 720 × 1280, 12 fps, 6 seconds.
React SVG scenes were sampled in Chromium with a local frame clock and easing adapter.
Demo labels were removed and captions are rendered separately in Thai.
Each file uses the corresponding source basename.

- character/paper-critter-rig.tsx
- character/flat-person-desk.tsx
- game/pixel-sprite-scene.tsx
- mascot/mascot-thinking.tsx
  - person-thinking.webp retains the original thought bubble animation and replaces the robot with a locally animated man.
- character/box-bot.tsx
  - box-rig.js is a standalone SVG adaptation of the original BoxBot in src/core/character-kit.tsx. Built with tools/build_box_rig.cjs.
  - box-paper.webp uses the source sketch stage with the character offscreen. The clip and chooser share the same rig and stage.
- character/silhouette-runner.tsx
- environment/paper-diorama.tsx
- character/stickman-rig.tsx
- environment/toy-town-traffic.tsx
- environment/outrun-grid.tsx
- environment/city-rooftops-rain-window.tsx
- environment/forest-parallax-mist.tsx
- environment/fish-school.tsx
- environment/falling-petals.tsx
- environment/fireworks.tsx
- environment/starfield-warp.tsx
- environment/grass-field.tsx
- music/vinyl-spin-label.tsx
- environment/firefly-meadow-night.tsx
- environment/paper-cutout-layers.tsx
