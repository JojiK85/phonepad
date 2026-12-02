package com.phonepad.controller;

import android.annotation.SuppressLint;
import android.app.Activity;
import android.content.Context;
import android.graphics.Color;
import android.hardware.Sensor;
import android.hardware.SensorEvent;
import android.hardware.SensorEventListener;
import android.hardware.SensorManager;
import android.os.Build;
import android.os.Bundle;
import android.os.VibrationEffect;
import android.os.Vibrator;
import android.view.View;
import android.view.Window;
import android.view.WindowManager;
import android.webkit.JavascriptInterface;
import android.webkit.WebChromeClient;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;

import org.json.JSONArray;
import org.json.JSONObject;

import java.net.DatagramPacket;
import java.net.DatagramSocket;
import java.net.Inet4Address;
import java.net.InetAddress;
import java.net.InterfaceAddress;
import java.net.NetworkInterface;
import java.nio.charset.StandardCharsets;
import java.util.Enumeration;
import java.util.LinkedHashSet;
import java.util.Locale;
import java.util.Set;

public class MainActivity extends Activity implements SensorEventListener {
    private static final int DISCOVERY_PORT = 8767;
    private static final byte[] PROBE_MAGIC = "PHONEPAD_DISCOVER".getBytes(StandardCharsets.UTF_8);

    private WebView webView;
    private SensorManager sensorManager;
    private Sensor gyroSensor;
    private Sensor accelSensor;
    private Vibrator vibrator;
    private volatile boolean sensorsRequested = false;

    private float lastGx = 0f, lastGy = 0f, lastGz = 0f;
    private float lastAx = 0f, lastAy = 9.81f, lastAz = 0f;
    private long lastSensorPushMs = 0L;

