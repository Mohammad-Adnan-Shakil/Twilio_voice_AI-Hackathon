"""Every sentence DRISHTI Call can say, in English and Hindi.

The LLM never writes patient-facing words. It only classifies what the patient
said (nlu.py); the engine (engine.py) picks a line from this file.

Export a readable copy for review:  python script.py   -> writes CALL_SCRIPT.md
"""
from pathlib import Path

LINES = {
    # ---------- Opening and identity (nothing about a result before identity) ----------
    "opening": {
        "en": "Namaste. This is the automated assistant of the {camp} eye camp, held on {camp_date}.",
        "hi": "नमस्ते। मैं {camp} के आँखों की जाँच के कैंप की ऑटोमैटिक सहायक बोल रही हूँ। यह कैंप {camp_date} को लगा था।",
    },
    "q_opening": {
        "en": "Am I speaking with {name}?",
        "hi": "क्या मेरी बात {name} जी से हो रही है?",
    },
    "q_identity": {
        "en": "For your privacy, please tell me the year you were born, or the name of your village.",
        "hi": "आपकी जानकारी सुरक्षित रखने के लिए, कृपया अपने जन्म का साल या अपने गाँव का नाम बताइए।",
    },
    "identity_retry": {
        "en": "That does not match what I have. Let us try once more.",
        "hi": "यह मेरी जानकारी से मेल नहीं खाता। एक बार फिर कोशिश करते हैं।",
    },
    "identity_why": {
        "en": "I ask only so that your information does not reach anyone else.",
        "hi": "मैं यह सिर्फ़ इसलिए पूछ रही हूँ कि आपकी जानकारी किसी और तक न पहुँचे।",
    },
    "identity_failed": {
        "en": "I could not confirm who I am speaking with, so I cannot share anything on this call. A health worker will get in touch. Thank you.",
        "hi": "मैं पहचान पक्की नहीं कर पाई, इसलिए इस कॉल पर कुछ नहीं बता सकती। एक स्वास्थ्य कार्यकर्ता आपसे संपर्क करेंगे। धन्यवाद।",
    },
    "gate": {
        "en": "I can talk about that as soon as I know I have the right person.",
        "hi": "सही व्यक्ति की पहचान होते ही मैं इस पर बात कर सकती हूँ।",
    },
    "who_are_you_1": {
        "en": "I am an automated assistant, not a person, calling for the {camp} eye camp team. I will never ask for money, an OTP or bank details.",
        "hi": "मैं एक ऑटोमैटिक सहायक हूँ, इंसान नहीं। मैं {camp} कैंप की टीम की तरफ़ से बोल रही हूँ। मैं आपसे कभी पैसे, ओटीपी या बैंक की जानकारी नहीं माँगूँगी।",
    },
    "who_are_you_2": {
        "en": "It is right to be careful. If you would rather talk to a person, just say so and a health worker will call you.",
        "hi": "सावधान रहना अच्छी बात है। अगर आप किसी इंसान से बात करना चाहें तो बस कह दीजिए, एक स्वास्थ्य कार्यकर्ता आपको फ़ोन करेंगे।",
    },

    # ---------- Referral explanation ----------
    "explain_first": {
        "en": "Thank you, {name}. The photo taken of your eye at the camp was marked for a check by an eye specialist. It may be a change that diabetes can cause. This was a screening, not a diagnosis, so only the doctor can tell you more.",
        "hi": "धन्यवाद, {name} जी। कैंप में ली गई आपकी आँख की फ़ोटो को देखकर आँखों के विशेषज्ञ से जाँच कराने की सलाह दी गई है। यह डायबिटीज़ से होने वाला बदलाव हो सकता है। यह सिर्फ़ शुरुआती जाँच थी, बीमारी की पुष्टि नहीं। पक्की बात डॉक्टर ही बता सकते हैं।",
    },
    "explain_short": {   # said when the patient cut in before hearing the explanation
        "en": "The important part is this. The photo of your eye from the camp was marked for a check by an eye specialist, and only the doctor can tell you more.",
        "hi": "ज़रूरी बात यह है कि कैंप में ली गई आपकी आँख की फ़ोटो देखकर विशेषज्ञ से जाँच कराने की सलाह दी गई है। पक्की बात डॉक्टर ही बता सकते हैं।",
    },
    "explain_recall": {
        "en": "Thank you, {name}. We spoke a few days ago about having your eye checked by a specialist. I am calling once more in case you would like to go.",
        "hi": "धन्यवाद, {name} जी। कुछ दिन पहले हमारी बात हुई थी कि आँखों के विशेषज्ञ से आपकी आँख की जाँच होनी है। मैं एक बार फिर पूछने के लिए फ़ोन कर रही हूँ।",
    },
    "explain_noshow": {
        "en": "Thank you, {name}. You had a time booked for your eye check at {hospital}, and it looks like you could not make it. That is all right, we can find another time.",
        "hi": "धन्यवाद, {name} जी। {hospital} में आपकी आँख की जाँच का समय तय था, लेकिन शायद आप पहुँच नहीं पाए। कोई बात नहीं, हम दूसरा समय देख सकते हैं।",
    },
    "what_found_1": {
        "en": "The screening only picks out photos that a specialist should look at, and yours was picked. What it means, the doctor can say after examining your eye.",
        "hi": "यह जाँच सिर्फ़ वे फ़ोटो चुनती है जिन्हें विशेषज्ञ को देखना चाहिए, और आपकी फ़ोटो चुनी गई है। इसका मतलब डॉक्टर आँख देखने के बाद ही बता सकते हैं।",
    },
    "what_found_2": {
        "en": "I do not have more detail than that, and I do not want to guess about your eyes. The doctor will explain it to you at the visit.",
        "hi": "मेरे पास इससे ज़्यादा जानकारी नहीं है, और मैं आपकी आँखों के बारे में अंदाज़ा नहीं लगाना चाहती। डॉक्टर आपको मिलकर समझाएँगे।",
    },
    "q_book": {
        "en": "Shall I find you a time at {hospital}?",
        "hi": "क्या मैं {hospital} में आपके लिए समय देखूँ?",
    },

    "q_book_again": {
        "en": "Shall I find you a time?",
        "hi": "क्या मैं आपके लिए समय देखूँ?",
    },

    # ---------- Answer bank: first answer, then a different second answer ----------
    "cost_1": {
        "en": "Cost is a fair worry. I do not know the exact charges, so I will not guess. If you have an Ayushman Bharat card, bring it, and the hospital desk will tell you what it covers.",
        "hi": "खर्च की चिंता होना स्वाभाविक है। मुझे सही खर्च नहीं पता, इसलिए मैं अंदाज़ा नहीं लगाऊँगी। अगर आपके पास आयुष्मान भारत कार्ड है तो साथ लाइए, अस्पताल के काउंटर पर बता देंगे कि उसमें क्या शामिल है।",
    },
    "cost_2": {
        "en": "I will ask a health worker to call you about the charges before the visit, so you can decide with the facts. You can keep a time until then.",
        "hi": "मैं एक स्वास्थ्य कार्यकर्ता से कहूँगी कि जाँच से पहले आपको खर्च के बारे में फ़ोन करें, ताकि आप सब जानकर फ़ैसला लें। तब तक आप एक समय रख सकते हैं।",
    },
    "travel_1": {
        "en": "I understand, the journey is not easy. The hospital is in {hospital_town}. Someone from home can come with you, and I can look for a day that suits you both.",
        "hi": "मैं समझती हूँ, आना-जाना आसान नहीं है। अस्पताल {hospital_town} में है। घर से कोई आपके साथ आ सकता है, और मैं ऐसा दिन देख सकती हूँ जो दोनों के लिए ठीक हो।",
    },
    "travel_2": {
        "en": "I will tell a health worker that travel is difficult for you, and they will call to see what can be done. You can keep a time until then.",
        "hi": "मैं स्वास्थ्य कार्यकर्ता को बताऊँगी कि आपके लिए आना मुश्किल है, वे फ़ोन करके देखेंगे कि क्या हो सकता है। तब तक आप एक समय रख सकते हैं।",
    },
    "sees_fine_1": {
        "en": "I am glad you can see well. Changes like this often cause no pain and no blurring in the beginning, so seeing well does not rule them out. That is why the camp team asked for a check.",
        "hi": "अच्छी बात है कि आपको ठीक दिखता है। ऐसे बदलाव में शुरू में अक्सर न दर्द होता है, न धुंधला दिखता है। इसलिए ठीक दिखने पर भी जाँच ज़रूरी हो सकती है। कैंप की टीम ने इसीलिए जाँच के लिए कहा है।",
    },
    "sees_fine_2": {
        "en": "It may turn out that everything is fine, and then you will know for sure. Only an eye examination can tell.",
        "hi": "हो सकता है सब ठीक निकले, तब आपको पक्का पता चल जाएगा। यह आँख की जाँच से ही पता चल सकता है।",
    },
    "fear_1": {
        "en": "It is natural to feel worried. This visit is for a check. The doctor will look at your eyes and explain what they see, and anything after that is your decision.",
        "hi": "घबराहट होना स्वाभाविक है। यह मुलाक़ात सिर्फ़ जाँच के लिए है। डॉक्टर आपकी आँखें देखकर समझाएँगे, और उसके बाद जो भी हो, फ़ैसला आपका होगा।",
    },
    "fear_2": {
        "en": "You do not have to go alone. Bring someone you trust, and ask the doctor every question you have.",
        "hi": "आपको अकेले जाने की ज़रूरत नहीं। किसी अपने को साथ लाइए, और डॉक्टर से अपने सारे सवाल पूछिए।",
    },
    "family_1": {
        "en": "Of course, please talk it over at home. I can keep a time for you now and send it by SMS so you can show them, or I can call again when they are with you.",
        "hi": "बिल्कुल, घर पर बात कर लीजिए। मैं अभी एक समय रखकर एसएमएस भेज सकती हूँ ताकि आप घर में दिखा सकें, या जब वे साथ हों तब दोबारा फ़ोन कर सकती हूँ।",
    },
    "family_2": {
        "en": "That is fine. If you tell me when they will be home, I will call then.",
        "hi": "ठीक है। अगर आप बता दें कि वे घर पर कब होंगे, तो मैं तभी फ़ोन करूँगी।",
    },
    "busy_1": {
        "en": "I understand, work cannot always wait. I can look for a day that fits around it.",
        "hi": "मैं समझती हूँ, काम हमेशा रुक नहीं सकता। मैं आपके काम के हिसाब से दिन देख सकती हूँ।",
    },
    "busy_2": {
        "en": "I can also offer a later date, when your work is lighter.",
        "hi": "मैं बाद की तारीख़ भी दे सकती हूँ, जब आपका काम कम हो।",
    },

    # ---------- Medical questions: never answered, always passed to a person ----------
    "medical_1": {
        "en": "That is a question for a doctor or health worker, and I should not guess. I am noting it down, and a health worker will call you about it.",
        "hi": "यह सवाल डॉक्टर या स्वास्थ्य कार्यकर्ता के लिए है, मुझे अंदाज़ा नहीं लगाना चाहिए। मैं इसे लिख रही हूँ, एक स्वास्थ्य कार्यकर्ता इस बारे में आपको फ़ोन करेंगे।",
    },
    "medical_2": {
        "en": "I have added that to your questions for the health worker.",
        "hi": "मैंने यह सवाल भी स्वास्थ्य कार्यकर्ता के लिए लिख लिया है।",
    },

    # ---------- Booking ----------
    "offer": {
        "en": "I have two times. First, {slot1}. Second, {slot2}.",
        "hi": "मेरे पास दो समय हैं। पहला, {slot1}। दूसरा, {slot2}।",
    },
    "offer_more": {
        "en": "No problem. Here are two later times. First, {slot1}. Second, {slot2}.",
        "hi": "कोई बात नहीं। दो और समय हैं। पहला, {slot1}। दूसरा, {slot2}।",
    },
    "q_slot": {
        "en": "Which one suits you, the first or the second?",
        "hi": "आपके लिए कौन सा ठीक रहेगा, पहला या दूसरा?",
    },
    "q_confirm": {
        "en": "That is {slot}, at {hospital}. Shall I book it?",
        "hi": "{slot}, {hospital} में। क्या मैं इसे पक्का कर दूँ?",
    },
    "booked": {
        "en": "It is booked: {slot}, at {hospital}. You will get an SMS with the address and what to bring. Thank you, and take care.",
        "hi": "समय पक्का हो गया: {slot}, {hospital} में। आपको एसएमएस में पता और साथ लाने की चीज़ें मिल जाएँगी। धन्यवाद, अपना ध्यान रखिए।",
    },
    "slot_taken": {
        "en": "Sorry, that time was just taken by someone else.",
        "hi": "माफ़ कीजिए, वह समय अभी किसी और ने ले लिया।",
    },
    "booking_failed": {
        "en": "Sorry, I could not save the booking just now. A health worker will call you to fix the time. Thank you.",
        "hi": "माफ़ कीजिए, अभी समय पक्का नहीं हो पाया। एक स्वास्थ्य कार्यकर्ता आपको फ़ोन करके समय तय करेंगे। धन्यवाद।",
    },
    "no_slots": {
        "en": "I have no other times right now. A health worker will call you to find a day that works. Thank you.",
        "hi": "अभी मेरे पास और समय नहीं है। एक स्वास्थ्य कार्यकर्ता आपको फ़ोन करके सही दिन तय करेंगे। धन्यवाद।",
    },

    # ---------- Exits ----------
    "q_callback": {
        "en": "When should I call, this evening or tomorrow morning?",
        "hi": "मैं कब फ़ोन करूँ, आज शाम को या कल सुबह?",
    },
    "callback_ack": {
        "en": "Of course.",
        "hi": "ज़रूर।",
    },
    "not_here": {
        "en": "All right. I need to speak with {name} directly.",
        "hi": "ठीक है। मुझे {name} जी से ही बात करनी है।",
    },
    "callback_done": {
        "en": "Thank you. I will call again then.",
        "hi": "धन्यवाद। मैं तब दोबारा फ़ोन करूँगी।",
    },
    "callback_default": {
        "en": "I will try again tomorrow morning. Thank you.",
        "hi": "मैं कल सुबह फिर फ़ोन करूँगी। धन्यवाद।",
    },
    "q_reason": {
        "en": "That is your choice. May I ask what makes it difficult? I may be able to help.",
        "hi": "यह आपका फ़ैसला है। क्या मैं पूछ सकती हूँ कि दिक्कत क्या है? शायद मैं कुछ मदद कर सकूँ।",
    },
    "refused_recall": {
        "en": "I understand, and I respect that. The camp team does still advise the check. I will call once more in three days. If you do not want that call, just tell us then. Thank you.",
        "hi": "मैं समझती हूँ, और आपके फ़ैसले का सम्मान करती हूँ। कैंप की टीम की सलाह अब भी यही है कि जाँच करा लें। मैं तीन दिन बाद एक बार और फ़ोन करूँगी। अगर आप नहीं चाहते, तो तब बता दीजिए। धन्यवाद।",
    },
    "refused_final": {
        "en": "I understand, and I respect that. I will not call about this again. A health worker may contact you once. Thank you.",
        "hi": "मैं समझती हूँ, और आपके फ़ैसले का सम्मान करती हूँ। मैं इस बारे में दोबारा फ़ोन नहीं करूँगी। एक स्वास्थ्य कार्यकर्ता एक बार संपर्क कर सकते हैं। धन्यवाद।",
    },
    "do_not_call": {
        "en": "Understood. You will not get any more automated calls from us. Sorry for the trouble, and thank you.",
        "hi": "ठीक है। अब हमारी तरफ़ से आपको कोई ऑटोमैटिक कॉल नहीं आएगी। परेशानी के लिए माफ़ कीजिए। धन्यवाद।",
    },
    "wrong_number": {
        "en": "Sorry for the trouble. I will correct our record. Thank you.",
        "hi": "परेशानी के लिए माफ़ कीजिए। मैं हमारी जानकारी ठीक करवा दूँगी। धन्यवाद।",
    },
    "already_seen": {
        "en": "That is good to hear. I will note it, and a health worker may call to update your record. Thank you, and take care.",
        "hi": "यह जानकर अच्छा लगा। मैं यह लिख लेती हूँ, जानकारी पूरी करने के लिए स्वास्थ्य कार्यकर्ता फ़ोन कर सकते हैं। धन्यवाद, अपना ध्यान रखिए।",
    },
    "human": {
        "en": "Of course. I am asking a health worker to call you back on this number. Thank you.",
        "hi": "ज़रूर। मैं एक स्वास्थ्य कार्यकर्ता से कह रही हूँ कि आपको इसी नंबर पर फ़ोन करें। धन्यवाद।",
    },
    "escalate": {
        "en": "I think a person can help you better than I can. A health worker will call you back on this number. Thank you.",
        "hi": "मुझे लगता है कि इसमें एक इंसान आपकी बेहतर मदद कर सकता है। एक स्वास्थ्य कार्यकर्ता आपको इसी नंबर पर फ़ोन करेंगे। धन्यवाद।",
    },
    "emergency": {
        "en": "Please do not wait for an appointment. Go to the nearest hospital now, or call 112 for emergency help. I am also alerting a health worker.",
        "hi": "कृपया अपॉइंटमेंट का इंतज़ार न करें। अभी नज़दीकी अस्पताल जाइए, या मदद के लिए 112 पर फ़ोन कीजिए। मैं स्वास्थ्य कार्यकर्ता को भी सूचना दे रही हूँ।",
    },

    # ---------- Repair ----------
    "unclear": {
        "en": "Sorry, I did not catch that.",
        "hi": "माफ़ कीजिए, मैं समझ नहीं पाई।",
    },

    # ---------- SMS (no mention of diabetes or a result: others may read the phone) ----------
    "sms": {
        "en": "{name}, your eye check is booked: {slot}, at {hospital}, {hospital_address}. Bring: camp slip, ID card, list of your medicines. Come with someone if you can. - {camp} eye camp",
        "hi": "{name} जी, आपकी आँखों की जाँच का समय: {slot}। {hospital}, {hospital_address}। साथ लाएँ: कैंप की पर्ची, पहचान पत्र, अपनी दवाओं की सूची। हो सके तो किसी को साथ लाएँ। - {camp} आँख कैंप",
    },
}


def export(path="CALL_SCRIPT.md"):
    out = ["# DRISHTI Call: full call script", "",
           "Generated from `script.py` by `python script.py`. Edit that file, not this one.", ""]
    for line_id, text in LINES.items():
        out += [f"**{line_id}**", "", f"- EN: {text['en']}", f"- HI: {text['hi']}", ""]
    Path(path).write_text("\n".join(out), encoding="utf-8")
    print(f"Wrote {path}: {len(LINES)} lines in 2 languages")


if __name__ == "__main__":
    export()
