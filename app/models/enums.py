from __future__ import annotations
from enum import Enum

class VerificationStatus(str, Enum):
    VALID = "VALID"
    WARNING = "WARNING"
    ERROR = "ERROR"
    PENDING = "PENDING"

class Decision(str, Enum):
    APPROVE = "APPROVE"
    REVIEW = "REVIEW"
    REJECT = "REJECT"
    PENDING = "PENDING"

class FlagColor(str, Enum):
    GREEN = "GREEN"
    YELLOW = "YELLOW"
    RED = "RED"

class ExpenseCategory(str, Enum):
    BOARDING_PASS = "BOARDING_PASS"
    TOLL = "TOLL"
    BBM = "BBM"
    HOTEL = "HOTEL"
    MEAL = "MEAL"
    TRANSPORT = "TRANSPORT"
    PAYMENT_RECEIPT = "PAYMENT_RECEIPT"
    OTHER = "OTHER"
    UNKNOWN = "UNKNOWN"

class LPPDType(str, Enum):
    REGULAR = "REGULAR"
    DOCKING = "DOCKING"

class SPPDStampType(str, Enum):
    KAPAL = "KAPAL"
    KANTOR = "KANTOR"
    NONE = "NONE"
