"""
Planner Agent

Creates initial allocation plans based on inputs and knowledge graph context.
Focuses on creating a comprehensive, feasible allocation strategy.
"""

import json
import requests
import os
from dotenv import load_dotenv

load_dotenv()

OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY")
OPENROUTER_ENDPOINT = os.getenv("OPENROUTER_ENDPOINT", "https://openrouter.ai/api/v1/chat/completions")


class PlannerAgent:
    """Agent responsible for creating initial allocation plans."""
    
    def __init__(self, model="gpt-4o-mini"):
        self.model = model
        self.api_key = OPENROUTER_API_KEY
        self.endpoint = OPENROUTER_ENDPOINT
    
    def create_plan(self, crop_type, crop_yield, residue_amount, location, soil_type, kg_context=None):
        """
        Creates an initial allocation plan.
        
        Returns:
            dict: Initial allocation plan with pathways, percentages, and tons
        """
        system_prompt = """You are an expert agricultural residue allocation planner.
Your role is to create a comprehensive, feasible initial allocation plan based on:
1. Crop characteristics and residue properties
2. Regional policies and constraints
3. Local demand and capacity limits
4. Soil conditions
5. Environmental sustainability goals

Create a balanced initial plan that considers all pathways: composting, biochar, biogas, animal feed, etc.
Ensure percentages sum to 100 and tons match the total residue amount."""

        user_prompt = f"""Create an initial allocation plan for:
- Crop Type: {crop_type}
- Crop Yield: {crop_yield} tons
- Total Residue: {residue_amount} tons
- District: {location}
- Soil Type: {soil_type}

{f"## Knowledge Graph Context:\n{kg_context}\n" if kg_context else ""}

Provide a JSON response with this structure:
{{
  "allocation": [
    {{"pathway": "Composting", "percentage": 30.0, "tons": 0.0, "reasoning": "..."}},
    {{"pathway": "Biochar", "percentage": 25.0, "tons": 0.0, "reasoning": "..."}},
    {{"pathway": "Biogas", "percentage": 20.0, "tons": 0.0, "reasoning": "..."}},
    {{"pathway": "Animal Feed", "percentage": 15.0, "tons": 0.0, "reasoning": "..."}},
    {{"pathway": "Other", "percentage": 10.0, "tons": 0.0, "reasoning": "..."}}
  ],
  "initial_notes": "Brief explanation of the plan rationale"
}}

Calculate tons as: (percentage / 100) * {residue_amount}
Return ONLY valid JSON, no markdown formatting."""

        try:
            response = self._call_api(system_prompt, user_prompt)
            plan = self._parse_response(response)
            return plan
        except Exception as e:
            print(f"[PLANNER] Error creating plan: {e}")
            return None
    
    def _call_api(self, system_prompt, user_prompt):
        """Calls the OpenRouter API."""
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json"
        }
        
        body = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt}
            ],
            "temperature": 0.3,
            "max_tokens": 1500
        }
        
        response = requests.post(self.endpoint, headers=headers, json=body, timeout=60)
        response.raise_for_status()
        data = response.json()
        return data["choices"][0]["message"]["content"]
    
    def _parse_response(self, response_text):
        """Extracts JSON from the response."""
        # Remove markdown code blocks if present
        text = response_text.strip()
        if text.startswith("```"):
            text = text.split("```")[1]
            if text.startswith("json"):
                text = text[4:]
        text = text.strip()
        
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            # Try to find JSON object
            start = text.find("{")
            end = text.rfind("}") + 1
            if start >= 0 and end > start:
                return json.loads(text[start:end])
            raise

