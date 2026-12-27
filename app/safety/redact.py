import re


def redact(text, *private):
    """Remove known identifiers. Never forward residual free text to a model."""
    for value in private:
        if value:
            text = re.sub(re.escape(value), "[private]", text, flags=re.I)
    text = re.sub(r"(?:\+?\d[\s().-]*){6,}", "[number]", text)
    return re.sub(
        r"(?i)(?:my name is|i am|address|flat|house|plot|street|road|पता|नाम|பெயர்|முகவரி|\b\d+[, -]).*",
        "[private]",
        text,
        flags=re.S,
    )


def safe_features(text):
    return sorted(
        set(
            re.findall(
                r"\b(?:refund|discount|cancel|prepaid|online|upi|return|"
                r"tomorrow|delivery|cash|reschedule|refuse|landmark)\b",
                redact(text).lower(),
            )
        )
    )
