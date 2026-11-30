"""Every sentence the engine writes by itself, in English, in one place so a reviewer can read them all.

Sentences about a particular disease, product or amendment live in the data files (data/*.json).
What is here is the glue: headlines, the recommendation, the next-steps timeline and notes. The
numbers in them always come from the rules, never from this file or from a language model.
"""
from __future__ import annotations

KISAN_CALL_CENTRE = "1800-180-1551"

PPE_LABELS = {
    "gloves": "Nitrile gloves (not cloth)",
    "mask": "Respirator mask (N95 or better)",
    "goggles": "Splash goggles",
    "coverall": "Full-sleeve coverall or apron",
    "boots": "Rubber boots",
    "cap": "Head cover",
}
PPE_ALL = ["gloves", "mask", "goggles", "coverall", "boots", "cap"]

TOXICITY = {
    "red": ("Extremely toxic (red)", "Red triangle. Highest hazard. Handle only with full protective gear and training."),
    "yellow": ("Highly toxic (yellow)", "Yellow triangle. Serious harm if swallowed, breathed in or spilled on the skin."),
    "blue": ("Moderately toxic (blue)", "Blue triangle. Harmful. Always wear protective gear and keep away from children and animals."),
    "green": ("Slightly toxic (green)", "Green triangle. Lowest hazard class, but it is still a pesticide. Protective gear is still needed."),
}

STORAGE = [
    "Keep it in the original labelled container, locked, away from food, feed and children.",
    "Store it in a dry, shaded, ventilated place.",
]
DISPOSAL = [
    "Rinse the empty pack three times, pour the rinse water into the spray tank, then puncture the pack.",
    "Never wash sprayers in ponds, wells or streams. Bury empty packs away from water or give them back to the dealer.",
]
FIRST_AID = [
    "Skin: take off soaked clothes and wash the skin with soap and plenty of water for 15 minutes.",
    "Eyes: rinse with clean running water for 15 minutes.",
    "Swallowed or feeling dizzy: do not make the person vomit. Call 108 and take the product label to the doctor.",
]
WARNINGS = [
    "Do not eat, drink, smoke or chew tobacco while mixing or spraying.",
    "Spray with the wind at your back. Do not spray when the wind is strong or when rain is expected within 6 hours.",
    "Keep children, pregnant women and animals out of the field until the re-entry time has passed.",
]


def compliance_note(crop: str) -> str:
    return (
        f"Use only a product that is registered in India for {crop} and for this problem, and follow its label. "
        "Check the registration number and expiry date before you buy, buy from a licensed dealer and keep the bill. "
        "If the label says something different from this advice, follow the label."
    )


def disclaimer(reviewed_by: str | None, reviewed_on: str | None) -> str:
    base = (
        "Always check with your local Krishi Vigyan Kendra (KVK) or agriculture officer before you spray, "
        "and read the product label. The label dose and waiting period always come first."
    )
    if reviewed_by:
        when = f" on {reviewed_on}" if reviewed_on else ""
        return f"This advice was checked by {reviewed_by}{when}. {base}"
    return (
        "This advice is a draft that follows general crop-protection guidance. It has not yet been checked by an "
        "agronomist. " + base
    )


# ----------------------------------------------------------------------------- headline


def headline(*, crop: str, disease: str | None, healthy: bool, tier: str | None, mismatch: str | None, has_leaf: bool) -> str:
    """``healthy`` is what the model's top answer says. An unsure healthy answer is not announced as 'healthy'."""
    if not has_leaf:
        return "Advice for your soil"
    if mismatch:
        return f"This photo looks like {mismatch}, not {crop}"
    if healthy:
        return f"We are not sure if your {crop} is healthy" if tier == "unsure" else f"Your {crop} looks healthy"
    if tier == "unsure" or disease is None:
        return f"We are not sure what is wrong with your {crop}"
    return f"Your {crop} has {disease}"


