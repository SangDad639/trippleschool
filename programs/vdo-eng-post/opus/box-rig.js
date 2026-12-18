// Adapted from Opus Motion Library, Copyright (c) 2026 Govindu Sasanka. MIT, see LICENSE.
(() => {
  var __create = Object.create;
  var __defProp = Object.defineProperty;
  var __getOwnPropDesc = Object.getOwnPropertyDescriptor;
  var __getOwnPropNames = Object.getOwnPropertyNames;
  var __getProtoOf = Object.getPrototypeOf, __hasOwnProp = Object.prototype.hasOwnProperty;
  var __commonJS = (cb, mod) => function() {
    return mod || (0, cb[__getOwnPropNames(cb)[0]])((mod = { exports: {} }).exports, mod), mod.exports;
  };
  var __copyProps = (to, from, except, desc) => {
    if (from && typeof from == "object" || typeof from == "function")
      for (let key of __getOwnPropNames(from))
        !__hasOwnProp.call(to, key) && key !== except && __defProp(to, key, { get: () => from[key], enumerable: !(desc = __getOwnPropDesc(from, key)) || desc.enumerable });
    return to;
  };
  var __toESM = (mod, isNodeMode, target) => (target = mod != null ? __create(__getProtoOf(mod)) : {}, __copyProps(
    // If the importer is in node compatibility mode or this is not an ESM
    // file that has been converted to a CommonJS file using a Babel-
    // compatible transform (i.e. "__esModule" has not been set), then set
    // "default" to the CommonJS "module.exports" for node compatibility.
    isNodeMode || !mod || !mod.__esModule ? __defProp(target, "default", { value: mod, enumerable: !0 }) : target,
    mod
  ));

  // build/opus/empty.cjs
  var require_empty = __commonJS({
    "build/opus/empty.cjs"(exports, module) {
      "use strict";
      module.exports = {};
    }
  });

  // build/opus/adapter.jsx
  var import_react = __toESM(require_empty(), 1);
  var cubic = (a, b, t) => 3 * t * (1 - t) * ((1 - t) * a + t * b) + t * t * t, Easing = { linear: (x) => x, cubic: (x) => x * x * x, out: (fn) => (x) => 1 - fn(1 - x), bezier: (a, b, c, d) => (x) => {
    let lo = 0, hi = 1;
    for (let i = 0; i < 15; i++) {
      let m = (lo + hi) / 2;
      cubic(a, c, m) < x ? lo = m : hi = m;
    }
    return cubic(b, d, (lo + hi) / 2);
  } };

  // build/opus/src/core/ease.ts
  var ease = {
    linear: Easing.linear,
    /** standard UI settle: fast start, long soft landing (most text/card entrances) */
    out: Easing.bezier(0.16, 1, 0.3, 1),
    /** symmetric camera moves and morphs */
    inOut: Easing.bezier(0.65, 0, 0.35, 1),
    /** gentle in-out for long drifts */
    sine: Easing.bezier(0.37, 0, 0.63, 1),
    /** accelerating exits */
    in: Easing.bezier(0.55, 0, 1, 0.45),
    /** small overshoot (pop-ins, stickers, comic bursts) */
    back: Easing.bezier(0.34, 1.56, 0.64, 1),
    /** heavy expo for zoom-throughs */
    expoInOut: Easing.bezier(0.87, 0, 0.13, 1),
    expoOut: Easing.bezier(0.19, 1, 0.22, 1)
  }, clamp = (v, a = 0, b = 1) => Math.min(b, Math.max(a, v));

  // build/opus/src/core/random.ts
  var rng = (seed) => {
    let a = typeof seed == "string" ? [...seed].reduce((h, c) => Math.imul(h ^ c.charCodeAt(0), 2654435761) >>> 0, 1779033703) : seed >>> 0;
    return () => {
      a |= 0, a = a + 1831565813 | 0;
      let t = Math.imul(a ^ a >>> 15, 1 | a);
      return t = t + Math.imul(t ^ t >>> 7, 61 | t) ^ t, ((t ^ t >>> 14) >>> 0) / 4294967296;
    };
  };

  // build/opus/src/core/character-kit.tsx
  var parseHex = (h) => {
    let s = h.replace("#", "");
    s.length === 3 && (s = s.split("").map((c) => c + c).join(""));
    let n = parseInt(s.slice(0, 6), 16);
    return [n >> 16 & 255, n >> 8 & 255, n & 255];
  }, mixHex = (a, b, t) => {
    let pa = parseHex(a), pb = parseHex(b), k = clamp(t);
    return `#${pa.map((v, i) => Math.round(v + (pb[i] - v) * k)).map((v) => v.toString(16).padStart(2, "0")).join("")}`;
  }, rad = (d) => d * Math.PI / 180, toView = (p, c) => {
    let cs = Math.cos(c.yaw), sn = Math.sin(c.yaw);
    return [p[0] * cs + p[2] * sn, p[1], -p[0] * sn + p[2] * cs];
  }, proj = (v, c) => [v[0], -v[1] * Math.cos(c.pitch) + v[2] * Math.sin(c.pitch)], rotX = (p, a) => [p[0], p[1] * Math.cos(a) - p[2] * Math.sin(a), p[1] * Math.sin(a) + p[2] * Math.cos(a)], rotZ = (p, a) => [p[0] * Math.cos(a) - p[1] * Math.sin(a), p[0] * Math.sin(a) + p[1] * Math.cos(a), p[2]], add = (a, b) => [a[0] + b[0], a[1] + b[1], a[2] + b[2]], LIGHT = (() => {
    let l = [-0.3, 0.9, 0.6], n = Math.hypot(...l);
    return [l[0] / n, l[1] / n, l[2] / n];
  })(), FACE_IDX = {
    front: [6, 7, 5, 4],
    back: [3, 2, 0, 1],
    right: [7, 3, 1, 5],
    left: [2, 6, 4, 0],
    top: [2, 3, 7, 6],
    bottom: [4, 5, 1, 0]
  }, cuboid = (min, max, xf, cam, kind, key) => {
    let corners = [];
    for (let i = 0; i < 8; i++) {
      let p = [i & 1 ? max[0] : min[0], i & 2 ? max[1] : min[1], i & 4 ? max[2] : min[2]];
      corners.push(toView(xf(p), cam));
    }
    let avg = (ps) => [ps.reduce((s, p) => s + p[0], 0) / ps.length, ps.reduce((s, p) => s + p[1], 0) / ps.length, ps.reduce((s, p) => s + p[2], 0) / ps.length], cen = avg(corners), sp = Math.sin(cam.pitch), cp = Math.cos(cam.pitch), ex = max[0] - min[0], ey = max[1] - min[1], ez = max[2] - min[2], sizes = { front: [ex, ey], back: [ex, ey], right: [ez, ey], left: [ez, ey], top: [ex, ez], bottom: [ex, ez] }, faces = [];
    return Object.keys(FACE_IDX).forEach((name) => {
      let idx = FACE_IDX[name], fc = avg(idx.map((i) => corners[i])), n = [fc[0] - cen[0], fc[1] - cen[1], fc[2] - cen[2]], nl = Math.hypot(...n) || 1;
      if (n[1] * sp + n[2] * cp <= 1e-4 * nl) return;
      let light = (n[0] * LIGHT[0] + n[1] * LIGHT[1] + n[2] * LIGHT[2]) / nl, pts = idx.map((i) => proj(corners[i], cam)), [lu, lv] = sizes[name], [tl, tr, , bl] = pts, mat = `matrix(${(tr[0] - tl[0]) / lu} ${(tr[1] - tl[1]) / lu} ${(bl[0] - tl[0]) / lv} ${(bl[1] - tl[1]) / lv} ${tl[0]} ${tl[1]})`;
      faces.push({ name, pts, light, mat, lu, lv });
    }), { faces, depth: cen[1] * sp + cen[2] * cp, kind, key };
  }, ptsStr = (pts) => pts.map((p) => `${p[0].toFixed(1)},${p[1].toFixed(1)}`).join(" "), BOT_PALETTES = {
    // video20 pencil sketch (sampled hatch medians)
    sketch: { body: "#CF8465", shade: "#B36A56", top: "#DE9C7E", leg: "#D29278", eye: "#262021", ink: "#2E2A26", snout: "#E59A9A", flower: "#E0626A" },
    // video13 toon-PBR Clawd
    clean: { body: "#F27A4C", shade: "#BF5235", top: "#FF9E72", leg: "#E2683F", eye: "#1E1620", ink: "#7A3420", snout: "#F59A8A", flower: "#F06A8A" },
    // video12 comic toon
    toon: { body: "#E57016", shade: "#8E4326", top: "#F79A48", leg: "#C65E18", eye: "#16081C", ink: "#16081C", snout: "#F08A6A", flower: "#FF3C8A" }
  }, faceFill = (light, body, shade, top) => light >= 0.5 ? mixHex(body, top, (light - 0.5) / 0.4) : mixHex(shade, body, (light + 0.3) / 0.8), hash = (a, b) => rng(a * 7919 + b * 104729 + 13)(), SketchEdges = ({ pts, k, ink, seed, width }) => /* @__PURE__ */ window.boxNode(window.boxFragment, null, pts.map((a, i) => {
    let b = pts[(i + 1) % pts.length], dx = b[0] - a[0], dy = b[1] - a[1], L = Math.hypot(dx, dy) || 1, ux = dx / L, uy = dy / L, o1 = (4 + hash(seed, i) * 10) * k, o2 = (4 + hash(seed, i + 50) * 10) * k, j = (hash(seed, i + 99) - 0.5) * 2 * k;
    return /* @__PURE__ */ window.boxNode(
      "line",
      {
        key: i,
        x1: a[0] - ux * o1 - uy * j,
        y1: a[1] - uy * o1 + ux * j,
        x2: b[0] + ux * o2 + uy * j,
        y2: b[1] + uy * o2 - ux * j,
        stroke: ink,
        strokeWidth: width,
        strokeLinecap: "round"
      }
    );
  })), BotFace = ({
    W,
    H,
    expression,
    look,
    lookY,
    pal,
    brows,
    snout,
    style
  }) => {
    let ew = W * 0.095 * (expression === "surprised" ? 1.25 : 1), eh = H * 0.2 * (expression === "surprised" ? 1.2 : 1), ey = H * 0.42 + lookY * H * 0.05, sw = H * 0.045, xs = [W * 0.5 - W * 0.21 + look * W * 0.07, W * 0.5 + W * 0.21 + look * W * 0.07], eyes = xs.map((ex, i) => {
      let side = i === 0 ? -1 : 1;
      switch (expression) {
        case "blink":
        case "sleep":
          return /* @__PURE__ */ window.boxNode("line", { key: i, x1: ex - ew * 0.75, y1: ey + eh * 0.15, x2: ex + ew * 0.75, y2: ey + eh * 0.15, stroke: pal.eye, strokeWidth: sw, strokeLinecap: "round" });
        case "happy":
          return /* @__PURE__ */ window.boxNode("polyline", { key: i, points: `${ex - ew * 0.8},${ey + eh * 0.25} ${ex},${ey - eh * 0.2} ${ex + ew * 0.8},${ey + eh * 0.25}`, fill: "none", stroke: pal.eye, strokeWidth: sw, strokeLinecap: "round", strokeLinejoin: "round" });
        case "squint":
          return /* @__PURE__ */ window.boxNode(
            "polyline",
            {
              key: i,
              points: `${ex - side * ew * 0.75},${ey - eh * 0.3} ${ex + side * ew * 0.55},${ey} ${ex - side * ew * 0.75},${ey + eh * 0.3}`,
              fill: "none",
              stroke: pal.eye,
              strokeWidth: sw,
              strokeLinecap: "round",
              strokeLinejoin: "round"
            }
          );
        default:
          return /* @__PURE__ */ window.boxNode("g", { key: i }, /* @__PURE__ */ window.boxNode("rect", { x: ex - ew / 2, y: ey - eh / 2, width: ew, height: eh, rx: style === "clean" ? ew * 0.22 : ew * 0.08, fill: pal.eye }), /* @__PURE__ */ window.boxNode("circle", { cx: ex - ew * 0.12 + look * ew * 0.12, cy: ey - eh * 0.22, r: ew * 0.22, fill: "#fff" }));
      }
    }), browTilt = expression === "worried" ? -16 : expression === "angry" ? 18 : expression === "surprised" ? -4 : expression === "happy" ? -6 : 6, browY = ey - eh * (expression === "surprised" ? 1 : 0.85);
    return /* @__PURE__ */ window.boxNode("g", null, brows && xs.map((ex, i) => {
      let a = rad(browTilt * (i === 0 ? -1 : 1)), bl = ew * 1.1;
      return /* @__PURE__ */ window.boxNode(
        "line",
        {
          key: `b${i}`,
          x1: ex - Math.cos(a) * bl * 0.5,
          y1: browY - Math.sin(a) * bl * 0.5,
          x2: ex + Math.cos(a) * bl * 0.5,
          y2: browY + Math.sin(a) * bl * 0.5,
          stroke: pal.ink,
          strokeWidth: sw * 0.55,
          strokeLinecap: "round"
        }
      );
    }), eyes, snout && /* @__PURE__ */ window.boxNode("g", null, /* @__PURE__ */ window.boxNode("rect", { x: W * 0.5 - W * 0.14 + look * W * 0.04, y: H * 0.6, width: W * 0.28, height: H * 0.2, rx: H * 0.05, fill: pal.snout, stroke: style === "clean" ? "none" : pal.ink, strokeWidth: sw * 0.5 }), [-1, 1].map((s) => /* @__PURE__ */ window.boxNode("ellipse", { key: s, cx: W * 0.5 + s * W * 0.06 + look * W * 0.04, cy: H * 0.7, rx: W * 0.022, ry: H * 0.04, fill: pal.eye, opacity: 0.85 }))), expression === "surprised" && /* @__PURE__ */ window.boxNode("ellipse", { cx: W * 0.5 + look * W * 0.05, cy: H * 0.74, rx: W * 0.035, ry: H * 0.055, fill: pal.eye }));
  }, BoxBot = ({
    id,
    x,
    y,
    size,
    style = "sketch",
    palette,
    pose = {},
    expression = "dots",
    legs = "quad",
    snout = !1,
    flower = !1,
    brows,
    hr = 0.8,
    dr = 0.75,
    opacity = 1,
    seed = 1
  }) => {
    let pal = { ...BOT_PALETTES[style], ...palette ?? {} }, W = size, H = size * hr, D = size * dr, legH = H * 0.3, cam = { yaw: rad(pose.yaw ?? 0), pitch: rad(pose.pitch ?? 16) }, stride = pose.stride ?? 1, tuck = pose.tuck ?? 0, k = size / 300, showBrows = brows ?? style === "sketch", parts = [], legDefs = legs === "quad" ? [
      { lx: -0.3 * W, lz: 0.24 * D, pair: 0 },
      { lx: 0.3 * W, lz: 0.24 * D, pair: 1 },
      { lx: -0.3 * W, lz: -0.24 * D, pair: 1 },
      { lx: 0.3 * W, lz: -0.24 * D, pair: 0 }
    ] : [-0.36, -0.12, 0.12, 0.36].map((f, i) => ({ lx: f * W, lz: 0.05 * D, pair: i % 2 })), lw = legs === "quad" ? 0.2 * W : 0.13 * W, ld = legs === "quad" ? 0.2 * W : 0.22 * D;
    legDefs.forEach((L, i) => {
      let lift = 0, swing = 0;
      if (pose.walk !== void 0) {
        let ph = 2 * Math.PI * (pose.walk + L.pair * 0.5);
        lift = Math.max(0, Math.sin(ph)) * 0.14 * H * stride, swing = Math.cos(ph) * rad(12) * stride;
      }
      let len = legH * (1 - 0.35 * tuck);
      parts.push(
        cuboid([-lw / 2, -len, -ld / 2], [lw / 2, 0, ld / 2], (p) => add(rotX(p, swing), [L.lx, legH + lift + legH * 0.35 * tuck * 0.5, L.lz]), cam, "leg", `l${i}`)
      );
    });
    let aw = 0.1 * W, al = 0.36 * H, ad = 0.16 * D, armSwing = pose.walk !== void 0 ? Math.cos(2 * Math.PI * pose.walk) * rad(14) * stride : 0;
    [-1, 1].forEach((side) => {
      let raise = rad(side < 0 ? pose.armL ?? 16 : pose.armR ?? 16), sh = [side * W * 0.5, legH + H * 0.56, D * 0.08], min = side > 0 ? [0, -al, -ad / 2] : [-aw, -al, -ad / 2], max = side > 0 ? [aw, 0, ad / 2] : [0, 0, ad / 2];
      parts.push(cuboid(min, max, (p) => add(rotX(rotZ(p, side * raise), armSwing * side), sh), cam, "arm", `a${side}`));
    });
    let body = cuboid([-W / 2, legH, -D / 2], [W / 2, legH + H, D / 2], (p) => p, cam, "body", "body"), legParts = parts.filter((p) => p.kind === "leg").sort((a, b) => a.depth - b.depth), upper = [...parts.filter((p) => p.kind === "arm"), body].sort((a, b) => a.depth - b.depth), hatchId = `${id}-hatch`, hatch2Id = `${id}-hatch2`, renderPart = (part) => {
      let isLeg = part.kind === "leg", base = isLeg ? pal.leg : pal.body, sh = isLeg ? mixHex(pal.leg, pal.shade, 0.6) : pal.shade;
      return /* @__PURE__ */ window.boxNode("g", { key: part.key }, part.faces.map((f, fi) => {
        let fill = faceFill(f.light, base, sh, pal.top), sd = seed * 31 + fi * 7 + part.key.charCodeAt(0) * 3 + (part.key.charCodeAt(1) || 0);
        return style === "sketch" ? /* @__PURE__ */ window.boxNode("g", { key: fi }, /* @__PURE__ */ window.boxNode("polygon", { points: ptsStr(f.pts), fill }), /* @__PURE__ */ window.boxNode("polygon", { points: ptsStr(f.pts), fill: `url(#${hatchId})` }), f.light < 0.3 && /* @__PURE__ */ window.boxNode("polygon", { points: ptsStr(f.pts), fill: `url(#${hatch2Id})` }), /* @__PURE__ */ window.boxNode(SketchEdges, { pts: f.pts, k, ink: pal.ink, seed: sd, width: (part.kind === "body" ? 2.4 : 1.8) * k })) : style === "toon" ? /* @__PURE__ */ window.boxNode("polygon", { key: fi, points: ptsStr(f.pts), fill, stroke: pal.ink, strokeWidth: 0.022 * size, strokeLinejoin: "round" }) : /* @__PURE__ */ window.boxNode("polygon", { key: fi, points: ptsStr(f.pts), fill, stroke: fill, strokeWidth: 0.03 * size, strokeLinejoin: "round" });
      }), part.kind === "body" && part.faces.filter((f) => f.name === "front").map((f) => /* @__PURE__ */ window.boxNode("g", { key: "face", transform: f.mat }, /* @__PURE__ */ window.boxNode(BotFace, { W, H, expression, look: pose.look ?? 0, lookY: pose.lookY ?? 0, pal, brows: showBrows, snout, style }))), part.kind === "body" && style === "sketch" && part.faces.filter((f) => f.name === "front").map((f) => /* @__PURE__ */ window.boxNode("g", { key: "hl", transform: f.mat }, /* @__PURE__ */ window.boxNode("line", { x1: W * 0.08, y1: H * 0.08, x2: W * 0.62, y2: H * 0.075, stroke: "#F2B49A", strokeWidth: H * 0.012, opacity: 0.8 }))), part.kind === "body" && flower && part.faces.filter((f) => f.name === "top").map((f) => {
        let c = [(f.pts[0][0] + f.pts[2][0]) / 2, (f.pts[0][1] + f.pts[2][1]) / 2], r = W * 0.07;
        return /* @__PURE__ */ window.boxNode("g", { key: "fl", transform: `translate(${c[0]},${c[1] - r * 0.6})` }, /* @__PURE__ */ window.boxNode("line", { x1: 0, y1: r * 0.6, x2: 0, y2: r * 1.6, stroke: "#5FA55A", strokeWidth: r * 0.25 }), Array.from({ length: 5 }, (_, i) => {
          let a = i / 5 * Math.PI * 2 - Math.PI / 2;
          return /* @__PURE__ */ window.boxNode("circle", { key: i, cx: Math.cos(a) * r * 0.75, cy: Math.sin(a) * r * 0.6, r: r * 0.55, fill: pal.flower, stroke: style === "clean" ? "none" : pal.ink, strokeWidth: k * 1.2 });
        }), /* @__PURE__ */ window.boxNode("circle", { r: r * 0.4, fill: "#F4D780", stroke: style === "clean" ? "none" : pal.ink, strokeWidth: k * 1.2 }));
      }));
    }, sx = pose.sx ?? 1, sy = pose.sy ?? 1;
    return /* @__PURE__ */ window.boxNode("g", { transform: `translate(${x},${y}) rotate(${pose.lean ?? 0}) scale(${sx},${sy})`, opacity }, style === "sketch" && /* @__PURE__ */ window.boxNode("defs", null, /* @__PURE__ */ window.boxNode("pattern", { id: hatchId, patternUnits: "userSpaceOnUse", width: 6 * k, height: 6 * k, patternTransform: "rotate(-62)" }, /* @__PURE__ */ window.boxNode("line", { x1: 0, y1: 0, x2: 0, y2: 6 * k, stroke: pal.ink, strokeWidth: 1.2 * k, opacity: 0.3, strokeDasharray: `${40 * k} ${6 * k}` })), /* @__PURE__ */ window.boxNode("pattern", { id: hatch2Id, patternUnits: "userSpaceOnUse", width: 5 * k, height: 5 * k, patternTransform: "rotate(28)" }, /* @__PURE__ */ window.boxNode("line", { x1: 0, y1: 0, x2: 0, y2: 5 * k, stroke: pal.ink, strokeWidth: 1 * k, opacity: 0.24 }))), legParts.map(renderPart), upper.map(renderPart));
  };

  // box-adapter.js
  var fragment = window.boxFragment = Symbol("fragment");
  function svgNode(tag, props, ...children) {
    if (typeof tag == "function") return tag(props);
    let nodes = children.flat(1 / 0).filter((v) => v && v.nodeType);
    if (tag === fragment) return nodes;
    let el = document.createElementNS("http://www.w3.org/2000/svg", tag);
    for (let [key, value] of Object.entries(props || {}))
      key !== "key" && value != null && el.setAttribute(key.startsWith("pattern") ? key : key.replace(/[A-Z]/g, (c) => "-" + c.toLowerCase()), value);
    return el.append(...nodes), el;
  }
  window.boxNode = svgNode;
  window.opusBox = (pose, expression, partner) => {
    let el = BoxBot({
      id: "bb-hero",
      style: "sketch",
      x: 540,
      y: 810,
      size: 500,
      legs: "quad",
      pose,
      expression,
      flower: partner
    });
    return '<svg xmlns="http://www.w3.org/2000/svg" width="1080" height="1000">' + new XMLSerializer().serializeToString(el) + "</svg>";
  };
})();
