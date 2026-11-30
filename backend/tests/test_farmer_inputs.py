"""What the farmer can tell the engine besides the photos: earlier sprays (and whether they worked), the next picking,
the sprayer size, a product already at home, and several photos. Run from backend/:
    ../ml/.venv/bin/python -m unittest discover -s tests -v
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from cropwise_api.advisory.products import catalog, identify, load as load_products, match_name, validate as validate_products  # noqa: E402
from test_advisory import KB, SOIL, advise, analysis  # noqa: E402

LATE_BLIGHT = ("potato", "potato_late_blight")
EARLY_BLIGHT = ("tomato", "tomato_early_blight")


def chem(cid: str, days_ago: int, outcome: str | None = None) -> dict:
    return {"chemical_id": cid, "kind": "chemical", "days_ago": days_ago, "outcome": outcome}


def organic(days_ago: int, outcome: str | None = None) -> dict:
    return {"chemical_id": None, "kind": "organic", "days_ago": days_ago, "outcome": outcome}


class NoInputTests(unittest.TestCase):
    def test_nothing_changes_without_farmer_input(self) -> None:
        a = advise(analysis(*EARLY_BLIGHT))
        self.assertEqual(a.plan_notes, [])
        self.assertIsNone(a.own_product)
        self.assertEqual(a.chemical.tank.tank_size_l, 16)
        self.assertIsNone(a.chemical.wait_until)
        self.assertEqual(a.chemical.resistance_code, "FRAC M03")


class HarvestTests(unittest.TestCase):
    def test_a_close_harvest_picks_a_product_with_a_shorter_wait(self) -> None:
        # late blight: metalaxyl+mancozeb (14 days) is the first choice; mancozeb (7 days) fits a picking in 10 days
        first = advise(analysis(*LATE_BLIGHT))
        self.assertEqual(first.chemical.phi_days, 14)
        a = advise(analysis(*LATE_BLIGHT), harvest_in_days=10)
        self.assertEqual(a.chemical.active_ingredient, "Mancozeb 75% WP")
        self.assertLessEqual(a.chemical.phi_days, 10)
        self.assertTrue(any("pick in 10 days" in n for n in a.plan_notes))

    def test_no_chemical_when_every_option_needs_a_longer_wait(self) -> None:
        a = advise(analysis(*EARLY_BLIGHT), harvest_in_days=3, spread="most")
        self.assertIsNone(a.chemical)
        self.assertEqual(a.chemical_unavailable_reason, "harvest_soon")
        self.assertEqual(a.recommendation, "combined")  # organic today instead of "chemical advised"
        self.assertTrue(a.organic.agents)
        self.assertIn("Pick first", a.chemical_note)


class SprayHistoryTests(unittest.TestCase):
    def test_a_single_site_group_is_not_sprayed_back_to_back(self) -> None:
        a = advise(analysis(*LATE_BLIGHT), sprays=[chem("metalaxyl_mancozeb", 12)])
        self.assertNotIn("Metalaxyl", a.chemical.active_ingredient)
        self.assertTrue(any("different group" in n for n in a.plan_notes))

    def test_multi_site_products_may_follow_each_other(self) -> None:
        a = advise(analysis(*EARLY_BLIGHT), sprays=[chem("mancozeb", 12)])
        self.assertEqual(a.chemical.active_ingredient, "Mancozeb 75% WP")

    def test_the_season_limit_counts_earlier_sprays(self) -> None:
        sprays = [chem("mancozeb", 40), chem("mancozeb", 30), chem("mancozeb", 15)]
        a = advise(analysis(*EARLY_BLIGHT), sprays=sprays)
        self.assertNotIn("Mancozeb", a.chemical.active_ingredient)
        self.assertTrue(any("3 times this season" in n for n in a.plan_notes))

    def test_last_season_does_not_count(self) -> None:
        sprays = [chem("mancozeb", 300), chem("mancozeb", 290), chem("mancozeb", 280)]
        a = advise(analysis(*EARLY_BLIGHT), sprays=sprays)
        self.assertEqual(a.chemical.active_ingredient, "Mancozeb 75% WP")
        self.assertEqual(a.sprays_used, 0)

    def test_a_recent_spray_sets_the_earliest_next_spray_and_the_safe_day(self) -> None:
        a = advise(analysis(*EARLY_BLIGHT), sprays=[chem("copper_oxychloride", 4)])
        self.assertEqual(a.chemical.wait_until, "2026-06-07")  # copper: 10-day interval, sprayed 4 days ago
        self.assertTrue(any(s.title == "Earliest day for a chemical spray" for s in a.steps))
        late = advise(analysis(*EARLY_BLIGHT), sprays=[chem("propiconazole", 2)])  # 14-day wait still running
        # propiconazole 2 days ago: no chemical before 13 June (14-day interval), so mancozeb then is safe from 20 June
        self.assertEqual(late.chemical.wait_until, "2026-06-13")
        self.assertEqual(late.chemical.safe_harvest_date, "2026-06-20")
        self.assertTrue(any("waiting period" in n for n in late.plan_notes))  # and its own 14-day wait is still running

    def test_the_wait_before_the_next_spray_counts_against_the_picking_date(self) -> None:
        # copper 4 days ago: next chemical in 6 days; mancozeb then needs 7 more, 13 in all
        self.assertIsNone(advise(analysis(*EARLY_BLIGHT), sprays=[chem("copper_oxychloride", 4)], harvest_in_days=10).chemical)
        fits = advise(analysis(*EARLY_BLIGHT), sprays=[chem("copper_oxychloride", 4)], harvest_in_days=14)
        self.assertEqual(fits.chemical.safe_harvest_date, "2026-06-14")
        self.assertTrue(any("can be sprayed in 6 days" in n for n in fits.plan_notes))

    def test_organic_that_did_not_work_means_spray_today(self) -> None:
        base = advise(analysis(*EARLY_BLIGHT))
        self.assertEqual(base.recommendation, "organic_first")
        a = advise(analysis(*EARLY_BLIGHT), sprays=[organic(7, "same")])
        self.assertEqual(a.recommendation, "combined")
        self.assertEqual(a.urgency, "high")

    def test_a_chemical_that_did_not_work_is_not_repeated(self) -> None:
        a = advise(analysis(*EARLY_BLIGHT), sprays=[chem("mancozeb", 8, "worse")])
        self.assertNotIn("Mancozeb", a.chemical.active_ingredient)
        self.assertEqual(a.call_expert_if[0], "The last spray did not help and it is still spreading")

    def test_the_reason_given_is_the_one_the_farmer_can_act_on(self) -> None:
        # mancozeb failed; copper and chlorothalonil need 3 more days of waiting + 7 of PHI > a picking in 7 days
        a = advise(analysis(*EARLY_BLIGHT), sprays=[chem("mancozeb", 7, "same")], harvest_in_days=7)
        self.assertIsNone(a.chemical)
        self.assertEqual(a.chemical_unavailable_reason, "harvest_soon")

    def test_history_never_unlocks_a_chemical_when_unsure(self) -> None:
        a = advise(analysis(*EARLY_BLIGHT, conf=0.5), sprays=[organic(7, "worse")], own_product="mancozeb")
        self.assertIsNone(a.chemical)
        self.assertEqual(a.own_product.status, "not_sure")


class OrganicOnlyTests(unittest.TestCase):
    def test_no_chemical_is_shown_and_the_advice_still_says_what_to_do(self) -> None:
        a = advise(analysis(*LATE_BLIGHT), organic_only=True, spread="most")
        self.assertIsNone(a.chemical)
        self.assertEqual(a.chemical_unavailable_reason, "organic_only")
        self.assertTrue(a.organic.agents)
        self.assertEqual(a.recommendation, "combined")  # spray today with the organic option, no "chemical advised"
        self.assertTrue(any("farm organically" in n for n in a.plan_notes))
        self.assertNotIn("chemical spray", a.recommendation_text.lower())

    def test_off_by_default(self) -> None:
        self.assertIsNotNone(advise(analysis(*LATE_BLIGHT)).chemical)

    def test_an_own_chemical_is_not_used(self) -> None:
        a = advise(analysis(*EARLY_BLIGHT), organic_only=True, own_product="mancozeb")
        self.assertEqual(a.own_product.status, "organic_only")

    def test_it_never_hides_a_healthy_or_unsure_answer(self) -> None:
        self.assertEqual(advise(analysis("tomato", None), organic_only=True, own_product="mancozeb").own_product.status, "not_needed")
        self.assertEqual(advise(analysis(*EARLY_BLIGHT, conf=0.5), organic_only=True).chemical_unavailable_reason, "low_confidence")


class NearbyTests(unittest.TestCase):
    MITE = ("tomato", "tomato_spider_mites_two_spotted_spider_mite")

    def test_bees_make_the_engine_prefer_a_product_that_is_safe_for_them(self) -> None:
        plain = advise(analysis(*self.MITE))
        self.assertIn("Abamectin", plain.chemical.active_ingredient)
        a = advise(analysis(*self.MITE), nearby=["bees"])
        self.assertIn("Sulphur", a.chemical.active_ingredient)
        self.assertTrue(any("Bees are" in n and "ahead of" in n for n in a.plan_notes))

    def test_a_dangerous_product_is_kept_when_there_is_no_alternative_but_warns(self) -> None:
        a = advise(analysis("tomato", "tomato_tomato_yellow_leaf_curl_virus"), nearby=["bees", "water"])
        self.assertIn("Thiamethoxam", a.chemical.active_ingredient)
        self.assertTrue(any("very toxic to bees" in w for w in a.chemical.nearby_warnings))
        self.assertTrue(any("fish and water life" in w for w in a.chemical.nearby_warnings))
        self.assertTrue(set(a.chemical.nearby_warnings) <= set(a.chemical.warnings))

    def test_animals_get_the_reentry_and_feeding_wait(self) -> None:
        a = advise(analysis(*EARLY_BLIGHT), nearby=["livestock"])
        (w,) = a.chemical.nearby_warnings
        self.assertIn("24 hours", w)
        self.assertIn("7 days", w)

    def test_nothing_near_means_no_extra_warnings(self) -> None:
        self.assertEqual(advise(analysis(*EARLY_BLIGHT)).chemical.nearby_warnings, [])


class InputsListTests(unittest.TestCase):
    def used(self, a) -> dict:
        return {i.id: i.used for i in a.inputs}

    def test_lists_every_input_and_marks_what_was_used(self) -> None:
        a = advise(analysis(*EARLY_BLIGHT))
        u = self.used(a)
        self.assertEqual(len(a.inputs), 12)
        self.assertTrue(u["crop"] and u["stage"] and u["area"] and u["leaf_photo"])
        self.assertFalse(any(u[k] for k in ("spread", "soil", "sprays", "harvest", "own_product", "tank", "organic_only", "nearby")))

    def test_marks_the_extras_that_were_given(self) -> None:
        a = advise(analysis(*EARLY_BLIGHT, soil=SOIL, confirmed=True), spread="some", harvest_in_days=14, tank_l=20,
                   sprays=[chem("mancozeb", 5)], own_product="chlorothalonil", organic_only=False, nearby=["water"])
        u = self.used(a)
        self.assertTrue(all(u[k] for k in ("spread", "soil", "sprays", "harvest", "own_product", "tank", "nearby")))
        self.assertFalse(u["organic_only"])
        self.assertEqual({i.id: i.value for i in a.inputs}["sprays"], "1")

    def test_an_unconfirmed_soil_card_is_not_used(self) -> None:
        a = advise(analysis(*EARLY_BLIGHT, soil=SOIL, confirmed=False))
        soil = next(i for i in a.inputs if i.id == "soil")
        self.assertEqual((soil.used, soil.value), (False, "unconfirmed"))

    def test_no_leaf_photo_means_it_was_not_used(self) -> None:
        self.assertFalse(self.used(advise(analysis("tomato", None, leaf=False, soil=SOIL, confirmed=True)))["leaf_photo"])


class OwnProductTests(unittest.TestCase):
    def test_a_suitable_product_at_home_is_used(self) -> None:
        a = advise(analysis(*EARLY_BLIGHT), own_product="chlorothalonil")
        self.assertEqual(a.chemical.active_ingredient, "Chlorothalonil 75% WP")
        self.assertEqual(a.own_product.status, "use_it")

    def test_a_product_for_another_problem_is_refused(self) -> None:
        a = advise(analysis(*EARLY_BLIGHT), own_product="thiamethoxam")
        self.assertEqual(a.own_product.status, "not_for_problem")
        self.assertEqual(a.chemical.active_ingredient, "Mancozeb 75% WP")

    def test_a_product_not_for_this_crop_is_refused(self) -> None:
        a = advise(analysis("guava", "guava_red_rust"), own_product="mancozeb")
        self.assertEqual(a.own_product.status, "not_for_crop")
        self.assertNotIn("Mancozeb", a.chemical.active_ingredient)

    def test_a_healthy_plant_needs_nothing(self) -> None:
        a = advise(analysis("tomato", None), own_product="mancozeb")
        self.assertEqual(a.own_product.status, "not_needed")
        self.assertIsNone(a.chemical)

    def test_the_pack_must_also_fit_the_harvest(self) -> None:
        a = advise(analysis(*LATE_BLIGHT), own_product="metalaxyl_mancozeb", harvest_in_days=7)
        self.assertEqual(a.own_product.status, "harvest_soon")


class TankAndPhotoTests(unittest.TestCase):
    def test_tank_mix_follows_the_sprayer(self) -> None:
        a = advise(analysis(*EARLY_BLIGHT), tank_l=20)
        self.assertEqual(a.chemical.tank.tank_size_l, 20)
        self.assertEqual(a.chemical.tank.dose_per_tank.value, 40)  # 2 g per litre
        self.assertEqual(a.chemical.tank.tank_count, 20)  # 2 acres x 200 L = 400 L

    def test_photos_that_disagree_are_never_sure(self) -> None:
        a = analysis(*EARLY_BLIGHT, conf=0.97)
        self.assertEqual(advise(a).confidence_tier, "sure")
        a["diagnosis"].update(photoCount=3, photosAgree=False)
        b = advise(a)
        self.assertEqual(b.confidence_tier, "likely")
        self.assertTrue(any("3 photos" in n for n in b.plan_notes))


class ProductMatchTests(unittest.TestCase):
    def test_products_file_is_consistent(self) -> None:
        self.assertEqual(validate_products(load_products(), KB), [])

    def test_matched_on_the_active_ingredient(self) -> None:
        self.assertEqual(identify("INDOFIL M-45  Mancozeb 75% W.P.", "tomato").chemical_id, "mancozeb")
        self.assertEqual(identify("Metalaxyl 8% + Mancozeb 64% WP", "potato").chemical_id, "metalaxyl_mancozeb")
        self.assertEqual(identify("Mancozab 75% WP", "tomato").status, "matched")  # one OCR slip

    def test_a_different_strength_is_flagged(self) -> None:
        r = identify("Metalaxyl-M 4% + Mancozeb 64% WP", "potato")
        self.assertEqual((r.status, r.chemical_id), ("strength_differs", "metalaxyl_mancozeb"))

    def test_a_mix_with_an_unknown_active_is_not_matched_to_one_part(self) -> None:
        self.assertEqual(identify("Carbendazim 12% + Mancozeb 63% WP", "tomato").status, "not_listed")

    def test_banned_and_restricted(self) -> None:
        self.assertEqual(identify("Endosulfan 35% EC", "tomato").status, "banned")
        self.assertEqual(identify("Monocrotophos 36% SL", "okra").status, "restricted")
        self.assertEqual(identify("Dimethoate 30% EC", "grape").status, "restricted")
        self.assertEqual(identify("Dimethoate 30% EC", "okra").status, "not_listed")  # cooked before eating
        self.assertEqual(identify("Mancozeb 75% WP", "guava").status, "restricted")

    def test_nothing_found(self) -> None:
        self.assertEqual(identify("Keep away from children", "tomato").status, "unreadable")

    def test_names_the_app_stores_map_back(self) -> None:
        for item in catalog():
            self.assertEqual(match_name(item["name"]), item["id"])
        self.assertIsNone(match_name("Neem oil (1500 ppm azadirachtin)"))


if __name__ == "__main__":
    unittest.main()
