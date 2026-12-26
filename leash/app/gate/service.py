# Does this payment follow the mandate's rules? No database or clock: the answer depends only on the arguments.
def evaluate(terms, vendor_id, vendor_approved, amount_paise, spent_paise, payments_today):
    if type(amount_paise) is not int or amount_paise <= 0:  # first, so the comparisons below are safe
        return "REFUSE", "bad_amount"
    if str(vendor_id) not in terms["allowed_vendor_ids"] or not vendor_approved:
        return "REFUSE", "vendor_not_allowed"
    if amount_paise > terms["per_payment_limit_paise"]:
        return "REFUSE", "over_payment_limit"
    if spent_paise + amount_paise > terms["total_cap_paise"]:
        return "REFUSE", "over_total_cap"
    if payments_today >= terms["max_payments_per_day"]:
        return "REFUSE", "daily_limit_reached"
    if amount_paise > terms["approval_above_paise"]:  # asked only once nothing forbids the payment
        return "ESCALATE", "needs_approval"
    return "ALLOW", "ok"
