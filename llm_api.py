import csv
import json
import os
import time
from functools import lru_cache

import requests
from flask import Flask, jsonify, render_template, request

app = Flask(__name__)

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
GRAPH_DIR = os.path.join(BASE_DIR, "graph")
CROP_DATA_FILE = os.path.join(GRAPH_DIR, "crop_data.csv")
SOIL_DATA_FILE = os.path.join(GRAPH_DIR, "Soil_Type.csv")
REGION_DATA_FILE = os.path.join(GRAPH_DIR, "tn_bio_gas_production.csv")

# --- CONFIGURATION ---
# !!! IMPORTANT: Replace this with your actual OpenRouter API Key !!!
API_KEY = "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" 
MODEL_NAME = "nvidia/nemotron-nano-12b-v2-vl:free" 
API_URL = "https://openrouter.ai/api/v1/chat/completions"

# --- SYSTEM INSTRUCTION (Defines the LLM's role) ---
SYSTEM_INSTRUCTION = """
You are an expert environmental and waste management consultant specializing in agricultural residue allocation in India, specifically Tamil Nadu. 
Your task is to develop a comprehensive, actionable, and optimized residue allocation plan based on the provided inputs. 
The plan MUST explicitly prioritize three criteria: 
1. Maximizing environmental sustainability (e.g., soil carbon sequestration).
2. Aligning with specific local demand in the given district (e.g., livestock, brick kilns, power plants).
3. Minimizing carbon dioxide emissions from transportation and processing.
The final output must be formatted strictly in Markdown. Provide a clear section for the percentage-based allocation split.
"""

def fetch_openrouter_plan(user_query):
    """
    Calls the OpenRouter API with the user query and system prompt.
    Includes basic exponential backoff for resilience.
    """
    if API_KEY == "YOUR_OPENROUTER_API_KEY":
        return None, "Error: OpenRouter API Key is missing. Please update 'app.py'."

    delay = 1  
    max_retries = 3
    headers = {
        'Content-Type': 'application/json',
        'Authorization': f'Bearer {API_KEY}',
        'HTTP-Referer': 'https://residue-allocator.local' # Recommended for OpenRouter usage
    }

    messages = [
        {"role": "system", "content": SYSTEM_INSTRUCTION},
        {"role": "user", "content": user_query}
    ]
    
    payload = {
        "model": MODEL_NAME,
        "messages": messages,
        "temperature": 0.5 
    }

    for i in range(max_retries):
        try:
            response = requests.post(API_URL, headers=headers, data=json.dumps(payload), timeout=30)
            response.raise_for_status()

            api_result = response.json()
            generated_text = api_result.get('choices', [{}])[0].get('message', {}).get('content')

            if generated_text:
                return generated_text, None
            else:
                return None, "API returned an empty response."

        except requests.exceptions.HTTPError as e:
            status_code = response.status_code
            error_details = response.json().get('error', {}).get('message', 'Unknown API Error')
            if status_code in [429] or status_code >= 500:
                if i < max_retries - 1:
                    print(f"API failed with status {status_code}. Retrying in {delay}s...")
                    time.sleep(delay)
                    delay *= 2
                else:
                    return None, f"OpenRouter request failed permanently. Status {status_code}: {error_details}"
            else:
                return None, f"Client Error ({status_code}): {error_details}"

        except requests.exceptions.RequestException as e:
            if i < max_retries - 1:
                print(f"Network error: {e}. Retrying in {delay}s...")
                time.sleep(delay)
                delay *= 2
            else:
                return None, f"Network failed permanently: {e}"
        except Exception as e:
            return None, f"An unexpected error occurred: {e}"


def _load_unique_values(file_path, column_name):
    """
    Load unique, sorted values from a CSV column.
    Tries multiple encodings to tolerate varied dataset sources.
    """
    if not os.path.exists(file_path):
        raise FileNotFoundError(f"Data file not found: {file_path}")

    encodings = ['utf-8', 'utf-8-sig', 'cp1252', 'latin-1']
    last_error = None

    for encoding in encodings:
        values = set()
        try:
            with open(file_path, newline='', encoding=encoding) as csvfile:
                reader = csv.DictReader(csvfile)
                if not reader.fieldnames:
                    raise ValueError(f"No headers found in {file_path}")

                target_column = None
                for field in reader.fieldnames:
                    if not field:
                        continue
                    cleaned = field.lstrip('\ufeff').strip()
                    if cleaned.lower() == column_name.lower():
                        target_column = field
                        break

                if not target_column:
                    raise ValueError(f"Column '{column_name}' missing in {file_path}")

                for row in reader:
                    value = row.get(target_column, "")
                    if value is None:
                        continue
                    value = value.strip()
                    if value:
                        values.add(value)
        except UnicodeDecodeError as exc:
            last_error = exc
            continue

        if values:
            return sorted(values)

    if last_error:
        raise ValueError(f"Failed to decode {file_path}: {last_error}")
    raise ValueError(f"No data found in column '{column_name}' for {file_path}")


@lru_cache(maxsize=1)
def get_crop_options():
    return _load_unique_values(CROP_DATA_FILE, "Crop")


