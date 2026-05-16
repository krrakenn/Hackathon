"""
IntelliParse — Flask Backend v2.0
Three modes: Image (Agentic), PDF (Catalog), Batch (CSV).
Quality scoring always runs first. Agent decides remaining tools.
"""

import re
import os
import io
import json
import csv
import base64
import uuid
import traceback
import concurrent.futures
import requests as http_requests
from pathlib import Path

from flask import Flask, request, jsonify, render_template, make_response, send_from_directory
from dotenv import load_dotenv
from PIL import Image
from google import genai
from google.genai import types

from agent_prompt import (
    build_combined_agentic_prompt,
    build_pdf_grouping_prompt, build_pdf_image_analysis_prompt,
    build_batch_combined_prompt,
)

load_dotenv()

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 16 * 1024 * 1024

UPLOAD_DIR = Path("uploads")
OUTPUT_DIR = Path("outputs")
UPLOAD_DIR.mkdir(exist_ok=True)
OUTPUT_DIR.mkdir(exist_ok=True)

# ── Gemini ────────────────────────────────────────────────
MODEL_ID = "gemini-2.5-flash"
_gemini_client = None


def get_gemini_client():
    global _gemini_client
    if _gemini_client is None:
        api_key = os.getenv("GEMINI_API_KEY")
        if not api_key:
            raise ValueError("GEMINI_API_KEY not set in .env file")
        _gemini_client = genai.Client(api_key=api_key)
    return _gemini_client


def call_gemini(prompt: str, image_bytes: bytes = None, mime_type: str = "image/png"):
    parts = []
    if image_bytes:
        parts.append(types.Part.from_bytes(data=image_bytes, mime_type=mime_type))
    parts.append(types.Part.from_text(text=prompt))
    response = get_gemini_client().models.generate_content(
        model=MODEL_ID,
        contents=[types.Content(role="user", parts=parts)],
        config=types.GenerateContentConfig(temperature=0.2, max_output_tokens=8192),
    )
    return response.text


def call_gemini_json(prompt: str, image_bytes: bytes = None, mime_type: str = "image/png"):
    """Call Gemini and parse the JSON response."""
    raw = call_gemini(prompt, image_bytes, mime_type)
    raw = raw.strip()
    if raw.startswith("```"):
        raw = raw.split("\n", 1)[1] if "\n" in raw else raw
        if raw.endswith("```"):
            raw = raw[:-3]
        raw = raw.strip()
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        return {"_raw": raw, "_parse_error": True}


# ── Background removal ───────────────────────────────────
_rembg_session = None


def get_rembg_session():
    global _rembg_session
    if _rembg_session is None:
        from rembg import new_session
        _rembg_session = new_session("u2netp")
    return _rembg_session


def remove_background(image_path: str) -> str:
    from rembg import remove
    inp = Image.open(image_path).convert("RGBA")
    out = remove(inp, session=get_rembg_session())
    out_path = OUTPUT_DIR / f"bg_removed_{uuid.uuid4().hex[:8]}.png"
    out.save(str(out_path))
    return str(out_path)


# ── PDF extraction ───────────────────────────────────────

def extract_images_from_pdf(pdf_path: str) -> list[dict]:
    import fitz
    doc = fitz.open(pdf_path)
    if doc.page_count > 10:
        raise ValueError(f"PDF has {doc.page_count} pages. Maximum allowed is 10.")

    extracted = []
    seen_hashes = set()
    img_index = 0

    for page_num in range(doc.page_count):
        page = doc[page_num]
        page_text = page.get_text("text").strip()
        for img_info in page.get_images(full=True):
            xref = img_info[0]
            base_image = doc.extract_image(xref)
            if not base_image:
                continue
            image_bytes = base_image["image"]
            ext = base_image["ext"]
            w = base_image.get("width", 0)
            h = base_image.get("height", 0)
            if w < 100 or h < 100:
                continue
            img_hash = hash(image_bytes)
            if img_hash in seen_hashes:
                continue
            seen_hashes.add(img_hash)
            img_filename = f"pdf_img_{uuid.uuid4().hex[:8]}.{ext}"
            img_path = OUTPUT_DIR / img_filename
            with open(str(img_path), "wb") as f:
                f.write(image_bytes)
            extracted.append({
                "index": img_index, "page": page_num + 1,
                "path": str(img_path), "filename": img_filename,
                "ext": ext, "width": w, "height": h,
                "associated_text": page_text[:500],
                "image_bytes": image_bytes,
            })
            img_index += 1
    doc.close()
    return extracted


