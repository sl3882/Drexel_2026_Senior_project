from __future__ import annotations

FIELD_MAPPING = {
    "cusip": "CUSIP(s)",
    "isin": "ISIN",
    "issuer_name": "Issuer",
    "security_description": "Security Description(s)",
    "coupon_rate": "Coupon Rate(s)",
    "maturity_date": "Maturity Date(s)",
    "issue_size": "Issue Size(s)",
    "business_day_text": "Payment Calendar Phrase(s)",
    "governing_law": "Governing Law Phrase(s)",
}

FIELD_CANDIDATE_ATTR = {
    "business_day_text": "business_day_candidates",
    "security_description": "security_candidates",
    "cusip": "cusip_candidates",
    "isin": "isin_candidates",
    "issuer_name": "issuer_candidates",
    "coupon_rate": "coupon_candidates",
    "maturity_date": "maturity_candidates",
    "issue_size": "issue_size_candidates",
    "governing_law": "governing_law_candidates",
}
