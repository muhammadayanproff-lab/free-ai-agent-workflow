import pathlib
import sys
import unittest

import yaml
from PIL import Image, ImageDraw

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "agents"))

import image_tools  # noqa: E402
import product_scoring as scoring  # noqa: E402
import video_prompt_agent as video  # noqa: E402


def read(*parts):
    return ROOT.joinpath(*parts).read_text(encoding="utf-8")


class ImageIdentityTests(unittest.TestCase):
    def test_composite_keeps_real_product_pixels(self):
        photo = Image.new("RGB", (600, 600), (250, 250, 250))
        draw = ImageDraw.Draw(photo)
        draw.rounded_rectangle((200, 100, 400, 500), 30, fill=(200, 30, 30))
        rgba = photo.convert("RGBA")
        product = image_tools._border_background_cutout(rgba)
        product = image_tools.tight_crop(product)
        self.assertGreater(image_tools.alpha_coverage(product), 0.5)
        result = image_tools.composite(product, image_tools.gradient_backdrop(), reflection=False)
        self.assertEqual(result.size, image_tools.CANVAS)
        centre = result.getpixel((image_tools.CANVAS[0] // 2, int(image_tools.CANVAS[1] * 0.56)))
        self.assertGreater(centre[0], 150)       # the product's red body is present
        self.assertLess(centre[1], 90)

    def test_cutout_never_crashes_without_rembg(self):
        photo = Image.new("RGB", (400, 400), (255, 255, 255))
        ImageDraw.Draw(photo).ellipse((100, 100, 300, 300), fill=(20, 90, 200))
        cut, method, ok = image_tools.cutout(photo.convert("RGBA"))
        self.assertIn(method, {"rembg-isnet", "border-colour", "original-uncut"})
        self.assertTrue(ok)


class ScoringTests(unittest.TestCase):
    def product(self, pid, title, price="1500", category="Kitchenware"):
        return {"product_id": pid, "title": title, "price_pkr": price, "category": category,
                "image_urls": ["https://x/1.jpg"], "stock_label": "Not shown"}

    def test_prefilter_removes_risky_and_recent_products(self):
        items = [self.product("1", "Hunting Knife Set"), self.product("2", "Weight Loss Tablets"),
                 self.product("3", "Vegetable Chopper"), self.product("4", "Kids Frock", category="Kids Clothing"),
                 self.product("5", "Cable Organizer", price="50"), self.product("6", "Car Vacuum Cleaner", category="Car & Bike Accessories")]
        kept, dropped = scoring.prefilter(items, excluded_ids={"6"})
        self.assertEqual([p["product_id"] for p in kept], ["3"])
        self.assertEqual(dropped["restricted"], 2)
        self.assertEqual(dropped["recent"], 1)

    def test_weighted_score_caps_unproven_or_risky_products(self):
        strong = {k: 9 for k in scoring.WEIGHTS}
        self.assertGreaterEqual(scoring.weighted_score(strong), 8.9)
        no_evidence = dict(strong, market_evidence=2)
        self.assertLessEqual(scoring.weighted_score(no_evidence), 6.9)
        risky = dict(strong, low_risk=2)
        self.assertLessEqual(scoring.weighted_score(risky), 6.0)
        self.assertIsNone(scoring.weighted_score({"problem_urgency": 9}))

    def test_rerank_picks_best_and_respects_exclusions(self):
        good = {k: 8 for k in scoring.WEIGHTS}
        better = {k: 9 for k in scoring.WEIGHTS}
        shortlist = [{"product_id": "1", "subscores": good, "recommendation": "TEST_SMALL"},
                     {"product_id": "2", "subscores": better, "recommendation": "TEST_SMALL"},
                     {"product_id": "9", "subscores": better, "recommendation": "TEST_SMALL"}]
        items, best = scoring.rerank(shortlist, {"1", "2"})
        self.assertEqual(best["product_id"], "2")
        self.assertEqual([i["product_id"] for i in items], ["2", "1"])
        _, best = scoring.rerank(shortlist, {"1", "2"}, excluded_ids={"2"})
        self.assertEqual(best["product_id"], "1")

    def test_extract_json_handles_fences_and_prose(self):
        self.assertEqual(scoring.extract_json('```json\n{"a": 1}\n```'), {"a": 1})
        self.assertEqual(scoring.extract_json('Here you go: {"a": 2} thanks'), {"a": 2})
        self.assertIsNone(scoring.extract_json("no json here"))

    def test_history_marker_regex(self):
        self.assertEqual(scoring.MARKER.findall("x <!-- product_id: 4482 --> y"), ["4482"])


class VideoPromptTests(unittest.TestCase):
    identity = {"product_type": "water pump", "silhouette": "short cylinder", "colors": ["blue body"],
                "visible_parts": ["body", "nozzle"], "uncertain_attributes": ["flow rate"]}

    def test_template_is_professional_and_valid(self):
        text = video.build_template_prompt({"title": "Mini Water Pump"}, self.identity)
        self.assertTrue(video.validate(text))
        for needle in ("IDENTITY LOCK", "NEGATIVE PROMPT", "SHORT VERSION", "9:16", "reference-image mode", "SHOT LIST"):
            self.assertIn(needle, text)

    def test_validate_rejects_simple_prompts(self):
        simple = "IMAGE ANALYSIS: a pump.\n\nONE FINAL VIDEO PROMPT: A nice video of the pump rotating. " * 3
        self.assertFalse(video.validate(simple))


class WorkflowWiringTests(unittest.TestCase):
    def test_campaign_workflow_uses_reference_photo_pipeline(self):
        workflow = read(".github", "workflows", "campaign_assets.yml")
        data = yaml.safe_load(workflow)
        names = [s.get("name", "") for s in data["jobs"]["prepare"]["steps"]]
        self.assertLess(names.index("Verify selected Pakistan Shop listing and download original photos"),
                        names.index("Pick the best real reference photo and write the product identity card"))
        self.assertIn("agents/product_reference.py", workflow)
        self.assertIn("Reference photo (upload this to your video tool)", workflow)
        self.assertIn("<!-- product_id:", workflow)
        self.assertIn("U2NET_HOME", workflow)

    def test_uploader_publishes_the_reference_photo(self):
        source = read("agents", "cloudinary_campaign_uploader.py")
        self.assertIn("product_data/reference_primary.jpg", source)

    def test_image_creator_uses_references_and_verifies_identity(self):
        source = read("agents", "image_campaign_creator.py")
        for needle in ("cloudflare_flux(", "gemini_image(", "_verify(", "tools.composite(", "identity_verified"):
            self.assertIn(needle, source)
        clients = read("agents", "ai_clients.py")
        self.assertIn("input_image_", clients)
        self.assertIn("flux-2-klein-9b", clients)

    def test_researcher_uses_prefilter_history_and_deep_dive(self):
        source = read("agents", "researcher.py")
        for needle in ("prefilter(", "history_exclusions(", "refine_selection(", "deep_dive_product(", "JUDGE_PROMPT"):
            self.assertIn(needle, source)
        discovery = read(".github", "workflows", "product_discovery.yml")
        self.assertIn("issues: read", discovery)


if __name__ == "__main__":
    unittest.main()
