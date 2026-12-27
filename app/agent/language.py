import re

LANGS = ("en", "hi-Latn", "hi", "ta")


def detect(text, previous="en"):
    if re.search("[\u0b80-\u0bff]", text):
        return "ta"
    if re.search("[\u0900-\u097f]", text):
        return "hi"
    if re.search(
        r"\b(haan?|nahi|nhi|bhej\w*|ghar|kal|parso\w*|subah|dopahar|shaam|aaj|"
        r"hai|hoon|pehle|sahi|karo|kya|batao|chahiye|galat|theek|lunga|paas|tum|pagal)\b",
        text,
        re.I,
    ):
        return "hi-Latn"
    if re.search(
        r"\b(please|my|the|yes|no|i|you|tomorrow|today|can|want|send|deliver|"
        r"wrong|morning|evening|afternoon|return|give|this|correct|pay)\b",
        text,
        re.I,
    ):
        return "en"
    return previous