def summary(*, crop: str, disease: str | None, group_label: str | None, what: str | None, healthy: bool, tier: str | None, mismatch: str | None, has_leaf: bool, weak_class: bool = False) -> str:
    if not has_leaf:
        return "You did not add a leaf photo, so this advice is about your soil only. Add a leaf photo to also check the plant."
    if mismatch:
        return (
            f"You chose {crop}, but the photo looks like a {mismatch} leaf. We do not give spray advice when the crop does not match, "
            f"because the right product depends on the crop. Take a new photo of a {crop} leaf, or choose the right crop and try again."
        )
    if weak_class:
        if healthy:
            return (
                f"Our checker is often wrong about {crop} leaves that look healthy, so we cannot say your plant is healthy from one photo. "
                "Look at the plant yourself for spots, curling or insects, and show it to your agriculture officer if you are worried."
            )
        return (
            f"Our checker is often wrong about this problem on {crop} leaves, even when it looks sure. The closest match is shown below, "
            "but please do not buy a pesticide because of it. Show the plant to your agriculture officer first."
        )
    if healthy and tier == "unsure":
        return (
            "The photo is not clear enough for us to say that the plant is healthy. Take another photo in daylight, with one leaf filling the picture, "
            "and look at the plant yourself for spots, curling or insects."
        )
    if healthy:
        return (
            "We could not find any sign of disease on the leaf in the photo. A healthy crop does not need a spray: it only costs money and leaves residue. "
            "Keep looking at your plants every few days, because a single leaf does not show the whole field."
        )
    if tier == "unsure" or disease is None:
        return (
            "The photo is not clear enough for us to be sure. The closest match is shown below, but please do not buy a pesticide because of it. "
            "Show the plant to your agriculture officer first."
        )
    return f"This is {group_label}. {what}"


def recommendation_text(rec: str, *, recheck: int, has_chem: bool, fast: bool, needs_expert: bool, mismatch: bool) -> str:
    if rec == "monitor":
        return "Nothing to spray. Keep watching your crop every few days and follow the steps below."
    if rec == "soil_only":
        return "Follow the soil advice below, and add a leaf photo to check the plant too."
    if rec == "see_expert":
        if mismatch:
            return "Do not spray yet. Take a new photo of the right crop, or show the plant to your agriculture officer."
        if needs_expert:
            return (
                f"A spray cannot cure this. Please show it to your agriculture officer or KVK this week, "
                f"or call the Kisan Call Centre on {KISAN_CALL_CENTRE}."
            )
        return (
            f"Do not spray yet. Show the plant to your agriculture officer, or call the Kisan Call Centre on {KISAN_CALL_CENTRE}. "
            "Only buy a pesticide once you know the problem."
        )
    if rec == "remove_and_protect":
        return "There is no medicine for a virus. Remove the sick plants and keep the small insects down, to protect the healthy plants."
    if rec == "investigate":
        return "This looks like a nutrition or growing problem and not an infection. Find the cause first, with a soil test and a look at the roots, water and insects, before you spend money on sprays."
    if rec == "organic_first":
        tail = f" Use the chemical spray only if it is still spreading after {recheck} days." if has_chem else f" If it is still spreading after {recheck} days, ask your agriculture officer."
        return "Start with the organic steps today." + tail
    if rec == "combined":
        if has_chem:
            return "Spray today and repeat on schedule." + (" This problem spreads fast, so do not wait." if fast else " Do not wait for it to get worse.") + " You can choose the organic or the chemical option."
        return "Spray today with the organic option and repeat on schedule." + (" This problem spreads fast, so do not wait." if fast else "")
    if rec == "chemical_advised":
        return "A large part of your field is affected. The chemical spray is the surest way to stop it now. Do the organic steps as well to protect the new leaves."
    return ""


def chemical_note(reason: str | None, *, crop: str, disease: str | None) -> str | None:
    if reason is None:
        return None
    return {
        "healthy": "Your plant looks healthy, so no spray is needed. Spraying a healthy crop only adds cost and residue.",
        "no_diagnosis": "We only suggest a pesticide when we know the problem. Add a leaf photo to get one.",
        "low_confidence": "We are not sure enough about the problem to suggest a pesticide. A wrong spray costs money, can harm the crop and does not help. Check with your agriculture officer first.",
        "no_cure": f"No spray cures {disease or 'this problem'}. Follow the steps below to protect the healthy plants, and ask your agriculture officer.",
        "symptom_only": "This is a sign that has more than one cause, so we do not suggest a spray for it. Find the cause first.",
        "no_protocol": f"We do not have a safe spray recommendation for this problem on {crop} yet. Follow the general steps below and ask your KVK or agriculture officer.",
    }.get(reason)


def leafy_note(crop: str) -> str:
    return f"We do not suggest chemical sprays on {crop} because its leaves are picked and eaten every few days, and the waiting period would stop you picking for weeks."


