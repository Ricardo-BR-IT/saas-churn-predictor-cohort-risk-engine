import pytest
from handler import execute_action, handle_webhook

def test_compute_churn_risk_score_standard_payload():
    """Test standard churn risk calculation with provided sample payload."""
    payload = {
        "deal_id": "987654321",
        "last_30d_active_users": 42,
        "feature_adoption_rate": 0.68,
        "support_ticket_volume": 3,
        "contract_renewal_date": "2025-12-31",
        "is_usage_velocity_declining": True
    }
    result = execute_action("compute_churn_risk_score", payload, {})
    
    # Calculation: 100 - 25 (declining) - 15 (3*5) + 13.6 (0.68*20) = 73.6
    assert result["action"] == "compute_churn_risk_score"
    assert result["risk_score"] == 73.6
    assert result["risk_level"] == "HEALTHY"
    assert "timestamp" in result

def test_secondary_actions_and_edge_cases():
    """Test sync_usage_telemetry_to_deal and trigger_at_risk_playbook."""
    # Test sync with token
    ctx = {"access_token": "secret_token_123"}
    payload = {"deal_id": "D-001"}
    sync_res = execute_action("sync_usage_telemetry_to_deal", payload, ctx)
    assert sync_res["status"] == "synced"
    assert sync_res["sync_metadata"]["authenticated"] is True
    
    # Test sync without token
    sync_res_no_token = execute_action("sync_usage_telemetry_to_deal", payload, {})
    assert sync_res_no_token["status"] == "queued_offline"
    
    # Test trigger playbook
    playbook_res = execute_action("trigger_at_risk_playbook", payload, {})
    assert playbook_res["triggered"] is True
    assert playbook_res["playbook_id"] == "PB_CHURN_001"

def test_handle_webhook_logic():
    """Test webhook classification and processing."""
    # Test payment failed event
    payload = {"objectId": "12345"}
    result = handle_webhook("invoice.payment_failed", payload, {})
    
    assert result["handled"] is True
    assert result["event_type"] == "invoice.payment_failed"
    assert result["data"]["action"] == "trigger_at_risk_playbook"
    assert result["data"]["target_deal"] == "12345"
    
    # Test property change event
    prop_res = handle_webhook("deal.propertyChange", {"id": "1"}, {})
    assert prop_res["handled"] is True
    assert "message" in prop_res["data"]

def test_boundary_and_invalid_values():
    """Test resilience against extreme values and unknown actions."""
    # Test max risk score (0 tickets, 1.0 adoption, not declining)
    payload_max = {
        "last_30d_active_users": 100,
        "feature_adoption_rate": 1.0,
        "support_ticket_volume": 0,
        "is_usage_velocity_declining": False
    }
    res_max = execute_action("compute_churn_risk_score", payload_max, {})
    assert res_max["risk_score"] == 100.0
    
    # Test min risk score (high tickets, 0 adoption, declining)
    payload_min = {
        "last_30d_active_users": 0,
        "feature_adoption_rate": 0.0,
        "support_ticket_volume": 100, # Penalty capped at 30
        "is_usage_velocity_declining": True
    }
    res_min = execute_action("compute_churn_risk_score", payload_min, {})
    # 100 - 25 - 30 + 0 = 45.0 (Wait, 45 is not < 40, so WARNING)
    assert res_min["risk_score"] == 45.0
    assert res_min["risk_level"] == "WARNING"
    
    # Test invalid action
    with pytest.raises(ValueError, match="Unknown action"):
        execute_action("invalid_action", {}, {})