"""Fix syntax error in schemas.py - missing comma after description parameter."""
import re

with open('backend/agents/schemas.py', 'r', encoding='utf-8') as f:
    content = f.read()

# Replace the specific problematic line
# The pattern is: model_version: str = Field(..., description "e.g...
# We need: model_version: str = Field(..., description="e.g...
content = content.replace(
    'model_version: str = Field(..., description "e.g.',
    'model_version: str = Field(..., description="e.g.'
)

# Also check for the second occurrence (prompt_version line)
content = content.replace(
    'prompt_version: str = Field(..., description "e.g.',
    'prompt_version: str = Field(..., description="e.g.'
)

with open('backend/agents/schemas.py', 'w', encoding='utf-8') as f:
    f.write(content)

print("Fixed syntax error in schemas.py")
