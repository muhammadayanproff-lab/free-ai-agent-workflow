package com.freeaiagent.mobile;

import android.app.Activity;
import android.os.Bundle;
import android.webkit.WebChromeClient;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.webkit.WebResourceRequest;
import android.webkit.JavascriptInterface;
import android.content.Intent;
import android.net.Uri;
import android.content.SharedPreferences;
import android.util.Base64;
import android.graphics.Color;
import android.view.Window;
import androidx.fragment.app.FragmentActivity;
import androidx.biometric.BiometricManager;
import androidx.biometric.BiometricPrompt;
import androidx.core.content.ContextCompat;
import org.json.JSONObject;
import java.nio.charset.StandardCharsets;
import java.security.KeyStore;
import javax.crypto.Cipher;
import javax.crypto.KeyGenerator;
import javax.crypto.SecretKey;
import javax.crypto.spec.GCMParameterSpec;
import java.util.concurrent.Executor;

public class MainActivity extends FragmentActivity {
    private static final String KEY_ALIAS = "free_ai_agent_backend_key";
    private WebView webView;
    private BiometricPrompt biometricPrompt;
    private boolean authenticated = false;
    private boolean promptShowing = false;

    @Override public void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        requestWindowFeature(Window.FEATURE_NO_TITLE);
        getWindow().setStatusBarColor(Color.rgb(12, 15, 23));
        getWindow().setNavigationBarColor(Color.rgb(12, 15, 23));
        int authenticators = BiometricManager.Authenticators.BIOMETRIC_STRONG | BiometricManager.Authenticators.DEVICE_CREDENTIAL;
        if (BiometricManager.from(this).canAuthenticate(authenticators) != BiometricManager.BIOMETRIC_SUCCESS) {
            showSecurityRequirement(); return;
        }
        Executor executor = ContextCompat.getMainExecutor(this);
        biometricPrompt = new BiometricPrompt(this, executor, new BiometricPrompt.AuthenticationCallback() {
            @Override public void onAuthenticationSucceeded(BiometricPrompt.AuthenticationResult result) {
                promptShowing = false; authenticated = true; openDashboard();
            }
            @Override public void onAuthenticationError(int code, CharSequence message) {
                promptShowing = false; authenticated = false; finish();
            }
            @Override public void onAuthenticationFailed() { }
        });
        authenticate();
    }

    private void authenticate() {
        if (authenticated || promptShowing || biometricPrompt == null) return;
        promptShowing = true;
        BiometricPrompt.PromptInfo prompt = new BiometricPrompt.PromptInfo.Builder()
            .setTitle("Unlock Free AI Agent")
            .setSubtitle("Verify with fingerprint or your phone screen lock")
            .setAllowedAuthenticators(BiometricManager.Authenticators.BIOMETRIC_STRONG | BiometricManager.Authenticators.DEVICE_CREDENTIAL)
            .build();
        biometricPrompt.authenticate(prompt);
    }

    private void openDashboard() {
        if (webView != null) return;
        webView = new WebView(this);
        webView.setBackgroundColor(Color.rgb(12, 15, 23));
        webView.getSettings().setJavaScriptEnabled(true);
        webView.getSettings().setDomStorageEnabled(false);
        webView.getSettings().setAllowFileAccess(true);
        webView.getSettings().setAllowContentAccess(false);
        webView.addJavascriptInterface(new SecureBridge(), "NativeBridge");
        webView.setWebViewClient(new WebViewClient() {
            @Override public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest request) {
                Uri uri = request.getUrl();
                if ("file".equals(uri.getScheme()) && "android_asset".equals(uri.getHost())) return false;
                if ("https".equals(uri.getScheme()) || "http".equals(uri.getScheme())) {
                    startActivity(new Intent(Intent.ACTION_VIEW, uri)); return true;
                }
                return true;
            }
        });
        webView.setWebChromeClient(new WebChromeClient());
        setContentView(webView);
        webView.loadUrl("file:///android_asset/index.html");
    }

    private SecretKey getOrCreateKey() throws Exception {
        KeyStore ks = KeyStore.getInstance("AndroidKeyStore"); ks.load(null);
        if (ks.containsAlias(KEY_ALIAS)) return ((KeyStore.SecretKeyEntry) ks.getEntry(KEY_ALIAS, null)).getSecretKey();
        KeyGenerator generator = KeyGenerator.getInstance("AES", "AndroidKeyStore");
        android.security.keystore.KeyGenParameterSpec spec = new android.security.keystore.KeyGenParameterSpec.Builder(
            KEY_ALIAS, android.security.keystore.KeyProperties.PURPOSE_ENCRYPT | android.security.keystore.KeyProperties.PURPOSE_DECRYPT)
            .setBlockModes(android.security.keystore.KeyProperties.BLOCK_MODE_GCM)
            .setEncryptionPaddings(android.security.keystore.KeyProperties.ENCRYPTION_PADDING_NONE)
            .setRandomizedEncryptionRequired(true).build();
        generator.init(spec); return generator.generateKey();
    }

    private String encrypt(String value) throws Exception {
        Cipher cipher = Cipher.getInstance("AES/GCM/NoPadding"); cipher.init(Cipher.ENCRYPT_MODE, getOrCreateKey());
        byte[] encrypted = cipher.doFinal(value.getBytes(StandardCharsets.UTF_8));
        JSONObject out = new JSONObject();
        out.put("iv", Base64.encodeToString(cipher.getIV(), Base64.NO_WRAP));
        out.put("data", Base64.encodeToString(encrypted, Base64.NO_WRAP));
        return out.toString();
    }

    private String decrypt(String value) throws Exception {
        JSONObject stored = new JSONObject(value);
        byte[] iv = Base64.decode(stored.getString("iv"), Base64.NO_WRAP);
        byte[] data = Base64.decode(stored.getString("data"), Base64.NO_WRAP);
        Cipher cipher = Cipher.getInstance("AES/GCM/NoPadding");
        cipher.init(Cipher.DECRYPT_MODE, getOrCreateKey(), new GCMParameterSpec(128, iv));
        return new String(cipher.doFinal(data), StandardCharsets.UTF_8);
    }

    private class SecureBridge {
        @JavascriptInterface public boolean saveBackendConfig(String url, String token) {
            try {
                if (url == null || !url.matches("^https://[A-Za-z0-9.-]+(?::[0-9]+)?(?:/.*)?$") || token == null || token.length() < 24) return false;
                JSONObject config = new JSONObject(); config.put("url", url.replaceAll("/+$", "")); config.put("token", token);
                SharedPreferences prefs = getSharedPreferences("secure_backend", MODE_PRIVATE);
                return prefs.edit().putString("payload", encrypt(config.toString())).commit();
            } catch (Exception e) { return false; }
        }
        @JavascriptInterface public String getBackendConfig() {
            try {
                String payload = getSharedPreferences("secure_backend", MODE_PRIVATE).getString("payload", null);
                return payload == null ? "{}" : decrypt(payload);
            } catch (Exception e) { return "{}"; }
        }
        @JavascriptInterface public boolean clearBackendConfig() {
            return getSharedPreferences("secure_backend", MODE_PRIVATE).edit().clear().commit();
        }
    }

    private void showSecurityRequirement() {
        android.widget.TextView message = new android.widget.TextView(this);
        message.setText("Set up a secure screen lock and fingerprint on your phone to use this app.");
        message.setTextColor(Color.WHITE); message.setTextSize(18); message.setGravity(android.view.Gravity.CENTER);
        message.setPadding(32,32,32,32); message.setBackgroundColor(Color.rgb(12,15,23)); setContentView(message);
    }
    @Override protected void onPause() { super.onPause(); if (!promptShowing) authenticated = false; }
    @Override protected void onResume() { super.onResume(); if (!authenticated && biometricPrompt != null) authenticate(); }
    @Override public void onBackPressed() {
        if (!authenticated) finish();
        else if (webView != null && webView.canGoBack()) webView.goBack();
        else super.onBackPressed();
    }
}
