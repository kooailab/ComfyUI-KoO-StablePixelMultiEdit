# Copyright (c) 2026 KoO.Ai. SPDX-License-Identifier: GPL-3.0-only
"""CPU tests with a fake generator (no model needed):  python tests/test_engine.py"""
import importlib, json, os, sys, tempfile, types, unittest
import numpy as np, torch, cv2
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
pkg = types.ModuleType("spm"); pkg.__path__ = [ROOT]; sys.modules["spm"] = pkg
engine, state, registration, crop, masks, composite = (importlib.import_module("spm.koo_spm." + m) for m in ("engine", "state", "registration", "crop", "masks", "composite"))
GenerationCache = importlib.import_module("spm.koo_spm.cache").GenerationCache


def scene(h=900, w=1200, seed=0):
    """Textured picture on the 8-bit grid."""
    r = np.random.default_rng(seed); img = np.zeros((h, w, 3), np.float32) + 0.4
    for _ in range(260):
        x, y, s = r.integers(0, w), r.integers(0, h), r.integers(8, 90)
        cv2.rectangle(img, (int(x), int(y)), (int(x + s), int(y + s * r.uniform(.4, 1.6))), r.uniform(0, 1, 3).tolist(), -1)
    img = cv2.GaussianBlur(img, (0, 0), 1.0) + r.normal(0, .01, img.shape).astype(np.float32)
    return torch.from_numpy(np.floor(np.clip(img, 0, 1) * 255).astype(np.float32) / 255)[None]


class Fake:
    """Paints the region with a colour taken from the prompt; can shift, tint, fail or be interrupted."""
    signature = "fake"
    def __init__(self, M=None, tint=0.0, fail=(), interrupt=(), texture=False): self.texture, self.M, self.tint, self.fail, self.interrupt, self.calls, self.inputs = texture, M, tint, fail, interrupt, [], []
    def describe(self): return {"model": "fake"}
    def generate(self, crop, region, prompt, seed, guide):
        word = prompt.split()[0]; self.calls.append(word); self.inputs.append(crop.clone())
        if word in self.fail: raise RuntimeError("simulated failure")
        if word in self.interrupt: raise KeyboardInterrupt
        img = crop[0].numpy().copy(); m = region[0].numpy()[..., None]
        paint = np.array(COL[word], np.float32)
        if self.texture:        # detail inside the region, so that a shift is visible there
            yy, xx = np.mgrid[:img.shape[0], :img.shape[1]]
            paint = paint * (0.5 + 0.25 * np.sin(xx / 5.0) + 0.25 * np.sin(yy / 7.0))[..., None].astype(np.float32)
        img = img * (1 - m) + paint * m
        if self.M is not None: img = cv2.warpAffine(img, np.asarray(self.M, np.float64), img.shape[1::-1], flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)
        return types.SimpleNamespace(image=torch.from_numpy(np.clip(img + self.tint, 0, 1).astype(np.float32)), seconds={})


COL = {"red": (1, 0, 0), "green": (0, 1, 0), "blue": (0, 0, 1), "white": (1, 1, 1)}


def doc(img, *edits):
    H, W = img.shape[1:3]; out = []
    for i, (word, box, *kw) in enumerate(edits):
        m = np.zeros((H, W), bool); x0, y0, x1, y1 = box; m[y0:y1, x0:x1] = True
        out.append({"id": f"e{i}", "name": word, "prompt": word, "mask": state.encode_mask(m), "expand": 8, "feather": 8, **(kw[0] if kw else {})})
    return state.parse(json.dumps({"v": 1, "w": W, "h": H, "edits": out}), img)


def go(es, be, **kw):
    cache = kw.pop("cache", None)
    return engine.run(es, be, engine.Settings(detail="Fast (1 MP)", **kw), cache=cache)