# ══════════════════════════════════════════════════════════
#  ROUTES
# ══════════════════════════════════════════════════════════

@app.route("/")
def index():
    response = make_response(render_template("index.html"))
    response.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
    response.headers["Pragma"] = "no-cache"
    response.headers["Expires"] = "0"
    return response


# ── Quality JSON extraction from combined response ───────

def _extract_quality_json(analysis_text: str) -> dict:
    """Extract the quality assessment JSON from the combined analysis markdown."""
    # Try to find a JSON block after "Quality Assessment" heading
    patterns = [
        r'```json\s*(\{[^`]*?"quality_score"[^`]*?\})\s*```',
        r'```\s*(\{[^`]*?"quality_score"[^`]*?\})\s*```',
        r'(\{[^{}]*?"quality_score"\s*:\s*[\d.]+[^{}]*?"quality_tier"\s*:\s*"[^"]*"[^{}]*\})',
    ]
    for pattern in patterns:
        match = re.search(pattern, analysis_text, re.DOTALL)
        if match:
            try:
                return json.loads(match.group(1))
            except json.JSONDecodeError:
                continue

    # Fallback: try to extract score from text
    score_match = re.search(r'quality.?score[:\s]*(\d+\.?\d*)', analysis_text, re.IGNORECASE)
    tier_match = re.search(r'quality.?tier[:\s]*["\']?(\w+)', analysis_text, re.IGNORECASE)
    return {
        "quality_score": float(score_match.group(1)) if score_match else 5.0,
        "quality_tier": tier_match.group(1).lower() if tier_match else "unknown",
        "issues": {},
        "is_processable": True,
    }


# ── IMAGE MODE (Agentic) ─────────────────────────────────

@app.route("/api/analyze", methods=["POST"])
def analyze():
    if "image" not in request.files:
        return jsonify({"error": "No image provided"}), 400
    file = request.files["image"]
    ext = Path(file.filename).suffix or ".png"
    filename = f"{uuid.uuid4().hex[:12]}{ext}"
    filepath = UPLOAD_DIR / filename
    file.save(str(filepath))

    with open(str(filepath), "rb") as f:
        image_bytes = f.read()
    mime_map = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp"}
    mime_type = mime_map.get(ext.lower(), "image/png")

    try:
        # Single combined prompt: quality + full agentic analysis in ONE call
        from agent_prompt import build_combined_agentic_prompt
        combined_prompt = build_combined_agentic_prompt()

        # Run Gemini analysis and BG removal IN PARALLEL
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as executor:
            gemini_future = executor.submit(call_gemini, combined_prompt, image_bytes, mime_type)
            bg_future = executor.submit(remove_background, str(filepath))

            # Get analysis (this is the only Gemini call now)
            analysis = gemini_future.result()

            # Get BG removal result
            bg_removed_b64 = None
            try:
                bg_path = bg_future.result()
                with open(bg_path, "rb") as f:
                    bg_removed_b64 = base64.b64encode(f.read()).decode("utf-8")
            except Exception:
                traceback.print_exc()

        # Parse quality JSON from the analysis markdown
        quality_result = _extract_quality_json(analysis)

        with open(str(filepath), "rb") as f:
            original_b64 = base64.b64encode(f.read()).decode("utf-8")

        return jsonify({
            "success": True,
            "quality": quality_result,
            "analysis": analysis,
            "original_image": original_b64,
            "bg_removed_image": bg_removed_b64,
            "filename": filename,
        })

    except Exception as e:
        traceback.print_exc()
        return jsonify({"error": str(e)}), 500


# ── PDF MODE ─────────────────────────────────────────────

