// مدرسہ پرو — موبائل ایپ (Expo + WebView)
// صرف نیچے SERVER_URL اپنے سرور کے ایڈریس سے بدلیں (https ضروری ہے تاکہ کیمرہ/QR چلے)
import React, { useRef, useState, useEffect } from "react";
import { BackHandler, ActivityIndicator, View, Text, TouchableOpacity, StyleSheet, Platform } from "react-native";
import { WebView } from "react-native-webview";
import { StatusBar } from "expo-status-bar";

const SERVER_URL = "https://your-madrasa-server.example.com";

export default function App() {
  const web = useRef(null);
  const [canBack, setCanBack] = useState(false);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    if (Platform.OS !== "android") return;
    const h = BackHandler.addEventListener("hardwareBackPress", () => {
      if (canBack && web.current) { web.current.goBack(); return true; }
      return false;
    });
    return () => h.remove();
  }, [canBack]);

  if (failed) {
    return (
      <View style={s.center}>
        <Text style={s.t}>انٹرنیٹ یا سرور سے رابطہ نہیں ہو سکا</Text>
        <TouchableOpacity style={s.btn} onPress={() => { setFailed(false); }}><Text style={s.bt}>دوبارہ کوشش کریں</Text></TouchableOpacity>
      </View>
    );
  }
  return (
    <View style={{ flex: 1, backgroundColor: "#f3f6fb" }}>
      <StatusBar style="dark" />
      <WebView
        ref={web}
        source={{ uri: SERVER_URL }}
        style={{ flex: 1, marginTop: Platform.OS === "android" ? 28 : 44 }}
        startInLoadingState
        renderLoading={() => <ActivityIndicator size="large" color="#0a8f6e" style={{ position: "absolute", top: "50%", alignSelf: "center" }} />}
        onNavigationStateChange={(n) => setCanBack(n.canGoBack)}
        onError={() => setFailed(true)}
        onHttpError={() => {}}
        javaScriptEnabled
        domStorageEnabled
        sharedCookiesEnabled
        allowsInlineMediaPlayback
        mediaPlaybackRequiresUserAction={false}
        mediaCapturePermissionGrantType="grant"
        geolocationEnabled={false}
        setSupportMultipleWindows={false}
      />
    </View>
  );
}
const s = StyleSheet.create({
  center: { flex: 1, alignItems: "center", justifyContent: "center", backgroundColor: "#f3f6fb", padding: 24 },
  t: { fontSize: 18, color: "#0b1730", marginBottom: 16, textAlign: "center" },
  btn: { backgroundColor: "#0a8f6e", paddingHorizontal: 22, paddingVertical: 12, borderRadius: 12 },
  bt: { color: "#fff", fontSize: 16 },
});
