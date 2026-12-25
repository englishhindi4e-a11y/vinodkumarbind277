# AutoClip Bot — बिना कोड एडिट किए स्वचालित क्लिपिंग और पोस्टिंग सिस्टम

यह सिस्टम आपके द्वारा दिए गए किसी भी **YouTube चैनल URL**, **वेबसाइट URL**, या **चैनल/वेबसाइट के नाम** को पढ़ता है, उससे मैचिंग वीडियो (जैसे `GTA`) ढूंढता है, **OpusClip** या **Klap** API से शॉर्ट क्लिप बनवाता है, और फिर **YouTube Shorts** व **Instagram Reels** पर अपने-आप पोस्ट करता है।

**सबसे बड़ा फ़ायदा:** एक बार सेटअप करने के बाद आपको दोबारा कभी Python कोड एडिट करने की ज़रूरत नहीं पड़ेगी।

## 1. इंस्टॉलेशन

```bash
pip install -r requirements.txt
```

## 2. API कीज़ सेट करें (`.env`)

`.env.example` फ़ाइल को कॉपी करके `.env` नाम से सेव करें और अपनी असली कीज़ भरें:
- `YOUTUBE_API_KEY`: Google Cloud Console से **YouTube Data API v3** कीज़।
- `OPUSCLIP_API_KEY` (या `KLAP_API_KEY`): जिस क्लिपिंग टूल का उपयोग करना हो उसकी API Key।
- `IG_USER_ID` और `IG_ACCESS_TOKEN`: Instagram Professional/Business अकाउंट के लिए Meta Graph API टोकन।
- YouTube Shorts अपलोड के लिए Google Cloud Console से OAuth Desktop Credentials डाउनलोड करके `client_secret.json` के नाम से इसी फ़ोल्डर में रखें।

## 3. नए चैनल या वेबसाइट जोड़ें (बिना कोड छुए)

आप सीधे `sources.txt` में एक लाइन में एक नाम/लिंक लिख सकते हैं, या नीचे दी गई कमांड चला सकते हैं:

```bash
python manager.py add "https://www.youtube.com/@TechnoGamerzOfficial"
python manager.py add "Techno Gamerz"
python manager.py list
python manager.py status
```

बॉट हर साइकल में `sources.txt` और `config.json` को अपने-आप दोबारा पढ़ता है, इसलिए नया नाम या कीवर्ड जोड़ने पर बॉट रीस्टार्ट करने की भी ज़रूरत नहीं पड़ती।

## 4. सेटिंग्स बदलें (`config.json`)

- `keywords`: किन टॉपिक के वीडियो चुनने हैं (डिफ़ॉल्ट: `GTA`, `GTA 5`, `GTA V`, `GTA RP`, `GTA 6`, `GTA VI`)।
- `clip_provider`: `"opusclip"` या `"klap"`।
- `youtube_privacy_status`: टेस्टिंग के लिए `"private"` रखा है; लाइव करने पर `"public"` करें।
- `dry_run`: सुरक्षा के लिए डिफ़ॉल्ट रूप से `true` है (पहले बिना पोस्ट किए लॉग में दिखाएगा कि कौन से वीडियो चुने गए)। असली क्लिपिंग और पोस्टिंग चालू करने के लिए इसे `false` करें।

## 5. बैकग्राउंड में चलाएँ

पहले `dry_run: true` रखकर टेस्ट करें:
```bash
python bot.py
```

**Windows (बैकग्राउंड):**
```powershell
Start-Process pythonw -ArgumentList "bot.py"
```

**Linux / Server (बैकग्राउंड):**
```bash
nohup python3 bot.py > /dev/null 2>&1 &
```

सारे लॉग `logs/bot.log` में और डुप्लिकेट रोकने वाला डेटा `bot_state.db` में सेव होता है।
