import uuid
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

# Every answer the gate can give. A new one must be added here, or the reply is rejected.
ReasonCode = Literal[
    "ok", "needs_approval", "agent_not_allowed", "invoice_already_used", "payment_released",
    "no_active_mandate", "mandate_invalid", "bad_amount", "vendor_not_allowed", "over_payment_limit",
    "over_total_cap", "daily_limit_reached", "insufficient_funds",
]


class PaymentRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mandate_group_id: uuid.UUID
    vendor_id: uuid.UUID
    # only characters an invoice number uses; a NUL byte, for one, would crash the database
    invoice_number: Annotated[str, StringConstraints(
        strip_whitespace=True, min_length=1, max_length=64, pattern=r"^[A-Za-z0-9 ./_#-]+$")]
    amount_paise: int = Field(strict=True, gt=0, le=2**63 - 1)


class PaymentReply(BaseModel):
    status: Literal["allowed", "refused", "needs_approval"]
    reason_code: ReasonCode
    payment_id: uuid.UUID | None = None