@lru_cache(maxsize=1)
def get_soil_options():
    return _load_unique_values(SOIL_DATA_FILE, "Soil_Type")


@lru_cache(maxsize=1)
def get_district_options():
    return _load_unique_values(REGION_DATA_FILE, "District")


@app.route('/api/crops', methods=['GET'])
def api_crops():
    try:
        return jsonify({'crops': get_crop_options()})
    except Exception as exc:
        return jsonify({'error': str(exc)}), 500


@app.route('/api/soils', methods=['GET'])
def api_soils():
    try:
        return jsonify({'soils': get_soil_options()})
    except Exception as exc:
        return jsonify({'error': str(exc)}), 500


@app.route('/api/districts', methods=['GET'])
def api_districts():
    try:
        return jsonify({'districts': get_district_options()})
    except Exception as exc:
        return jsonify({'error': str(exc)}), 500


@app.route('/', methods=['GET', 'POST'])
def index():
    """Handles the main page and result generation."""
    result_plan = None
    error_message = None
    inputs = {}
    
    # Pre-populate defaults for convenience
    default_inputs = {
        'crop_type': 'Rice Paddy', 
        'crop_yield': 5000, 
        'residue_amount': 7500, 
        'location': 'Thanjavur', 
        'soil_type': 'Alluvial'
    }

    if request.method == 'POST':
        # Collect form data
        inputs = {
            'crop_type': request.form.get('crop_type'),
            'crop_yield': request.form.get('crop_yield'),
            'residue_amount': request.form.get('residue_amount'),
            'location': request.form.get('location'),
            'soil_type': request.form.get('soil_type'),
        }

        # Build the specific user query
        user_query = f"""
        Generate an optimized agricultural residue allocation plan based on the following data:
        - Crop Type: {inputs['crop_type']}
        - Crop Yield (Total): {inputs['crop_yield']} Tons
        - Residue Available (Total): {inputs['residue_amount']} Tons
        - Location (District): {inputs['location']}
        - Soil Type in Region: {inputs['soil_type']}

        The plan must include:
        1. A breakdown of the total residue ({inputs['residue_amount']} Tons) into different allocation pathways 
           (e.g., Biochar, Animal Feed, Power Generation, Composting, etc.) using clear percentages.
        2. A justification for the allocation split, explicitly addressing how it meets the goals of 
           sustainability, local demand alignment, and CO2 minimization, specific to the 
           {inputs['location']} district and {inputs['soil_type']} soil.
        3. A brief summary of the key benefits and risks.
        """

        # Call the API
        result_plan, error = fetch_openrouter_plan(user_query)
        if error:
            error_message = error

    # Use defaults if not a POST request, otherwise use submitted inputs
    current_inputs = inputs if inputs else default_inputs
    
    return render_template('index.html', result_plan=result_plan, error_message=error_message, inputs=current_inputs)


@app.route('/regenerate', methods=['POST'])
def regenerate_structured():
    """Returns a structured JSON plan from the LLM for cleaner frontend rendering."""
    try:
        data = request.get_json(force=True)
    except Exception:
        return ({'error': 'Invalid JSON payload'}, 400)

    crop_type = data.get('crop_type')
    crop_yield = data.get('crop_yield')
    residue_amount = data.get('residue_amount')
    location = data.get('location')
    soil_type = data.get('soil_type')

    # Build a strict instruction asking for JSON only
    structured_prompt = f"""
    Produce a JSON object (no additional text) with the following fields:
    - allocation: an array of objects with keys: pathway (string), percentage (number), tons (number)
    - justification: object with keys 'sustainability', 'local_demand', 'co2' (each a short paragraph string)
    - benefits: array of short benefit strings
    - risks: array of short risk strings
    - notes: short string for output notes

    Use the following inputs to compute percentages and tons. Total residue: {residue_amount} Tons.
    Crop Type: {crop_type}
    Crop Yield: {crop_yield}
    Location: {location}
    Soil Type: {soil_type}

    Make sure percentages sum to 100 (allow small rounding). Calculate 'tons' as percentage * total / 100 rounded to nearest integer.
    Return only valid JSON. Do not include any markdown or explanatory text.
    """

    result_text, error = fetch_openrouter_plan(structured_prompt)
    if error:
        return ({'error': error}, 500)

    # Try to parse JSON from the model output. Models often wrap JSON in ``` or extra text;
    # attempt to locate the first '{' and last '}' and parse that substring as a fallback.
    def extract_json_like(s: str):
        if not s:
            return None
        s = s.strip()
        # Remove common fenced code markers
        if s.startswith('```') and s.endswith('```'):
            s = s.strip('`')
        # Find first and last brace
        first = s.find('{')
        last = s.rfind('}')
        if first != -1 and last != -1 and last > first:
            return s[first:last+1]
        return s

    parsed = None
    try:
        parsed = json.loads(result_text)
    except Exception:
        try:
            candidate = extract_json_like(result_text)
            parsed = json.loads(candidate)
        except Exception:
            return ({'error': 'Failed to parse JSON from model', 'raw': result_text}, 500)

    return parsed

if __name__ == '__main__':
    # Setting debug=True for easier development, remove in production
    app.run(debug=True)