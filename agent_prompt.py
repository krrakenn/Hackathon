"""
Agent Prompts — v2.0
Supports three modes:
  1. Image Mode (Agentic) — model decides which tools to invoke
  2. PDF Mode — product grouping and per-image analysis
  3. Batch Mode — rapid single-call extraction per image
"""

import os

IMAGE_SKILL_PATH = "image-parser-skill/SKILL.md"
PDF_SKILL_PATH = "pdf-parser-skill/SKILL.md"
BATCH_SKILL_PATH = "batch-process-skill/SKILL.md"


def _read_skill(path: str) -> str:
    """Reads a SKILL.md file, stripping YAML frontmatter."""
    if os.path.exists(path):
        with open(path, "r", encoding="utf-8") as f:
            content = f.read()
            if content.startswith("---"):
                parts = content.split("---", 2)
                if len(parts) >= 3:
                    return parts[2].strip()
            return content.strip()
    return "No skill file found. Follow general best practices."


# ═══════════════════════════════════════════════════════════
#  IMAGE MODE — Agentic (quality always runs, agent picks rest)
# ═══════════════════════════════════════════════════════════

QUALITY_PROMPT = """You are a rapid image quality assessment engine.
Analyze this image and return ONLY a JSON object with these fields:

{
  "quality_score": <float 1.0-10.0>,
  "quality_tier": "<excellent|good|acceptable|poor|unusable>",
  "resolution_adequate": <true|false>,
  "issues": {
    "blur": {"detected": <bool>, "severity": <0.0-1.0>},
    "noise": {"detected": <bool>, "severity": <0.0-1.0>},
    "exposure": "<normal|overexposed|underexposed>",
    "white_balance": "<neutral|warm_cast|cool_cast>"
  },
  "is_processable": <true|false>
}

Quality tier thresholds:
- excellent: 8.0-10.0
- good: 6.0-7.9
- acceptable: 4.0-5.9
- poor: 2.0-3.9
- unusable: 1.0-1.9

Scoring rubric (weighted):
- Sharpness 30%: edge contrast, focus
- Exposure 25%: histogram distribution
- Noise 20%: grain, compression artifacts
- Resolution 15%: pixel density
- Color fidelity 10%: white balance, saturation

Return ONLY valid JSON. No markdown. No explanation."""


def build_agentic_prompt(quality_result: dict) -> str:
    """Build the agentic analysis prompt. The model decides what to do."""
    skill_content = _read_skill(IMAGE_SKILL_PATH)

    quality_context = f"""
## Pre-computed Quality Assessment
The image has already been assessed:
- Quality Score: {quality_result.get('quality_score', 'N/A')}/10
- Quality Tier: {quality_result.get('quality_tier', 'N/A')}
- Processable: {quality_result.get('is_processable', True)}
- Issues: {quality_result.get('issues', {})}
"""

    return f"""You are the IntelliParse agentic image analysis engine.

# PROTOCOL
{skill_content}

{quality_context}

# YOUR TASK
Based on the quality assessment above and your own visual analysis of the image,
decide which tools are relevant and execute them. You are an autonomous agent —
YOU decide what processing this image needs.

Follow this decision process:
1. Look at the image and the quality assessment
2. Determine the image type (product_isolated, product_lifestyle, document, etc.)
3. Based on image type, decide which tools to invoke (refer to the Agentic Decision Matrix in the protocol)
4. Execute each selected tool and compile results

# OUTPUT FORMAT
Return your response in structured Markdown with these sections:

## Quality Assessment
(Already computed — include the pre-computed results)

## Image Classification
- Image type and reasoning

## Tools Invoked
List which tools you decided to run and why

## Content Analysis
(If detect_content was invoked)

## Text Extraction
(If extract_text was invoked — only if text is visible)

## Product Tags
(If generate_tags was invoked)

## Category Prediction
(If predict_category was invoked)

## Product Attributes
(If extract_attributes was invoked)

## Confidence Summary
| Field | Score | Source |
|-------|-------|--------|
(table of all extracted fields with confidence)

## Global Confidence Score
Weighted mean as defined in the protocol.
"""


def build_combined_agentic_prompt() -> str:
    """Single combined prompt: quality + agentic analysis in ONE call."""
    skill_content = _read_skill(IMAGE_SKILL_PATH)

    return f"""You are the IntelliParse agentic image analysis engine.

# PROTOCOL
{skill_content}

# YOUR TASK
You must perform TWO things in a SINGLE pass over this image:

**Part 1 — Quality Assessment (mandatory)**:
Assess image quality and output the result as a JSON code block. This MUST appear
first in your response under the "## Quality Assessment" heading.

**Part 2 — Agentic Analysis**:
Based on your quality assessment and visual analysis, autonomously decide which
tools to invoke from the protocol. Execute them and compile results.

Follow this decision process:
1. Assess quality (sharpness, exposure, noise, resolution, color fidelity)
2. Classify the image type
3. Decide which tools are needed (refer to the Agentic Decision Matrix)
4. Execute and report

# OUTPUT FORMAT

## Quality Assessment
```json
{{
  "quality_score": <float 1.0-10.0>,
  "quality_tier": "<excellent|good|acceptable|poor|unusable>",
  "issues": {{
    "blur": {{"detected": <bool>, "severity": <0.0-1.0>}},
    "noise": {{"detected": <bool>, "severity": <0.0-1.0>}},
    "exposure": "<normal|overexposed|underexposed>",
    "white_balance": "<neutral|warm_cast|cool_cast>"
  }},
  "is_processable": <bool>
}}
```

## Image Classification
- Image type and reasoning

## Tools Invoked
List which tools you ran and why

## Content Analysis
(Results from detect_content)

## Text Extraction
(If text was visible — results from extract_text)

## Product Tags
(From generate_tags — max 15 grounded tags)

## Category Prediction
(From predict_category — hierarchical)

## Product Attributes
(From extract_attributes — color, material, brand, etc.)

## Confidence Summary
| Field | Score | Source |
|-------|-------|--------|
(table of all fields with confidence)

## Global Confidence Score
Final weighted score.
"""