@app.route("/api/pdf/analyze", methods=["POST"])
def analyze_pdf():
    if "pdf" not in request.files:
        return jsonify({"error": "No PDF provided"}), 400
    file = request.files["pdf"]
    pdf_operations = json.loads(request.form.get("operations", "[]"))
    if not pdf_operations:
        return jsonify({"error": "No operations selected"}), 400

    filename = f"{uuid.uuid4().hex[:12]}.pdf"
    filepath = UPLOAD_DIR / filename
    file.save(str(filepath))

    try:
        extracted_images = extract_images_from_pdf(str(filepath))
        if not extracted_images:
            return jsonify({"error": "No product images found in PDF (min 100x100px)"}), 400

        images_b64 = []
        for img in extracted_images:
            b64 = base64.b64encode(img["image_bytes"]).decode("utf-8")
            mime = f"image/{img['ext']}" if img["ext"] != "jpg" else "image/jpeg"
            images_b64.append({
                "index": img["index"], "page": img["page"],
                "width": img["width"], "height": img["height"],
                "data": b64, "mime": mime, "filename": img["filename"],
            })

        result = {"success": True, "total_images": len(extracted_images), "images": images_b64}

        if "group_products" in pdf_operations:
            image_texts = [{"image_index": img["index"], "page": img["page"],
                            "associated_text": img["associated_text"]} for img in extracted_images]
            grouping_prompt = build_pdf_grouping_prompt(len(extracted_images), image_texts)
            parts = []
            for img in extracted_images:
                mime = f"image/{img['ext']}" if img["ext"] != "jpg" else "image/jpeg"
                parts.append(types.Part.from_bytes(data=img["image_bytes"], mime_type=mime))
            parts.append(types.Part.from_text(text=grouping_prompt))
            response = get_gemini_client().models.generate_content(
                model=MODEL_ID,
                contents=[types.Content(role="user", parts=parts)],
                config=types.GenerateContentConfig(temperature=0.2, max_output_tokens=8192),
            )
            raw_text = response.text.strip()
            if raw_text.startswith("```"):
                raw_text = raw_text.split("\n", 1)[1] if "\n" in raw_text else raw_text
                if raw_text.endswith("```"):
                    raw_text = raw_text[:-3]
                raw_text = raw_text.strip()
            try:
                grouping = json.loads(raw_text)
            except json.JSONDecodeError:
                grouping = {"raw_response": raw_text, "parse_error": True}
            result["grouping"] = grouping

        if "image_processing" in pdf_operations:
            per_image_results = []
            for img in extracted_images:
                try:
                    group_info = {}
                    if "grouping" in result and not result["grouping"].get("parse_error"):
                        for group in result["grouping"].get("groups", []):
                            if img["index"] in group.get("image_indices", []):
                                roles = group.get("image_roles", {})
                                group_info = {
                                    "product_identity": group.get("product_identity", "Unknown"),
                                    "role": roles.get(str(img["index"]), "unknown"),
                                    "description": group.get("description", ""),
                                }
                                break
                    prompt = build_pdf_image_analysis_prompt(group_info) if group_info else build_combined_agentic_prompt()
                    mime = f"image/{img['ext']}" if img["ext"] != "jpg" else "image/jpeg"
                    analysis = call_gemini(prompt, img["image_bytes"], mime)
                    per_image_results.append({"image_index": img["index"], "analysis": analysis})
                except Exception as e:
                    per_image_results.append({"image_index": img["index"], "error": str(e)})
            result["image_analyses"] = per_image_results

        return jsonify(result)

    except ValueError as e:
        return jsonify({"error": str(e)}), 400
    except Exception as e:
        traceback.print_exc()
        return jsonify({"error": str(e)}), 500


# ── BATCH MODE ───────────────────────────────────────────

