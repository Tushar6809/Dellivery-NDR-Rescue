import re

OFFERS = re.compile(
    r"refund|discount|free\s*(delivery|shipping)|paise\s*wapas|muft|chhoot|"
    r"रिफंड|रिफ़ंड|छूट|मुफ्त|मुफ़्त|पैसे वापस|இலவச|தள்ளுபடி|பணத்தைத்? திருப்ப|ரீஃபண்ட்",
    re.I,
)


def guard(text, fallback):
    return fallback if OFFERS.search(text) else text