# ----------------------------------------------------------------------------- steps


def when_for(day: int) -> str:
    if day <= 0:
        return "today"
    if day <= 4:
        return "day3"
    if day <= 10:
        return "day7"
    if day <= 20:
        return "day14"
    return "ongoing"


def steps(
    rec: str,
    *,
    first_cultural: str,
    agent_line: str | None,
    next_agent: str | None,
    agent_interval: int,
    chem_active: str | None,
    chem_interval: int | None,
    chem_max: int | None,
    chem_phi: int | None,
    safe_date: str | None,
    recheck: int,
    fruiting: bool,
    fast: bool,
    soil_confirmed: bool,
    has_soil_card: bool,
    watch: list[str],
    vector_chem: bool,
    needs_expert: bool,
    cultural_last: str | None,
    has_traps: bool,
) -> list[dict]:
    """The next-steps timeline. Each step is {when, dayOffset, title, detail}."""
    out: list[dict] = []

    def add(when: str, day: int, title: str, detail: str) -> None:
        out.append({"when": when, "day_offset": day, "title": title, "detail": detail})

    pick_first = " If you have ripe fruit, pick it before you spray." if fruiting else ""
    safe_line = f" If you spray today, the crop is safe to harvest from {safe_date}." if chem_active and safe_date else ""

    if rec == "monitor":
        add("today", 0, "No spray needed", "Your leaf looks healthy. Do not spray. It only costs money and leaves residue.")
        add("day3", 3, "Walk the field", "Look at the underside of the leaves too, and at the plants near the edges. Early signs show there first.")
        add("day7", 7, "Keep a simple routine", "Water at the base of the plants in the morning, keep weeds down and clean your tools when you move between plots.")
        add("day14", 14, "Check again", "Take a new leaf photo with CropWise in two weeks, or sooner if you see spots, curling or insects.")
    elif rec == "soil_only":
        add("today", 0, "Add a leaf photo", "Take a photo of one affected leaf in daylight to also check the plant.")
    elif rec == "see_expert":
        if needs_expert:
            add("today", 0, "Show it to an expert this week", f"Take clear photos and show them to your agriculture officer or KVK, or call the Kisan Call Centre on {KISAN_CALL_CENTRE}. {first_cultural}")
            add("day3", 3, "Stop it spreading", "Do not move soil, plants or tools from this part of the field to healthy parts. Wash boots and tools.")
        else:
            add("today", 0, "Do not buy a pesticide yet", f"We are not sure what this is. Take 3 clear photos (the whole plant, a close-up of a leaf and the underside of a leaf) and show them to your agriculture officer, or call the Kisan Call Centre on {KISAN_CALL_CENTRE}.")
            add("today", 0, "Keep the plants clean", "Pick off the leaves that are worst hit and bury or burn them. Do not work in the field when the leaves are wet.")
            add("day3", 3, "Take a new photo with CropWise", "Use one leaf in daylight, flat, with the spot in the middle. Do not stand in your own shadow, and keep the leaf in focus.")
        add("day7", 7, "Look at how it has changed", "Is it on more plants or higher up? Tell your agriculture officer. This helps to find the cause.")
    elif rec == "remove_and_protect":
        add("today", 0, "Remove sick plants and set traps", f"{first_cultural}" + (" Hang the sticky traps shown below, just above the plant tops." if has_traps else ""))
        if agent_line:
            add("today", 0, "Spray to keep the insects down", f"{agent_line} Spray the underside of the leaves.")
        if chem_active and vector_chem:
            add("today", 0, "If the insects are many, use the chemical option", f"The chemical option shown above kills the insects that spread the virus, but it will not cure plants that already have it. Use it only if the traps are full or the insects keep coming back.{safe_line}")
        add("day3", 3, "Check the traps and the plants", "Count the insects on the traps. If the number grows, spray again. Pull out any new plants that show the signs.")
        add("day7", 7, "Spray again", "Repeat the spray, and clear the weeds on the bunds and around the field, where the insects live.")
        add("day14", 14, "Check the whole field", "Walk the field and look for new plants with curled or mottled leaves. Remove them at once.")
        if cultural_last:
            add("ongoing", 30, "Next season", cultural_last)
    elif rec == "investigate":
        add("today", 0, "Look closely", f"{first_cultural}")
        if soil_confirmed:
            add("day3", 3, "Compare with your soil values", "You have already added your soil values. Compare the signs on the plant with the soil advice shown above.")
        else:
            add("day3", 3, "Get your soil tested", "Take the soil sample from the root zone of the affected plants and from a healthy part of the field. Do not buy any fertiliser or pesticide before you have the result.")
        add("day7", 7, "Take a new photo with CropWise", "Use one leaf in daylight. Compare it with today. Is it spreading to new leaves?")
        add("day14", 14, "Decide with the results", f"With the soil test and the new photo, show them to your agriculture officer or call the Kisan Call Centre on {KISAN_CALL_CENTRE}.")
    else:  # organic_first, combined, chemical_advised
        if rec == "organic_first":
            today_detail = f"{first_cultural} Then spray today. {agent_line or 'Start the organic option shown above.'}"
            title = "Clean up and start the organic spray"
        elif rec == "combined":
            choice = "Choose the organic or the chemical option shown above." if chem_active else (agent_line or "Start the organic option shown above.")
            today_detail = f"{first_cultural} Then spray today. {choice}{pick_first}{safe_line}"
            title = "Clean up and spray today"
        else:
            today_detail = (
                f"{first_cultural} Then spray the chemical option shown above today, after you have read the safety steps."
                f"{pick_first}{safe_line} Add the organic option as well, to protect the new leaves."
            )
            title = "Clean up and spray today"
        add("today", 0, title, today_detail)
        if recheck > 5:
            add("day3", 3, "Check the plants", "Look at the new leaves. If there are no new spots, it is slowing down. If there are, do not wait for the next spray.")
        both = bool(chem_active and agent_interval and rec in ("combined", "chemical_advised"))
        if both:
            day = min(agent_interval, chem_interval or agent_interval)
            add(when_for(day), day, "Spray again",
                f"Repeat the spray. Organic option: every {agent_interval} days. Chemical option: not sooner than {chem_interval} days, "
                f"and no more than {chem_max} sprays in a season, using a different product group each time.")
        elif chem_active and rec in ("combined", "chemical_advised") and chem_interval:
            add(when_for(chem_interval), chem_interval, "Spray again",
                f"Repeat the spray after {chem_interval} days if it is still spreading, and no more than {chem_max} sprays in a season, using a different product group each time.")
        elif agent_interval:
            day = min(agent_interval, 7) if fast else agent_interval
            switch = f" Use {next_agent} this time, so you switch between the options." if next_agent else ""
            add(when_for(day), day, f"Spray again after {day} days", f"Repeat the spray.{switch}")
        if rec == "organic_first":
            decide = (
                " If new spots are still appearing on new leaves, or more plants are affected, start the chemical option shown above, after you have read the safety steps."
                if chem_active
                else " If it is still spreading, call your agriculture officer or KVK."
            )
        else:
            decide = " If it is still spreading after this spray, call your agriculture officer or KVK. Do not keep spraying more and more."
        add(when_for(recheck), recheck, "Is it still spreading?", f"Look at the new leaves and at the plants nearby.{decide}")
        add("day14", 14, "Check again with CropWise", "Take a new leaf photo. If it looks healthy, stop spraying and keep watching for two more weeks. If not, show it to your agriculture officer.")
    out.sort(key=lambda s: s["day_offset"])
    return out