@app.route("/api/batch/process", methods=["POST"])
def batch_process():
    if "csv" not in request.files:
        return jsonify({"error": "No CSV file provided"}), 400

    file = request.files["csv"]
    try:
        content = file.read().decode("utf-8")
        reader = csv.DictReader(io.StringIO(content))

        # Find URL column
        fieldnames = reader.fieldnames or []
        url_col = None
        for candidate in ["image_url", "url", "img_url", "link", "image_link"]:
            if candidate in [f.lower().strip() for f in fieldnames]:
                url_col = fieldnames[[f.lower().strip() for f in fieldnames].index(candidate)]
                break
        if url_col is None and fieldnames:
            url_col = fieldnames[0]
        if url_col is None:
            return jsonify({"error": "CSV has no recognizable URL column"}), 400

        rows = list(reader)
        if len(rows) > 100:
            return jsonify({"error": f"CSV has {len(rows)} rows. Maximum is 100."}), 400
        if len(rows) == 0:
            return jsonify({"error": "CSV is empty"}), 400

        batch_prompt = build_batch_combined_prompt()
        results = []
        output_columns = [
            "image_url", "quality_score", "quality_tier", "product_name", "brand",
            "category", "sub_category", "primary_color", "material", "condition",
            "tags", "confidence_score", "processing_status", "error_message"
        ]

        for i, row in enumerate(rows):
            url = row.get(url_col, "").strip()
            if not url:
                results.append({
                    "image_url": "", "processing_status": "invalid_content",
                    "error_message": "Empty URL", **{c: "" for c in output_columns[1:-2]}
                })
                continue

            result_row = {"image_url": url}
            try:
                # Download image
                resp = http_requests.get(url, timeout=10, stream=True,
                                         headers={"User-Agent": "IntelliParse/2.0"})
                resp.raise_for_status()
                ctype = resp.headers.get("Content-Type", "")
                if not ctype.startswith("image/"):
                    result_row.update({
                        "processing_status": "invalid_content",
                        "error_message": f"Not an image: {ctype}",
                        **{c: "" for c in output_columns[1:-2]}
                    })
                    results.append(result_row)
                    continue

                image_bytes = resp.content
                if len(image_bytes) > 16 * 1024 * 1024:
                    result_row.update({
                        "processing_status": "too_large",
                        "error_message": "Image exceeds 16MB",
                        **{c: "" for c in output_columns[1:-2]}
                    })
                    results.append(result_row)
                    continue

                mime_type = ctype.split(";")[0].strip()

                # Single combined call: quality + product info
                data = call_gemini_json(batch_prompt, image_bytes, mime_type)

                if data.get("_parse_error"):
                    result_row.update({
                        "quality_score": "", "quality_tier": "",
                        "product_name": "", "brand": "", "category": "",
                        "sub_category": "", "primary_color": "", "material": "",
                        "condition": "", "tags": "", "confidence_score": "",
                        "processing_status": "processing_error",
                        "error_message": "Failed to parse model response",
                    })
                else:
                    result_row.update({
                        "quality_score": data.get("quality_score", ""),
                        "quality_tier": data.get("quality_tier", ""),
                        "product_name": data.get("product_name", ""),
                        "brand": data.get("brand", ""),
                        "category": data.get("category", ""),
                        "sub_category": data.get("sub_category", ""),
                        "primary_color": data.get("primary_color", ""),
                        "material": data.get("material", ""),
                        "condition": data.get("condition", ""),
                        "tags": data.get("tags", ""),
                        "confidence_score": data.get("confidence_score", ""),
                        "processing_status": "success",
                        "error_message": "",
                    })

            except http_requests.exceptions.Timeout:
                result_row.update({
                    "processing_status": "download_failed",
                    "error_message": "Download timeout (>10s)",
                    **{c: "" for c in output_columns[1:-2]}
                })
            except http_requests.exceptions.RequestException as e:
                result_row.update({
                    "processing_status": "download_failed",
                    "error_message": str(e)[:200],
                    **{c: "" for c in output_columns[1:-2]}
                })
            except Exception as e:
                result_row.update({
                    "processing_status": "processing_error",
                    "error_message": str(e)[:200],
                    **{c: "" for c in output_columns[1:-2]}
                })

            results.append(result_row)

        # Build CSV output
        output = io.StringIO()
        writer = csv.DictWriter(output, fieldnames=output_columns, extrasaction='ignore')
        writer.writeheader()
        for r in results:
            writer.writerow(r)
        csv_content = output.getvalue()

        # Save to file
        csv_filename = f"batch_result_{uuid.uuid4().hex[:8]}.csv"
        csv_path = OUTPUT_DIR / csv_filename
        with open(str(csv_path), "w", encoding="utf-8", newline="") as f:
            f.write(csv_content)

        return jsonify({
            "success": True,
            "total_urls": len(rows),
            "processed": len([r for r in results if r.get("processing_status") == "success"]),
            "failed": len([r for r in results if r.get("processing_status") != "success"]),
            "results": results,
            "csv_download": f"/outputs/{csv_filename}",
        })

    except Exception as e:
        traceback.print_exc()
        return jsonify({"error": str(e)}), 500


# ── Static ───────────────────────────────────────────────

@app.route("/uploads/<path:filename>")
def serve_upload(filename):
    return send_from_directory(UPLOAD_DIR, filename)


@app.route("/outputs/<path:filename>")
def serve_output(filename):
    return send_from_directory(OUTPUT_DIR, filename)


if __name__ == "__main__":
    app.run(debug=False, port=5000)
