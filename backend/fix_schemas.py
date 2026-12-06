"""Fix schemas.py - replace ClaimStatus and ClaimCategory with Literal-only types."""
import re

with open('backend/agents/schemas.py', 'r', encoding='utf-8') as f:
    content = f.read()

# Replace ClaimStatus class
old_claim_status = '''class ClaimStatus(str, Literal["pending", "verified", "refuted", "unverified",
                      "contradicted", "inconclusive"]):
    """The six verification statuses from the Auditor."""
    pass'''

new_claim_status = '''# ClaimStatus uses Literal for type safety; values are plain strings.
ClaimStatus = Literal["pending", "verified", "refuted", "unverified",
                      "contradicted", "inconclusive"]
"""The six verification statuses from the Auditor."\"\"'

content = content.replace(old_claim_status, new_claim_status)

# Replace ClaimCategory class
old_claim_category = '''class ClaimCategory(str, Literal["growth", "competitive", "catalyst", "risk",
                                   "declining", "threat", "governance", "other"]):
    """The eight claim categories used in the Claim Ledger."\"\"'

new_claim_category = '''# ClaimCategory uses Literal for type safety; values are plain strings.
ClaimCategory = Literal["growth", "competitive", "catalyst", "risk",
                        "declining", "threat", "governance", "other"]
"""The eight claim categories used in the Claim Ledger."\"\"'

content = content.replace(old_claim_category, new_claim_category)

with open('backend/agents/schemas.py', 'w', encoding='utf-8') as f:
    f.write(content)

print("Fixed schemas.py")