# ----------------------------------------------------------------------------- rationale


def rationale_diagnosis(*, name: str, confidence: float, tier: str, alt: str | None, alt_prob: float | None, weak_class: bool = False) -> str:
    pct = round(confidence * 100)
    base = f"The leaf photo matched {name} at {pct}% confidence."
    if weak_class:
        base += " The checker was confident, but it is often wrong about this one, so we do not base advice on it."
    elif tier == "unsure":
        base += " That is below the level where we are comfortable giving a spray advice."
    if alt and alt_prob is not None and alt_prob >= 0.10:
        base += f" The next closest match was {alt} ({round(alt_prob * 100)}%)."
    return base


def rationale_close_call(a: str, b: str) -> str:
    return f"The photo matches {a} and {b} almost equally. They need different treatment, so we do not suggest a spray until you know which it is."


def rationale_spread(spread: str) -> str:
    return {
        "few": "You told us only a few plants are affected, so we start with the gentler steps.",
        "some": "You told us a good part of the field is affected, so we do not suggest waiting.",
        "most": "You told us most of the field is affected, so we suggest the strongest option now.",
    }[spread]


def rationale_spread_unknown() -> str:
    return "We do not know how much of the field is affected. Tell us below, and the advice will change if needed."


def rationale_stage(stage: str, water_per_acre: float, pick_first: bool) -> str:
    name = {"vegetative": "Early growth", "flowering": "Flowering", "fruiting": "Fruiting"}[stage]
    extra = " Pick ripe fruit before spraying, because of the waiting period." if pick_first else ""
    return f"{name} stage: the spray volume is set to {round(water_per_acre)} litres per acre for the size of the plants.{extra}"


