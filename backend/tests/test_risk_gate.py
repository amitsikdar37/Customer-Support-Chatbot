from app.core.risk_gate import evaluate_risk


def test_upi_double_deduction_and_complaint_triggers_escalation():
    msg = "₹4,500 got deducted twice on UPI... filing a complaint"
    result = evaluate_risk(msg)

    assert result.triggered is True
    assert result.reason in {"legal_or_fraud_threat", "double_deduction", "payment_dispute"}


def test_legal_and_human_demand_triggers():
    assert evaluate_risk("I will go to consumer court for this scam").triggered is True
    assert evaluate_risk("Let me talk to human please").triggered is True
    assert evaluate_risk("I want a chargeback right now").triggered is True


def test_normal_faq_and_order_queries_do_not_trigger():
    # Normal COD / order questions must pass safely through to the AI pipeline
    assert evaluate_risk("Do you accept Cash on Delivery?").triggered is False
    assert evaluate_risk("Where is my order #4821?").triggered is False
    # Ensures 'upi' inside 'stupid' or 'occupied' does NOT falsely trigger
    assert evaluate_risk("This waiting time is stupid, are you occupied?").triggered is False