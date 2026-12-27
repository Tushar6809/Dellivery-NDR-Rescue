from app.agent.language import LANGS

COPY = {
    "CUSTOMER_NOT_REACHABLE": (
        "We missed you. What day and time or nearby landmark would help?",
        "Aapse baat nahi hui. Din aur time ya landmark batayein.",
        "संपर्क नहीं हुआ। दिन और समय या पास की निशानी बताएं।",
        "உங்களைத் தொடர்புகொள்ள முடியவில்லை. நாள், நேரம் அல்லது அடையாளம் சொல்லுங்கள்.",
    ),
    "ADDRESS_ISSUE": (
        "Please share your house number, street, landmark and PIN.",
        "House number, gali, landmark aur pincode batayein.",
        "मकान नंबर, गली, पास की निशानी और पिनकोड बताएं।",
        "வீட்டு எண், தெரு, அடையாளம் மற்றும் அஞ்சல் குறியீட்டைத் தெரிவிக்கவும்.",
    ),
    "FUTURE_DELIVERY_REQUESTED": (
        "Choose today or the next 3 days except Sunday, morning, afternoon or evening.",
        "Aaj se 3 din tak, Sunday chhodkar, din aur subah, dopahar ya shaam batayein.",
        "आज से तीन दिन तक रविवार छोड़कर दिन और सुबह, दोपहर या शाम चुनें।",
        "இன்று முதல் மூன்று நாட்களுக்குள் ஞாயிறு தவிர நாள், காலை, மதியம் அல்லது மாலை தேர்ந்தெடுக்கவும்.",
    ),
    "CUSTOMER_REFUSED": (
        "Should we return this order to the sender?",
        "Order wapas bhej dein?",
        "क्या ऑर्डर वापस भेजें?",
        "ஆர்டரைத் திருப்பி அனுப்பலாமா?",
    ),
    "COD_NOT_READY": (
        "Would you like to switch to prepaid?",
        "Online payment par switch karein?",
        "क्या ऑनलाइन भुगतान चुनें?",
        "முன்பணம் செலுத்தும் முறைக்கு மாற்றலாமா?",
    ),
    "pin": (
        "That PIN is invalid or unserved. Please send another six-digit PIN.",
        "Yeh PIN valid ya serviceable nahi hai. Doosra 6 digit PIN bhejein.",
        "इस पिन पर सेवा उपलब्ध नहीं है। दूसरा छह अंकों का पिन भेजें।",
        "இந்தக் குறியீட்டில் சேவை இல்லை. வேறு ஆறு இலக்கக் குறியீட்டை அனுப்பவும்.",
    ),
    "confirm": ("Please confirm", "Confirm karein", "पुष्टि करें", "உறுதி செய்யவும்"),
    "done": (
        "Confirmed and updated.",
        "Update ho gaya.",
        "बदलाव दर्ज हो गया।",
        "மாற்றம் பதிவு செய்யப்பட்டது.",
    ),
    "no_promise": (
        "I can only help with delivery arrangements.",
        "Main sirf delivery mein madad kar sakta hoon.",
        "मैं केवल डिलीवरी में मदद कर सकता हूँ।",
        "விநியோகத்திற்கு மட்டுமே உதவ முடியும்.",
    ),
    "close_politely": (
        "I'll close this chat. Take care.",
        "Chat band kar raha hoon. Dhanyavaad.",
        "बातचीत यहीं समाप्त करते हैं। धन्यवाद।",
        "உரையாடலை முடிக்கிறேன். நன்றி.",
    ),
    "human": (
        "An operator needs to review this.",
        "Team ko check karna hoga.",
        "टीम इसकी जाँच करेगी।",
        "குழு இதைச் சரிபார்க்க வேண்டும்.",
    ),
    "reminder": (
        "Do you still need delivery help?",
        "Delivery mein madad chahiye?",
        "क्या डिलीवरी में मदद चाहिए?",
        "விநியோகத்திற்கு உதவி வேண்டுமா?",
    ),
    "morning": ("morning", "subah", "सुबह", "காலை"),
    "afternoon": ("afternoon", "dopahar", "दोपहर", "மதியம்"),
    "evening": ("evening", "shaam", "शाम", "மாலை"),
    "hello": ("Hello!", "Namaste!", "नमस्ते!", "வணக்கம்!"),
}


def say(key, lang):
    return COPY[key][LANGS.index(lang)]