def soil_status_word(status: str) -> str:
    return {"deficient": "low", "excess": "high", "sufficient": "fine"}[status]


NUTRIENT_NAME = {
    "N": "Nitrogen (N)",
    "P": "Phosphorus (P)",
    "K": "Potassium (K)",
    "pH": "Soil pH",
    "EC": "Salinity (EC)",
    "OC": "Organic carbon (OC)",
}

STAGE_NAME = {"vegetative": "Early growth", "flowering": "Flowering", "fruiting": "Fruiting"}


def cost_note(amendment_total: float, soil_confirmed: bool) -> str:
    base = (
        "This is the cost of protecting the crop for this season only, at typical shop prices. Your prices will differ, "
        "so use it to compare the two options and not as a quote. It counts labour at about ₹450 per spray per acre. "
        "The organic cost is for the first option, sprayed 3 times, and the chemical cost is for the number of sprays shown."
    )
    if amendment_total > 0:
        base += f" Soil fixes are a separate, longer-term cost of about ₹{int(amendment_total):,} for your field."
    return base


def organic_usage(n_foliar: int) -> str | None:
    if n_foliar < 2:
        return None
    return "Use one of these at each spray and switch between them. Do not mix them in one tank unless the pack says you can."


def pick_ripe_warning() -> str:
    return "Pick all the ripe fruit before you spray. You cannot harvest for the waiting period afterwards."


def rotation_note(active_next: str, family: str) -> str:
    return f"For the next spray use {active_next} instead of this one. Using the same product again and again makes the disease get used to it. This product is a {family}."


def chem_why(active: str, label: str, family: str, vector: bool) -> str:
    if vector:
        return f"{active} kills the insects that spread this disease. It will not cure plants that already have it."
    return f"{active} is a standard choice against {label}. It is a {family}."

