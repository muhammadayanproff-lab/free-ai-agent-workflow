package com.freeaiagent.mobile;

import android.app.Activity;
import android.os.Bundle;
import android.webkit.WebChromeClient;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.graphics.Color;
import android.view.Window;
import androidx.biometric.BiometricManager;
import androidx.biometric.BiometricPrompt;
import androidx.core.content.ContextCompat;
import java.util.concurrent.Executor;

public class MainActivity extends Activity {
    private WebView webView;
    private BiometricPrompt biometricPrompt;
    private boolean authenticated = false;
    private boolean promptShowing = false;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        requestWindowFeature(Window.FEATURE_NO_TITLE);
        getWindow().setStatusBarColor(Color.rgb(12, 15, 23));
        getWindow().setNavigationBarColor(Color.rgb(12, 15, 23));
        getWindow().getDecorView().setSystemUiVisibility(0);

        int authenticators = BiometricManager.Authenticators.BIOMETRIC_STRONG
                | BiometricManager.Authenticators.DEVICE_CREDENTIAL;
        BiometricManager manager = BiometricManager.from(this);
        if (manager.canAuthenticate(authenticators) != BiometricManager.BIOMETRIC_SUCCESS) {
            showSecurityRequirement();
            return;
        }

        Executor executor = ContextCompat.getMainExecutor(this);
        biometricPrompt = new BiometricPrompt(this, executor,
            new BiometricPrompt.AuthenticationCallback() {
                @Override
                public void onAuthenticationSucceeded(BiometricPrompt.AuthenticationResult result) {
                    promptShowing = false;
                    authenticated = true;
                    openDashboard();
                }

                @Override
                public void onAuthenticationError(int errorCode, CharSequence errString) {
                    promptShowing = false;
                    authenticated = false;
                    finish();
                }

                @Override
                public void onAuthenticationFailed() {
                    // Keep the system prompt open so the user can retry.
                }
            });
        authenticate();
    }

    private void authenticate() {
        if (authenticated || promptShowing || biometricPrompt == null) return;
        promptShowing = true;
        BiometricPrompt.PromptInfo prompt = new BiometricPrompt.PromptInfo.Builder()
            .setTitle("Unlock Free AI Agent")
            .setSubtitle("Verify with fingerprint or your phone screen lock")
            .setAllowedAuthenticators(
                BiometricManager.Authenticators.BIOMETRIC_STRONG
                | BiometricManager.Authenticators.DEVICE_CREDENTIAL)
            .build();
        biometricPrompt.authenticate(prompt);
    }

    private void openDashboard() {
        if (webView != null) return;
        webView = new WebView(this);
        webView.setBackgroundColor(Color.rgb(12, 15, 23));
        webView.getSettings().setJavaScriptEnabled(true);
        webView.getSettings().setDomStorageEnabled(true);
        webView.getSettings().setAllowFileAccess(true);
        webView.setWebViewClient(new WebViewClient());
        webView.setWebChromeClient(new WebChromeClient());
        setContentView(webView);
        webView.loadUrl("file:///android_asset/index.html");
    }

    private void showSecurityRequirement() {
        android.widget.TextView message = new android.widget.TextView(this);
        message.setText("Set up a secure screen lock and fingerprint on your phone to use this app. App access stays locked until device authentication is available.");
        message.setTextColor(Color.WHITE);
        message.setTextSize(18);
        message.setGravity(android.view.Gravity.CENTER);
        message.setPadding(32, 32, 32, 32);
        message.setBackgroundColor(Color.rgb(12, 15, 23));
        setContentView(message);
    }

    @Override
    protected void onPause() {
        super.onPause();
        if (!promptShowing) authenticated = false;
    }

    @Override
    protected void onResume() {
        super.onResume();
        if (!authenticated && biometricPrompt != null) authenticate();
    }

    @Override
    public void onBackPressed() {
        if (!authenticated) {
            finish();
        } else if (webView != null && webView.canGoBack()) {
            webView.goBack();
        } else {
            super.onBackPressed();
        }
    }
}