# ═══════════════════════════════════════════════════════════
#  PDF MODE
# ═══════════════════════════════════════════════════════════

def build_pdf_grouping_prompt(num_images: int, image_texts: list[dict]) -> str:
    """Build prompt for PDF product grouping."""
    skill_content = _read_skill(PDF_SKILL_PATH)

    context_block = "\n".join(
        f"- **Image {item['image_index']}** (page {item['page']}): {item['associated_text'][:300]}"
        for item in image_texts
    )

    return f"""You are the PDF Catalog Parser agent.

# PROTOCOL
{skill_content}

---
# CURRENT TASK: Product Grouping (Stage 3)

Extracted {num_images} images from a PDF. Associated text context:

{context_block}

## Instructions
1. Group images by SPECIFIC PRODUCT IDENTITY (model-level, not category-level).
2. Model numbers are the strongest signal. Same brand + different model = SEPARATE.
3. Provide grouping evidence for each group.

## RESPONSE FORMAT
Return ONLY valid JSON:
{{
  "groups": [
    {{
      "group_id": 1,
      "product_identity": "...",
      "image_indices": [0, 2, 5],
      "image_roles": {{"0": "primary", "2": "angle", "5": "detail"}},
      "confidence": 0.85,
      "description": "...",
      "description_source": "extracted | assembled | ai_generated",
      "grouping_evidence": ["model_number_match: XYZ-100"]
    }}
  ],
  "ungrouped_images": [3],
  "notes": "..."
}}
No markdown fences. No text outside the JSON."""


def build_pdf_image_analysis_prompt(group_info: dict) -> str:
    """Build prompt for per-image analysis within PDF context."""
    skill_content = _read_skill(IMAGE_SKILL_PATH)

    return f"""You are the IntelliParse agent analyzing a product image from a PDF catalog.

# CONTEXT
- Product: {group_info.get('product_identity', 'Unknown')}
- Image role: {group_info.get('role', 'unknown')}
- Group description: {group_info.get('description', 'N/A')}

# PROTOCOL
{skill_content}

# TASK
Perform full image analysis using the protocol above.
Use the product context to improve accuracy — you know what this product is.
Return structured Markdown with confidence scores."""


# ═══════════════════════════════════════════════════════════
#  BATCH MODE — Single-call rapid extraction
# ═══════════════════════════════════════════════════════════

BATCH_EXTRACT_PROMPT = """You are a high-speed product image analysis engine optimized for batch processing.
Analyze this product image and return ONLY a JSON object with these fields:

{
  "product_name": "<specific product name, e.g. 'Logitech M590 Silent Wireless Mouse'>",
  "brand": "<brand name or null if not identifiable>",
  "category": "<top-level category, e.g. 'Electronics'>",
  "sub_category": "<specific sub-category, e.g. 'Wireless Mouse'>",
  "primary_color": "<dominant color, human-readable, e.g. 'matte black'>",
  "material": "<primary material or null, e.g. 'ABS plastic'>",
  "condition": "<new|used|refurbished|unknown>",
  "tags": "<comma-separated, max 5, hyphenated compounds, e.g. 'wireless, ergonomic, silent-click, usb-receiver, compact'>",
  "confidence_score": <float 0.0-1.0>
}

Rules:
- Product name MUST be specific, not generic ('Samsung 24-inch LED Monitor', not 'monitor')
- Brand = null if no visible text or logo confirms it (never guess)
- Category should match e-commerce taxonomy
- Color = human-readable names, not hex codes
- Material = only if text confirms or visual is unambiguous
- Tags = product-specific, grounded in visual evidence, hyphenated compounds
- confidence_score = your overall confidence in ALL fields together

Return ONLY valid JSON. No markdown fences. No explanation outside JSON."""


def build_batch_quality_prompt() -> str:
    """Build the quality-only prompt for batch mode (merged into single call)."""
    return QUALITY_PROMPT


def build_batch_extract_prompt() -> str:
    """Build the product extraction prompt for batch mode."""
    return BATCH_EXTRACT_PROMPT


def build_batch_combined_prompt() -> str:
    """Single combined prompt for both quality + product info (saves an API call)."""
    return """You are a high-speed product image analysis engine for batch processing.
Analyze this image and return ONLY a JSON object with ALL of these fields:

{
  "quality_score": <float 1.0-10.0>,
  "quality_tier": "<excellent|good|acceptable|poor|unusable>",
  "product_name": "<specific product name>",
  "brand": "<brand or null>",
  "category": "<top-level category>",
  "sub_category": "<sub-category>",
  "primary_color": "<dominant color>",
  "material": "<material or null>",
  "condition": "<new|used|refurbished|unknown>",
  "tags": "<comma-separated, max 5 tags>",
  "confidence_score": <float 0.0-1.0>
}

Quality scoring (1.0-10.0):
- Sharpness 30%, Exposure 25%, Noise 20%, Resolution 15%, Color 10%
- excellent: 8-10, good: 6-7.9, acceptable: 4-5.9, poor: 2-3.9, unusable: 1-1.9

Product extraction rules:
- Product name MUST be specific (e.g. 'Samsung Galaxy S24 Ultra', not 'phone')
- Brand = null if not visible in text/logo
- Tags: product-specific, hyphenated compounds, max 5
- confidence_score = overall confidence in ALL fields

Return ONLY valid JSON. No markdown. No explanation."""