def rationale_reliability(*, name: str, crop: str, tier: str, precision: float, support: int) -> str:
    """Why the answer is capped. ``precision`` is measured on validation photos from the public datasets, not on farm photos."""
    right = int(precision * 100 // 5 * 5)  # round down to 5%, never overstate
    if tier == "low":
        return (
            f"In our tests on {crop} photos, when the checker named {name} it was right only about {right} times in 100. "
            "We therefore answer 'not sure' for it, however confident the checker looks."
        )
    few = f", and it was tested on only {support} photos of this kind" if support < 30 else ""
    return (
        f"In our tests on {crop} photos, when the checker named {name} it was right about {right} times in 100{few}. "
        "We therefore never say 'sure' for it."
    )


# ----------------------------------------------------------------------------- what the farmer told us


def days_word(n: int) -> str:
    return f"{n} day" + ("" if n == 1 else "s")


def note_harvest_fits(n: int, active: str, phi: int, wait: int = 0) -> str:
    if wait:
        return (f"You plan to pick in {days_word(n)}. {active} can be sprayed in {days_word(wait)} and needs {days_word(phi)} "
                "before picking, so it still fits.")
    return f"You plan to pick in {days_word(n)}. {active} needs {days_word(phi)} before picking, so it fits."


def note_harvest_blocks(n: int) -> str:
    return (
        f"You plan to pick in {days_word(n)}. Every chemical option for this needs a longer wait before picking, "
        "so we do not suggest one now. Pick first and then spray, or use the organic option, which needs no wait."
    )


def note_season_limit(active: str, used: int) -> str:
    return f"You have already sprayed {active} {used} times this season, the most that is allowed, so we do not suggest it again."


def note_rotated(last: str, days: int, chosen: str) -> str:
    return (
        f"Your last chemical spray was {last}, {days_word(days)} ago. We chose {chosen} from a different group, "
        "because the same group again and again lets the disease get used to it."
    )


def note_wait(last: str, days: int, wait_date: str) -> str:
    return f"Your last chemical spray ({last}) was only {days_word(days)} ago. Do not spray a chemical again before {wait_date}."


def note_earlier_phi(safe_date: str) -> str:
    return f"An earlier spray is still in its waiting period. Do not pick before {safe_date}."


def note_organic_failed() -> str:
    return "Your last organic spray did not stop it, so this time do not wait: spray today, with the organic or the chemical option."


def note_chemical_failed(names: str) -> str:
    return (
        f"Your last spray ({names}) did not stop it, so we do not suggest the same product or group again. "
        "If the next spray does not help either, show the plant to your agriculture officer: it may be a different problem."
    )


CALL_AFTER_FAILED = "The last spray did not help and it is still spreading"


def note_photos_disagree(n: int) -> str:
    return f"Your {n} photos did not all show the same problem, so this answer is less certain. Take the photos from leaves with the same signs."


OWN_PRODUCT = {
    "use_it": "You can use {name} for this. The dose below is for it. Follow the pack label if it says something different.",
    "repeat_group": "{name} is from the same group as your last spray. Use the product shown below this time, and keep {name} for a later spray.",
    "not_for_problem": "{name} is not a treatment for this problem, so it will not help. Do not spray it for this.",
    "not_for_crop": "{name} should not be used on {crop}. Do not spray it on this crop.",
    "season_limit": "You have already sprayed {name} the most times allowed this season. Do not use it again now.",
    "not_working": "{name} did not stop this last time, so do not use it again for this.",
    "harvest_soon": "{name} needs {phi} before picking, which is longer than the time to your next picking. Pick first, or use the organic option.",
    "not_needed": "Your plant looks healthy, so do not spray {name}. Keep it for when you need it.",
    "not_sure": "We are not sure what the problem is, so do not spray {name} yet. Ask your agriculture officer first.",
    "unknown": "We do not know this product, so we cannot say if it fits. Ask your agriculture officer or KVK.",
    "organic_only": "You farm organically, so we do not show chemical products. {name} is not part of this advice.",
}


def own_product_message(status: str, *, name: str, crop: str, phi_days: int | None) -> str:
    return OWN_PRODUCT[status].format(name=name, crop=crop, phi=days_word(phi_days or 0))


def chemical_note_history(reason: str, *, crop: str) -> str | None:
    return {
        "harvest_soon": "Every chemical option for this needs a longer wait before picking than the time to your next picking. Pick first, or use the organic option, which needs no wait.",
        "season_limit": f"You have already used the chemical options for this on {crop} the most times allowed this season. Use the organic option, and ask your agriculture officer before spraying more.",
        "not_working": "The chemical option did not stop this last time. Do not repeat it. Ask your agriculture officer which product to try, or whether it is a different problem.",
        "organic_only": "You farm organically, so only organic options are shown.",
    }.get(reason)


# ----------------------------------------------------------------------------- what is near the field


def nearby_warnings(nearby: set[str], active: str, hazards: set[str], reentry_hours: float, phi_days: int) -> list[str]:
    """Safety sentences for what the farmer says is near the field. Shown on the chemical card."""
    out: list[str] = []
    if "bees" in nearby:
        if "bees" in hazards:
            out.append(f"{active} is very toxic to bees. Do not spray it when the crop or the weeds around it are in flower, or when bees are flying. Spray late in the evening, and move bee boxes away if you can.")
        else:
            out.append("Bees are near your field. Spray late in the evening, when they are back in the box, and not on flowers.")
    if "water" in nearby:
        if "water" in hazards:
            out.append(f"{active} is toxic to fish and water life. Do not spray when the wind blows towards the water, and keep well away from it.")
        out.append("A pond, canal, well or stream is near your field. Never wash the sprayer or the empty packs in it, and do not pour left-over spray into it.")
    if "livestock" in nearby:
        out.append(f"Keep cattle, goats and poultry out of the sprayed field for {int(reentry_hours)} hours. Do not feed them leaves or grass from it for {days_word(phi_days)}, and never give them water used to rinse the sprayer.")
    return out


def note_hazard_swap(nearby_what: str, chosen: str, avoided: str) -> str:
    return f"{nearby_what} near your field, so we chose {chosen} ahead of {avoided}, which is more dangerous for them."


def note_organic_only() -> str:
    return "You farm organically, so we show only organic options. If it keeps spreading, ask your agriculture officer or KVK."