class T(unittest.TestCase):
    def test_frames(self):
        r = np.random.default_rng(3)
        for _ in range(3000):
            W, H = (int(v) for v in r.integers(40, 9000, 2)); x0, y0 = int(r.integers(0, W)), int(r.integers(0, H)); x1, y1 = int(r.integers(x0, W)) + 1, int(r.integers(y0, H)) + 1
            mp = float(r.uniform(.6, 4.2)); f = crop.frame((x0, y0, x1, y1), (W, H), float(r.uniform(1, 4)), mp, 32); a, b, c, d = f.box
            self.assertTrue(0 <= a <= x0 and 0 <= b <= y0 and x1 <= c <= W and y1 <= d <= H, (W, H, x0, y0, x1, y1, f))
            self.assertEqual((f.model_width % 32, f.model_height % 32), (0, 0))
            if .2 < f.width / f.height < 5:
                self.assertLess(abs(f.model_width * f.height / (f.model_height * f.width) - 1), .02, f)
                self.assertTrue(.75 < f.model_width * f.model_height / (mp * 1e6) < 1.06, f)

    def test_cut_and_fit_back(self):
        img = scene(1000, 1400); smooth = torch.from_numpy(cv2.GaussianBlur(img[0].numpy(), (0, 0), 3))[None]
        for region in ((0, 0, 90, 60), (1300, 900, 1400, 1000), (500, 300, 900, 700)):
            f = crop.frame(region, (1400, 1000), 1.6, 2.0, 32); x0, y0, x1, y1 = f.box; back = crop.fit_back(crop.cut(smooth, f), f)
            self.assertEqual(tuple(back.shape), (1, y1 - y0, x1 - x0, 3)); self.assertLess(float((back - smooth[:, y0:y1, x0:x1]).abs().max()), .02)

    def test_masks(self):
        m = np.zeros((400, 600), bool); m[100:200, 0:150] = True
        for grow, soft in ((16, 16), (0, 0), (-10, 8), (30, 90), (0, 200)):
            rm = masks.build(m, grow, soft); full = rm.everywhere(); a = rm.on(rm.alpha, (0, 0, 600, 400)); c = rm.on(rm.conditioning, (0, 0, 600, 400))
            d = cv2.distanceTransform((~m).astype(np.uint8), cv2.DIST_L2, cv2.DIST_MASK_PRECISE)
            if grow >= 0: self.assertTrue((full == (d <= grow + 1e-3)).all())
            self.assertFalse(a[~full].any()); self.assertTrue((c[full] == 1).all()); self.assertTrue((a[full] > 0).all())
            if soft < 40: self.assertEqual(a[150, 0], 1)        # no soft edge along the border of the picture
        self.assertIsNone(masks.build(m, -60, 0)); self.assertIsNone(masks.build(m & False, 5, 5))
        for grow in (-20, 0, 20): self.assertTrue((masks.build(m | True, grow, 0).alpha == 1).all())

    def test_check_finds_every_change(self):
        a = scene(); w = np.zeros((900, 1200), bool); w[10:20, 10:20] = True; b = a.clone(); b[0, 15, 15] = 0.123
        self.assertTrue(composite.verify(a, b, w)["passed"]); b[0, 800, 700, 1] += 1e-6; r = composite.verify(a, b, w); self.assertEqual((r["passed"], r["changed_pixels"]), (False, 1))
        b[0, 1, 1, 0] = float("nan"); self.assertEqual(composite.verify(a, b, w)["changed_pixels"], 2)

    def test_mask_codec(self):
        r = np.random.default_rng(1)
        for shape in ((1, 1), (3, 700), (513, 259)):
            for m in (r.random(shape) > .5, np.ones(shape, bool), np.zeros(shape, bool), np.arange(shape[0] * shape[1]).reshape(shape) > 5):
                self.assertTrue((state.decode_mask(state.encode_mask(m), shape[1], shape[0]) == m).all())
        with self.assertRaises(state.StateError): state.decode_mask(state.encode_mask(np.ones((4, 4), bool)), 5, 5)
        with self.assertRaises(state.StateError): state.decode_mask("gA==", 5, 5)

    def test_outside_is_bit_exact_and_inside_changes(self):
        img = scene(); es = doc(img, ("red", (100, 100, 300, 260)), ("green", (600, 500, 800, 700)), ("blue", (0, 700, 150, 900)))
        for mode in engine.MODES:
            res = go(es, Fake(), mode=mode); same = (res.image[0] == img[0]).all(-1).numpy()
            self.assertTrue(same[~res.written].all()); self.assertEqual(res.report["counts"]["done"], 3)
            self.assertTrue(np.allclose(res.image[0, 180, 200], (1, 0, 0), atol=.01))
            self.assertLessEqual(int(res.written.sum()), 216 * 176 + 216 * 216 + 158 * 208)

    def test_image_not_on_8bit_grid_is_untouched_outside(self):
        img = scene() * 0.9973 + 0.0007; res = go(doc(img, ("red", (300, 300, 500, 500))), Fake())
        self.assertTrue(torch.equal(res.image[0][~torch.from_numpy(res.written)], img[0][~torch.from_numpy(res.written)]))

    def test_modes_use_the_right_input(self):
        img = scene(); es = doc(img, ("red", (300, 300, 600, 600)), ("green", (350, 350, 550, 550)))
        be = Fake(); go(es, be); red = lambda c: ((c[0] - torch.tensor([1., 0, 0])).abs().amax(-1) < .02).float().mean()
        self.assertLess(red(be.inputs[1]), .02)
        be = Fake(); go(es, be, mode=engine.SEQUENTIAL); self.assertGreater(red(be.inputs[1]), .2)

    def test_overlap_priority(self):
        img = scene(); es = doc(img, ("red", (300, 300, 600, 600)), ("green", (450, 450, 750, 750)))
        a = go(es, Fake()); b = go(es, Fake(), overlap=engine.EARLIER_ON_TOP)
        self.assertGreater(a.image[0, 520, 520, 1], .98); self.assertGreater(b.image[0, 520, 520, 0], .98)
        self.assertEqual(a.report["edits"][0]["overlaps"][0]["edit"], 2); self.assertTrue((a.written == b.written).all())
        self.assertFalse(a.report["edits"][0]["warnings"]); self.assertIn("Sequential", a.report["edits"][1]["warnings"][0])
        self.assertFalse(go(es, Fake(), mode=engine.SEQUENTIAL).report["edits"][1]["warnings"])

    def test_shift_is_measured_and_corrected(self):
        img = scene(); es = doc(img, ("white", (500, 350, 700, 550)))
        for M in ([[1, 0, 5.4], [0, 1, -3.2]], [[1.006, .002, -4], [-.002, 1.004, 3]]):
            off, on = go(es, Fake(M, texture=True), align=False, match_colour=False), go(es, Fake(M, texture=True), match_colour=False)
            ref = go(es, Fake(texture=True), align=False, match_colour=False)
            a = on.report["edits"][0]["alignment"]; self.assertEqual(a["status"], "corrected", a)
            err = lambda r: float((r.image - ref.image).abs().mean()); self.assertLess(err(on), err(off) * .45)
        self.assertEqual(go(es, Fake()).report["edits"][0]["alignment"]["status"], "aligned")

    def test_estimate_accuracy(self):
        a = scene()[0].numpy(); ring = np.ones(a.shape[:2], bool); ring[300:600, 400:800] = False
        for s in (1.0, 2.0):
            src = cv2.resize(a, None, fx=s, fy=s, interpolation=cv2.INTER_CUBIC); r = cv2.resize(ring.astype(np.uint8), src.shape[1::-1], interpolation=cv2.INTER_NEAREST) > 0
            gen = cv2.warpAffine(src, np.array([[1, 0, 3.7], [0, 1, -2.3]]), src.shape[1::-1], flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)
            rep = registration.estimate(src, gen, r); self.assertAlmostEqual(rep["shift_px"][0], 3.7, delta=.15); self.assertAlmostEqual(rep["shift_px"][1], -2.3, delta=.15)

    def test_unreliable_alignment_is_not_applied(self):
        flat = torch.full((1, 900, 1200, 3), 100 / 255.); e = go(doc(flat, ("red", (500, 350, 700, 550))), Fake([[1, 0, 9], [0, 1, 0]])).report["edits"][0]
        self.assertEqual(e["alignment"]["status"], "unreliable"); self.assertIn("plain", e["alignment"]["reason"]); self.assertIsNone(e["alignment"]["matrix"])

        class Other(Fake):      # a model that invents another scene must be reported and never warped
            def generate(self, crop, region, prompt, seed, guide):
                return types.SimpleNamespace(image=scene(*crop.shape[1:3], seed=9)[0], seconds={})
        e = go(doc(scene(), ("red", (500, 350, 700, 550))), Other()).report["edits"][0]
        self.assertEqual(e["alignment"]["status"], "unreliable"); self.assertTrue(e["warnings"])
        a, b = scene(seed=1)[0].numpy(), scene(seed=2)[0].numpy(); r = registration.estimate(a, b, np.ones(a.shape[:2], bool))
        self.assertIsNone(r["matrix"])

    def test_colour_drift(self):
        img = scene(); es = doc(img, ("white", (500, 350, 700, 550), {"feather": 60})); r = go(es, Fake(tint=.03))
        self.assertEqual(r.report["edits"][0]["colour"]["status"], "corrected")

    def test_failures(self):
        img = scene(); es = doc(img, ("red", (100, 100, 200, 200)), ("green", (400, 400, 500, 500)), ("blue", (700, 700, 800, 800)))
        st = lambda r: [e["status"] for e in r.report["edits"]]
        self.assertEqual(st(go(es, Fake(fail=("green",)))), ["done", "failed", "done"])
        r = go(es, Fake(fail=("green",)), mode=engine.SEQUENTIAL); self.assertEqual(st(r), ["done", "failed", "not run"])
        self.assertTrue(r.report["preservation"]["passed"])
        with self.assertRaises(engine.EditError): go(es, Fake(fail=("green",)), on_error=engine.ON_ERROR[3])

    def test_interrupted_run_resumes_and_only_changes_regenerate(self):
        img = scene(); spec = [("red", (100, 100, 200, 200)), ("green", (400, 400, 500, 500)), ("blue", (700, 700, 800, 800))]
        with tempfile.TemporaryDirectory() as d:
            c = GenerationCache(d); be = Fake(interrupt=("blue",))
            with self.assertRaises(KeyboardInterrupt): go(doc(img, *spec), be, cache=c)
            be = Fake(); a = go(doc(img, *spec), be, cache=c); self.assertEqual(be.calls, ["blue"])
            fresh = go(doc(img, *spec), Fake()); self.assertTrue(torch.equal(a.image, fresh.image))
            be = Fake(); go(doc(img, spec[0], ("green", (400, 400, 500, 500), {"variation": 1}), spec[2]), be, cache=c); self.assertEqual(be.calls, ["green"])
            be = Fake(); go(doc(img, *reversed(spec)), be, cache=c, align=False); self.assertEqual(be.calls, [])

    def test_location_hint(self):
        self.assertEqual(engine.where_in((450, 450, 550, 550), (0, 0, 1000, 1000)), "in the centre")
        self.assertEqual(engine.where_in((0, 0, 100, 100), (0, 0, 1000, 1000)), "in the upper left part")
        self.assertEqual(engine.where_in((900, 450, 1000, 550), (0, 0, 1000, 1000)), "in the right part")

    def test_skips_and_input_errors(self):
        img = scene(); es = doc(img, ("red", (100, 100, 200, 200), {"enabled": False}), ("green", (0, 0, 0, 0)), ("blue", (300, 300, 400, 400), {"prompt": " "}))
        r = go(es, Fake()); self.assertEqual([e["status"] for e in r.report["edits"]], ["off", "skipped", "skipped"]); self.assertTrue(torch.equal(r.image, img))
        for raw in ("{", "[]", json.dumps({"w": 5, "h": 5, "edits": [{"mask": state.encode_mask(np.ones((5, 5), bool))}]}), json.dumps({"edits": [{}] * 11})):
            with self.assertRaises(state.StateError): state.parse(raw, img)
        with self.assertRaises(state.StateError): state.parse("", torch.zeros(2, 8, 8, 3))

    def test_edges_small_images_and_alpha(self):
        for h, w in ((64, 80), (300, 1900), (1500, 200)):
            img = scene(h, w); r = go(doc(img, ("red", (0, 0, w // 3, h // 3)), ("green", (w - 9, h - 9, w, h))), Fake())
            self.assertEqual(r.report["counts"]["done"], 2); self.assertEqual(r.image.shape, img.shape)
        img = torch.cat([scene(), torch.rand(1, 900, 1200, 1)], -1); r = go(doc(img, ("red", (100, 100, 300, 300))), Fake())
        self.assertTrue(torch.equal(r.image[..., 3], img[..., 3]))


if __name__ == "__main__":
    unittest.main(verbosity=1)
