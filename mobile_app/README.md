# مدرسہ پرو — موبائل ایپ (Expo WebView)

یہ ایپ آپ کے چلتے ہوئے مدرسہ پرو سرور کو ایپ کی شکل میں کھولتی ہے۔ سب سے آسان طریقہ تو PWA ہے (براؤزر ← «انسٹال کریں»)، لیکن Play Store/APK چاہیے تو:

1. `App.js` میں `SERVER_URL` اپنے سرور کا https ایڈریس لکھیں۔
2. `npm install`
3. ٹیسٹ: `npx expo start` اور فون میں Expo Go سے QR اسکین کریں۔
4. APK: `npm i -g eas-cli` ← `eas login` ← `eas build -p android --profile preview`

نوٹ: یہ حصہ اس ماحول میں چلا کر ٹیسٹ نہیں کیا جا سکا۔ پہلی بار Android فون پر کیمرہ/QR اسکین ضرور جانچ لیں۔
