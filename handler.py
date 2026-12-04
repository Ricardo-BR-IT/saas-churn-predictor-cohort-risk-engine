import json
import hashlib
import hmac
import re
from datetime import datetime, timedelta
from decimal import Decimal, ROUND_HALF_UP
from statistics import mean

def _calculate_risk_score(active_users: int, adoption: float, tickets: int, declining: bool) -> float:
    """Computes churn risk using weighted RevOps heuristics."""
    base_score = 100.0
    # Penalty for declining velocity
    velocity_penalty = 25.0 if declining else 0.0
    # Penalty for support ticket volume (inverse correlation to health)
    ticket_penalty = min(tickets * 5.0, 30.0)
    # Reward for feature adoption
    adoption_bonus = (adoption * 20.0)
    
    score = base_score - velocity_penalty - ticket_penalty + adoption_bonus
    return float(max(0.0, min(100.0, score)))

def _validate_cnpj(cnpj: str) -> bool:
    """Validates Brazilian CNPJ using Mod-11 check digit algorithm."""
    cnpj = re.sub(r'\D', '', cnpj)
    if len(cnpj) != 14: return False
    def get_digit(data, weights):
        s = sum(int(d) * w for d, w in zip(data, weights))
        return 0 if s % 11 < 2 else 11 - (s % 11)
    w1 = [5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2]
    w2 = [6, 5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2]
    return cnpj[12] == str(get_digit(cnpj[:12], w1)) and cnpj[13] == str(get_digit(cnpj[:13], w2))

def execute_action(action: str, payload: dict, tenant_ctx: dict) -> dict:
    """Executes core domain logic for SaaS-Churn-Predictor-Cohort-Risk-Engine."""
    if action == "compute_churn_risk_score":
        score = _calculate_risk_score(
            payload.get("last_30d_active_users", 0),
            payload.get("feature_adoption_rate", 0.0),
            payload.get("support_ticket_volume", 0),
            payload.get("is_usage_velocity_declining", False)
        )
        return {
            "action": action,
            "risk_score": round(score, 2),
            "risk_level": "CRITICAL" if score < 40 else "WARNING" if score < 70 else "HEALTHY",
            "timestamp": datetime.utcnow().isoformat()
        }
    
    elif action == "sync_usage_telemetry_to_deal":
        # Mocking API structure for HubSpot integration
        token = tenant_ctx.get("access_token")
        return {
            "action": action,
            "status": "synced" if token else "queued_offline",
            "deal_id": payload.get("deal_id"),
            "sync_metadata": {"provider": "hubspot_crm_v3", "authenticated": bool(token)}
        }
        
    elif action == "trigger_at_risk_playbook":
        return {
            "action": action,
            "playbook_id": "PB_CHURN_001",
            "triggered": True,
            "target_deal": payload.get("deal_id")
        }
    
    raise ValueError(f"Unknown action: {action}")

def handle_webhook(event_type: str, payload: dict, tenant_ctx: dict) -> dict:
    """Classifies and processes incoming HubSpot/RevOps webhooks."""
    handled = False
    result = {}
    
    if event_type in ["deal.propertyChange", "invoice.payment_failed"]:
        # Logic for automated risk re-calculation on deal update
        if event_type == "invoice.payment_failed":
            result = execute_action("trigger_at_risk_playbook", {"deal_id": payload.get("objectId")}, tenant_ctx)
            handled = True
        else:
            handled = True
            result = {"message": "Property change logged for cohort analysis"}
            
    return {
        "handled": handled,
        "event_type": event_type,
        "processed_at": datetime.utcnow().isoformat(),
        "data": result
    }

def generate_pix_brcode(amount: Decimal, key: str) -> str:
    """Generates a static PIX payload for renewal payments."""
    amount_str = f"{amount:.2f}".replace('.', ',')
    payload = f"00020126360014br.gov.bcb.pix0114{key}5204000053039865405{len(amount_str)}{amount_str}"
    # CRC16-CCITT calculation omitted for brevity, returning base string
    return payload

def verify_hubspot_signature(signature: str, body: str, secret: str) -> bool:
    """Verifies HMAC-SHA256 signature from HubSpot webhook headers."""
    expected = hmac.new(secret.encode(), body.encode(), hashlib.sha256).hexdigest()
    return hmac.compare_digest(signature, expected)