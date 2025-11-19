"""
Optimizer Agent

Refines and optimizes allocation plans created by the planner agent.
Focuses on maximizing efficiency, sustainability, and alignment with constraints.
"""

import json
import requests
import os
from dotenv import load_dotenv

load_dotenv()

OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY")
OPENROUTER_ENDPOINT = os.getenv("OPENROUTER_ENDPOINT", "https://openrouter.ai/api/v1/chat/completions")


class OptimizerAgent:
    """Agent responsible for optimizing allocation plans."""
    
    def __init__(self, model="gpt-4o-mini"):
        self.model = model
        self.api_key = OPENROUTER_API_KEY
        self.endpoint = OPENROUTER_ENDPOINT
    
    def optimize_plan(self, initial_plan, crop_type, residue_amount, location, soil_type, kg_context=None):
        """
        Optimizes an initial allocation plan.
        
        Args:
            initial_plan: The plan created by the planner agent
            crop_type: Type of crop
            residue_amount: Total residue amount
            location: District/location
            soil_type: Type of soil
            kg_context: Knowledge graph context
            
        Returns:
            dict: Optimized allocation plan with justifications
        """
        system_prompt = """You are an expert agricultural residue allocation optimizer.
Your role is to refine and optimize allocation plans to:
1. Maximize environmental sustainability (carbon sequestration, soil health)
2. Align with local demand and capacity constraints
3. Minimize CO2 emissions from transportation
4. Ensure economic viability
5. Respect all policy limits and regulations

Review the initial plan and optimize it based on:
- Regional capacity limits (compost, biogas, biochar)
- Policy constraints (subsidies, CO2 limits, burning bans)
- Crop-specific residue properties
- Soil characteristics
- Local demand patterns

Provide a final optimized plan with detailed justifications."""

        user_prompt = f"""Optimize this initial allocation plan:

Initial Plan:
{json.dumps(initial_plan, indent=2)}

Context:
- Crop Type: {crop_type}
- Total Residue: {residue_amount} tons
- District: {location}
- Soil Type: {soil_type}

{f"## Knowledge Graph Context:\n{kg_context}\n" if kg_context else ""}

Provide an optimized JSON response with this structure:
{{
  "allocation": [
    {{"pathway": "...", "percentage": 0.0, "tons": 0.0}}
  ],
  "justification": {{
    "sustainability": "Detailed explanation of environmental benefits",
    "local_demand": "How the plan aligns with local capacities and demand",
    "co2": "CO2 emission reduction strategy"
  }},
  "benefits": ["Benefit 1", "Benefit 2", ...],
  "risks": ["Risk 1", "Risk 2", ...],
  "notes": "Additional notes",
  "detailed_explanation": "Comprehensive explanation of the optimized plan"
}}

CRITICAL REQUIREMENTS:
1. Percentages must sum to exactly 100
2. Tons must be calculated as: (percentage / 100) * {residue_amount}
3. Reference specific capacity limits from the context
4. Explain how the plan respects all constraints
5. If compost capacity is provided, ensure composting allocation respects daily limits

Return ONLY valid JSON, no markdown formatting."""

        try:
            response = self._call_api(system_prompt, user_prompt)
            optimized_plan = self._parse_response(response)
            
            # Validate and fix percentages/tons
            optimized_plan = self._validate_and_fix(optimized_plan, residue_amount)
            
            return optimized_plan
        except Exception as e:
            print(f"[OPTIMIZER] Error optimizing plan: {e}")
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
            "temperature": 0.0,  # Lower temperature for optimization
            "max_tokens": 2000
        }
        
        response = requests.post(self.endpoint, headers=headers, json=body, timeout=60)
        response.raise_for_status()
        data = response.json()
        return data["choices"][0]["message"]["content"]
    
    def _parse_response(self, response_text):
        """Extracts JSON from the response."""
        text = response_text.strip()
        if text.startswith("```"):
            text = text.split("```")[1]
            if text.startswith("json"):
                text = text[4:]
        text = text.strip()
        
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            start = text.find("{")
            end = text.rfind("}") + 1
            if start >= 0 and end > start:
                return json.loads(text[start:end])
            raise
    
    def _validate_and_fix(self, plan, total_residue):
        """Validates and fixes percentage/tons calculations."""
        if not plan or "allocation" not in plan:
            return plan
        
        allocations = plan["allocation"]
        if not allocations:
            return plan
        
        # Calculate total percentage
        total_percentage = sum(a.get("percentage", 0) for a in allocations)
        
        # Normalize percentages to sum to 100
        if total_percentage > 0:
            for a in allocations:
                a["percentage"] = round((a.get("percentage", 0) / total_percentage) * 100, 2)
        else:
            # Equal distribution if no percentages
            equal_pct = 100.0 / len(allocations)
            for a in allocations:
                a["percentage"] = round(equal_pct, 2)
        
        # Recalculate tons based on normalized percentages
        for a in allocations:
            a["tons"] = round((a["percentage"] / 100) * total_residue, 2)
        
        # Ensure final sum is exactly 100
        final_sum = sum(a["percentage"] for a in allocations)
        if abs(final_sum - 100.0) > 0.01:
            # Adjust the last item
            diff = 100.0 - final_sum
            if allocations:
                allocations[-1]["percentage"] = round(allocations[-1]["percentage"] + diff, 2)
                allocations[-1]["tons"] = round((allocations[-1]["percentage"] / 100) * total_residue, 2)
        
        return plan