    @SuppressLint({"SetJavaScriptEnabled", "AddJavascriptInterface"})
    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        requestWindowFeature(Window.FEATURE_NO_TITLE);
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);

        sensorManager = (SensorManager) getSystemService(Context.SENSOR_SERVICE);
        if (sensorManager != null) {
            gyroSensor = sensorManager.getDefaultSensor(Sensor.TYPE_GYROSCOPE);
            accelSensor = sensorManager.getDefaultSensor(Sensor.TYPE_ACCELEROMETER);
        }
        vibrator = (Vibrator) getSystemService(Context.VIBRATOR_SERVICE);

        webView = new WebView(this);
        webView.setBackgroundColor(Color.parseColor("#090d14"));
        webView.setOverScrollMode(View.OVER_SCROLL_NEVER);
        webView.setWebViewClient(new WebViewClient());
        webView.setWebChromeClient(new WebChromeClient());

        WebSettings settings = webView.getSettings();
        settings.setJavaScriptEnabled(true);
        settings.setDomStorageEnabled(true);
        settings.setAllowFileAccess(true);
        settings.setAllowFileAccessFromFileURLs(true);
        settings.setAllowUniversalAccessFromFileURLs(true);
        settings.setMixedContentMode(WebSettings.MIXED_CONTENT_ALWAYS_ALLOW);
        settings.setUseWideViewPort(true);
        settings.setLoadWithOverviewMode(true);
        settings.setBuiltInZoomControls(false);
        settings.setDisplayZoomControls(false);

        webView.addJavascriptInterface(new NativeBridge(), "PhonePadNative");
        setContentView(webView);
        webView.loadUrl("file:///android_asset/web/index.html");
    }

    @Override
    protected void onResume() {
        super.onResume();
        if (sensorsRequested) {
            registerSensors();
        }
    }

    @Override
    protected void onPause() {
        super.onPause();
        if (sensorManager != null) {
            sensorManager.unregisterListener(this);
        }
    }

    @Override
    protected void onDestroy() {
        if (sensorManager != null) {
            sensorManager.unregisterListener(this);
        }
        if (webView != null) {
            webView.destroy();
        }
        super.onDestroy();
    }

    @Override
    public void onBackPressed() {
        if (webView != null && webView.canGoBack()) {
            webView.goBack();
        } else {
            super.onBackPressed();
        }
    }

    private void registerSensors() {
        if (sensorManager == null) return;
        if (gyroSensor != null) {
            sensorManager.registerListener(this, gyroSensor, SensorManager.SENSOR_DELAY_GAME);
        }
        if (accelSensor != null) {
            sensorManager.registerListener(this, accelSensor, SensorManager.SENSOR_DELAY_GAME);
        }
    }

    @Override
    public void onSensorChanged(SensorEvent event) {
        if (!sensorsRequested || webView == null) return;
        if (event.sensor.getType() == Sensor.TYPE_GYROSCOPE) {
            float radToDeg = (float) (180.0 / Math.PI);
            lastGx = event.values[0] * radToDeg;
            lastGy = event.values[1] * radToDeg;
            lastGz = event.values[2] * radToDeg;
        } else if (event.sensor.getType() == Sensor.TYPE_ACCELEROMETER) {
            lastAx = event.values[0];
            lastAy = event.values[1];
            lastAz = event.values[2];
        }

        long now = System.currentTimeMillis();
        if (now - lastSensorPushMs < 16L) return;
        lastSensorPushMs = now;

        final String js = String.format(
                Locale.US,
                "if(window.__onNativeMotion){window.__onNativeMotion(%.3f,%.3f,%.3f,%.3f,%.3f,%.3f);}",
                lastGx, lastGy, lastGz, lastAx, lastAy, lastAz
        );
        runOnUiThread(() -> {
            if (webView != null) {
                webView.evaluateJavascript(js, null);
            }
        });
    }

    @Override
    public void onAccuracyChanged(Sensor sensor, int accuracy) {
        // Not needed
    }

    public final class NativeBridge {
        @JavascriptInterface
        public void vibrate(int ms) {
            if (vibrator == null || ms <= 0) return;
            try {
                if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
                    vibrator.vibrate(VibrationEffect.createOneShot(ms, VibrationEffect.DEFAULT_AMPLITUDE));
                } else {
                    vibrator.vibrate(ms);
                }
            } catch (Exception ignored) {
            }
        }

        @JavascriptInterface
        public void setSensorsEnabled(boolean enabled) {
            sensorsRequested = enabled;
            runOnUiThread(() -> {
                if (enabled) {
                    registerSensors();
                } else if (sensorManager != null) {
                    sensorManager.unregisterListener(MainActivity.this);
                }
            });
        }

        @JavascriptInterface
        public void setFullscreen(boolean enable) {
            runOnUiThread(() -> {
                View decor = getWindow().getDecorView();
                if (enable) {
                    decor.setSystemUiVisibility(
                            View.SYSTEM_UI_FLAG_IMMERSIVE_STICKY
                                    | View.SYSTEM_UI_FLAG_FULLSCREEN
                                    | View.SYSTEM_UI_FLAG_HIDE_NAVIGATION
                                    | View.SYSTEM_UI_FLAG_LAYOUT_STABLE
                                    | View.SYSTEM_UI_FLAG_LAYOUT_FULLSCREEN
                                    | View.SYSTEM_UI_FLAG_LAYOUT_HIDE_NAVIGATION
                    );
                } else {
                    decor.setSystemUiVisibility(View.SYSTEM_UI_FLAG_VISIBLE);
                }
            });
        }

        @JavascriptInterface
        public String discoverHosts() {
            Set<String> discovered = new LinkedHashSet<>();
            Set<InetAddress> targets = new LinkedHashSet<>();
            try {
                targets.add(InetAddress.getByName("255.255.255.255"));
            } catch (Exception ignored) {
            }

            Set<String> fallbackCandidates = new LinkedHashSet<>();
            try {
                Enumeration<NetworkInterface> ifaces = NetworkInterface.getNetworkInterfaces();
                while (ifaces != null && ifaces.hasMoreElements()) {
                    NetworkInterface iface = ifaces.nextElement();
                    if (!iface.isUp() || iface.isLoopback()) continue;
                    for (InterfaceAddress ia : iface.getInterfaceAddresses()) {
                        InetAddress addr = ia.getAddress();
                        if (!(addr instanceof Inet4Address) || addr.isLoopbackAddress()) continue;
                        if (ia.getBroadcast() != null) {
                            targets.add(ia.getBroadcast());
                        }
                        String ip = addr.getHostAddress();
                        if (ip != null) {
                            int lastDot = ip.lastIndexOf('.');
                            if (lastDot > 0) {
                                String prefix = ip.substring(0, lastDot + 1);
                                fallbackCandidates.add(prefix + "1");
                                fallbackCandidates.add(prefix + "2");
                                try {
                                    targets.add(InetAddress.getByName(prefix + "255"));
                                } catch (Exception ignored) {
                                }
                            }
                        }
                    }
                }
            } catch (Exception ignored) {
            }

            try (DatagramSocket sock = new DatagramSocket()) {
                sock.setBroadcast(true);
                sock.setSoTimeout(180);
                for (InetAddress target : targets) {
                    try {
                        DatagramPacket pkt = new DatagramPacket(
                                PROBE_MAGIC, PROBE_MAGIC.length, target, DISCOVERY_PORT
                        );
                        sock.send(pkt);
                    } catch (Exception ignored) {
                    }
                }

                long deadline = System.currentTimeMillis() + 450L;
                byte[] buf = new byte[2048];
                while (System.currentTimeMillis() < deadline) {
                    DatagramPacket resp = new DatagramPacket(buf, buf.length);
                    try {
                        sock.receive(resp);
                        String body = new String(
                                resp.getData(), 0, resp.getLength(), StandardCharsets.UTF_8
                        );
                        JSONObject json = new JSONObject(body);
                        if ("phonepad".equals(json.optString("app"))) {
                            if (resp.getAddress() != null) {
                                discovered.add(resp.getAddress().getHostAddress());
                            }
                            JSONArray ips = json.optJSONArray("ips");
                            if (ips != null) {
                                for (int i = 0; i < ips.length(); i++) {
                                    String candidate = ips.optString(i, "").trim();
                                    if (!candidate.isEmpty()) discovered.add(candidate);
                                }
                            }
                        }
                    } catch (Exception timeoutOrBadPacket) {
                        break;
                    }
                }
            } catch (Exception ignored) {
            }

            discovered.addAll(fallbackCandidates);
            JSONArray out = new JSONArray();
            for (String ip : discovered) {
                out.put(ip);
            }
            return out.toString();
        }
    }
}
