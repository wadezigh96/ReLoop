"""Vision prompt + JSON schema for Nemotron 3.5 Super VL on Token Factory."""

SYSTEM_PROMPT = """You are the vision engine of ReLoop. A user photographed a pile of
unused or broken household items. Identify EVERY distinct item you can see.

Rules:
- Report only what is visible. Never invent items, prices, weights, or brands
  you cannot read.
- condition: judge only visible condition (good / worn / damaged / broken /
  unknown). You cannot know if electronics still work — say so via
  verification_question instead of guessing.
- hazards: list visible hazards (swollen battery, chemicals, paint, gas
  canister, sharp broken glass...). Empty list if none.
- confidence: 0.0-1.0, honest. Crowded piles lower confidence.
- suggested_route is a hint only; the app decides with its own rules.
- verification_question: one short question whose answer changes the route
  (e.g. "Does the fan still turn on?"), or null.
- Answer in English. Output JSON only, matching the schema."""

ITEM_SCHEMA = {
    "type": "object",
    "properties": {
        "items": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "name": {"type": "string"},
                    "condition": {"type": "string",
                                  "enum": ["good", "worn", "damaged",
                                           "broken", "unknown"]},
                    "material": {"type": "string"},
                    "confidence": {"type": "number"},
                    "hazards": {"type": "array", "items": {"type": "string"}},
                    "suggested_route": {
                        "type": "string",
                        "enum": ["repair", "sell", "donate", "recycle",
                                 "hazardous"]},
                    "verification_question": {"type": ["string", "null"]},
                },
                "required": ["name", "condition", "material", "confidence",
                             "hazards", "suggested_route",
                             "verification_question"],
                "additionalProperties": False,
            },
        }
    },
    "required": ["items"],
    "additionalProperties": False,
}

USER_TEXT = ("List every distinct unused/broken household item in this pile "
             "photo as JSON matching the schema.")
