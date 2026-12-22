package id.remotewebmonitor.hp;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.Intent;
import android.content.SharedPreferences;
import android.graphics.Color;
import android.graphics.Typeface;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.provider.Settings;
import android.text.InputType;
import android.view.Gravity;
import android.view.View;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.JsResult;
import android.webkit.WebChromeClient;
import android.webkit.WebViewClient;
import android.widget.Button;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.ProgressBar;
import android.widget.ScrollView;
import android.widget.TextView;
import android.widget.Toast;

import org.json.JSONObject;

import java.io.BufferedReader;
import java.io.File;
import java.io.FileOutputStream;
import java.io.InputStream;
import java.io.InputStreamReader;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;

/**
 * RemoteWebMonitor HP: kontrol Server Admin dari HP lewat dashboard web
 * yang disajikan server PC di jaringan lokal (port 8766).
 */
public class MainActivity extends Activity {
    private static final String APP_VERSION = "1.2.25";
    private static final String UPDATE_URL =
            "https://raw.githubusercontent.com/wandiapriliyandi/apk-wandi/main/remoteweb/version.json";

    private static final int BG = Color.parseColor("#0B1220");
    private static final int PANEL = Color.parseColor("#111C30");
    private static final int LINE = Color.parseColor("#22334F");
    private static final int TEXT = Color.parseColor("#E8EEF7");
    private static final int MUTED = Color.parseColor("#93A5BD");
    private static final int SKY = Color.parseColor("#38BDF8");
    private static final int PRIMARY = Color.parseColor("#0369A1");

    private SharedPreferences prefs;
    private WebView webView;
    private ProgressBar progress;
    private boolean pageFailed;
    private boolean dashboardMode;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        prefs = getSharedPreferences("remoteweb", MODE_PRIVATE);
        // Kode akses yang sudah tersimpan dipakai otomatis: aplikasi langsung
        // membuka dashboard, kode hanya diminta pertama kali atau bila salah.
        String savedToken = prefs.getString("token", "");
        if (savedToken == null || savedToken.trim().isEmpty()) {
            showSetup("");
        } else {
            if (prefs.getString("host", "").isEmpty()) {
                prefs.edit().putString("host",
                        "https://remoteweb-hub.wandiapriliyandi.workers.dev").commit();
            }
            showDashboard();
        }
        checkUpdate();
    }

    private int dp(int v) {
        return Math.round(v * getResources().getDisplayMetrics().density);
    }

    private TextView text(String s, float size, int color, boolean bold) {
        TextView t = new TextView(this);
        t.setText(s);
        t.setTextSize(size);
        t.setTextColor(color);
        if (bold) t.setTypeface(Typeface.DEFAULT_BOLD);
        return t;
    }

    private Button button(String label, boolean primary) {
        Button b = new Button(this);
        b.setText(label);
        b.setTextColor(primary ? Color.WHITE : TEXT);
        b.setBackgroundColor(primary ? PRIMARY : PANEL);
        b.setAllCaps(false);
        b.setMinHeight(dp(48));
        return b;
    }

    private EditText input(String hint, String value, int inputType) {
        EditText e = new EditText(this);
        e.setHint(hint);
        e.setText(value);
        e.setTextColor(TEXT);
        e.setHintTextColor(MUTED);
        e.setBackgroundColor(PANEL);
        e.setPadding(dp(14), dp(12), dp(14), dp(12));
        e.setInputType(inputType);
        e.setSingleLine(true);
        return e;
    }

    /** Layar isi alamat server PC (pertama kali / ganti server). */
    private void showSetup(String error) {
        dashboardMode = false;
        webView = null;
        LinearLayout root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setBackgroundColor(BG);
        root.setPadding(dp(22), dp(36), dp(22), dp(22));

        boolean hasToken = !prefs.getString("token", "").trim().isEmpty();
        root.addView(text(hasToken ? "Pengaturan" : "RemoteWebMonitor", 26, TEXT, true));
        TextView sub = text(hasToken
                ? "Kode akses dan alamat hub tersimpan di HP ini. Ubah di sini bila perlu, "
                + "aplikasi tetap langsung masuk dashboard tiap dibuka."
                : "Kontrol PC client dari mana pun lewat Cloudflare: "
                + "lihat aktivitas browser, atur situs terlarang, tutup tab, "
                + "matikan atau restart PC.", 15, MUTED, false);
        sub.setPadding(0, dp(8), 0, dp(26));
        root.addView(sub);

        root.addView(text("Alamat server PC", 13, SKY, true));
        final EditText hostInput = input("Alamat hub Cloudflare",
                prefs.getString("host", "https://remoteweb-hub.wandiapriliyandi.workers.dev"),
                InputType.TYPE_CLASS_TEXT);
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        lp.topMargin = dp(6);
        root.addView(hostInput, lp);

        TextView help = text("Tiap PC client terhubung langsung ke hub Cloudflare ini, "
                + "jadi HP bisa mengontrol dari mana pun. Alamat hub sudah terisi, "
                + "tinggal isi kode akses admin di bawah.", 13, MUTED, false);
        help.setPadding(0, dp(10), 0, dp(18));
        root.addView(help);

        root.addView(text("Port", 13, SKY, true));
        final EditText portInput = input("8766",
                prefs.getString("port", "8766"), InputType.TYPE_CLASS_NUMBER);
        LinearLayout.LayoutParams lp2 = new LinearLayout.LayoutParams(dp(140),
                LinearLayout.LayoutParams.WRAP_CONTENT);
        lp2.topMargin = dp(6);
        root.addView(portInput, lp2);

        TextView tokenLabel = text("Kode akses admin", 13, SKY, true);
        tokenLabel.setPadding(0, dp(18), 0, 0);
        root.addView(tokenLabel);
        final EditText tokenInput = input("Kode akses admin RemoteWebMonitor",
                prefs.getString("token", ""), InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS);
        LinearLayout.LayoutParams lpToken = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        lpToken.topMargin = dp(6);
        root.addView(tokenInput, lpToken);
        TextView tokenHelp = text("Kode ini hanya untuk HP admin. "
                + "PC client memakai token client tersendiri di alamat wss-nya.", 13, MUTED, false);
        tokenHelp.setPadding(0, dp(8), 0, 0);
        root.addView(tokenHelp);

        if (error != null && !error.isEmpty()) {
            TextView err = text(error, 14, Color.parseColor("#F87171"), false);
            err.setPadding(0, dp(16), 0, 0);
            root.addView(err);
        }

        Button connect = button(hasToken ? "Simpan" : "Hubungkan", true);
        LinearLayout.LayoutParams lp3 = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        lp3.topMargin = dp(26);
        connect.setOnClickListener(v -> {
            String host = cleanHost(hostInput.getText().toString());
            String port = portInput.getText().toString().trim();
            if (host.isEmpty()) {
                Toast.makeText(this, "Isi dulu alamat IP server PC.", Toast.LENGTH_SHORT).show();
                return;
            }
            if (port.isEmpty()) port = "8766";
            // commit() supaya kode tersimpan permanen sebelum dashboard dibuka.
            prefs.edit().putString("host", host).putString("port", port)
                    .putString("token", tokenInput.getText().toString().replaceAll("\\s+", "")).commit();
            showDashboard();
        });
        root.addView(connect, lp3);

        Button update = button("Periksa Update", false);
        LinearLayout.LayoutParams lpU = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        lpU.topMargin = dp(12);
        update.setOnClickListener(v -> {
            Toast.makeText(this, "Memeriksa update... versi terpasang " + APP_VERSION,
                    Toast.LENGTH_SHORT).show();
            checkUpdate(true);
        });
        root.addView(update, lpU);

        TextView ver = text("Versi terpasang " + APP_VERSION, 12, MUTED, false);
        ver.setGravity(Gravity.CENTER);
        ver.setPadding(0, dp(22), 0, 0);
        root.addView(ver);

        ScrollView scroll = new ScrollView(this);
        scroll.setBackgroundColor(BG);
        scroll.addView(root);
        setContentView(scroll);
    }

    private String cleanHost(String raw) {
        String h = raw == null ? "" : raw.trim();
        while (h.endsWith("/")) h = h.substring(0, h.length() - 1);
        if (h.startsWith("http://") || h.startsWith("https://")) {
            return h; // alamat penuh (mis. tunnel https), pakai apa adanya
        }
        int slash = h.indexOf('/');
        if (slash >= 0) h = h.substring(0, slash);
        int colon = h.lastIndexOf(':');
        if (colon > 0 && h.substring(colon + 1).matches("\\d+")) {
            prefs.edit().putString("port", h.substring(colon + 1)).apply();
            h = h.substring(0, colon);
        }
        return h.trim();
    }

    private String serverUrl() {
        String host = prefs.getString("host", "");
        String base = (host.startsWith("http://") || host.startsWith("https://"))
                ? host + "/"
                : "http://" + host + ":" + prefs.getString("port", "8766") + "/";
        String token = prefs.getString("token", "");
        if (token != null && !token.isEmpty()) {
            base += "?token=" + Uri.encode(token);
        }
        return base;
    }

    /** Dashboard server PC di WebView, dengan bar atas kecil. */
    private void showDashboard() {
        dashboardMode = true;
        pageFailed = false;
        LinearLayout root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setBackgroundColor(BG);

        LinearLayout bar = new LinearLayout(this);
        bar.setOrientation(LinearLayout.HORIZONTAL);
        bar.setGravity(Gravity.CENTER_VERTICAL);
        bar.setPadding(dp(14), dp(8), dp(8), dp(8));
        bar.setBackgroundColor(BG);
        TextView title = text("RemoteWebMonitor", 16, TEXT, true);
        bar.addView(title, new LinearLayout.LayoutParams(0,
                LinearLayout.LayoutParams.WRAP_CONTENT, 1f));
        Button reload = button("Muat Ulang", false);
        reload.setOnClickListener(v -> { if (webView != null) webView.reload(); });
        bar.addView(reload);
        Button change = button("Pengaturan", false);
        change.setOnClickListener(v -> showSetup(""));
        LinearLayout.LayoutParams lpChange = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.WRAP_CONTENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        lpChange.leftMargin = dp(8);
        bar.addView(change, lpChange);
        root.addView(bar);

        View divider = new View(this);
        divider.setBackgroundColor(LINE);
        root.addView(divider, new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, dp(1)));

        progress = new ProgressBar(this, null, android.R.attr.progressBarStyleHorizontal);
        progress.setIndeterminate(true);
        root.addView(progress, new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, dp(3)));

        webView = new WebView(this);
        webView.setBackgroundColor(BG);
        WebSettings ws = webView.getSettings();
        ws.setJavaScriptEnabled(true);
        ws.setDomStorageEnabled(true);
        ws.setCacheMode(WebSettings.LOAD_NO_CACHE);
        ws.setLoadWithOverviewMode(true);
        ws.setUseWideViewPort(true);
        // Tanpa ini confirm()/alert() dashboard mati diam-diam di WebView,
        // tombol Push Aturan Global tidak pernah jalan.
        webView.setWebChromeClient(new WebChromeClient() {
            @Override
            public boolean onJsConfirm(WebView view, String url, String message, JsResult result) {
                new AlertDialog.Builder(MainActivity.this)
                        .setMessage(message)
                        .setPositiveButton("Ya", (d, w) -> result.confirm())
                        .setNegativeButton("Batal", (d, w) -> result.cancel())
                        .setOnCancelListener(d -> result.cancel())
                        .show();
                return true;
            }

            @Override
            public boolean onJsAlert(WebView view, String url, String message, JsResult result) {
                new AlertDialog.Builder(MainActivity.this)
                        .setMessage(message)
                        .setPositiveButton("OK", (d, w) -> result.confirm())
                        .setOnCancelListener(d -> result.confirm())
                        .show();
                return true;
            }
        });
        webView.setWebViewClient(new WebViewClient() {
            @Override
            public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest request) {
                String url = request.getUrl() == null ? "" : request.getUrl().toString();
                String host = prefs.getString("host", "");
                if (url.startsWith(host) || url.contains("remoteweb-hub")) {
                    // Sesi tetap tersimpan: navigasi hub tanpa token ditempeli
                    // kode tersimpan, tidak pernah jatuh ke layar login.
                    String token = prefs.getString("token", "");
                    if (!token.trim().isEmpty() && !url.contains("token=")) {
                        String sep = url.contains("?") ? "&" : "?";
                        view.loadUrl(url + sep + "token=" + Uri.encode(token.trim()));
                        return true;
                    }
                    return false;
                }
                // Link history/link client dibuka di browser HP, bukan di
                // WebView dashboard, supaya error situs luar tidak melempar
                // aplikasi ke halaman kode akses.
                try {
                    startActivity(new Intent(Intent.ACTION_VIEW, Uri.parse(url)));
                } catch (Exception e) {
                    Toast.makeText(MainActivity.this,
                            "Tidak ada browser untuk membuka link itu.", Toast.LENGTH_LONG).show();
                }
                return true;
            }

            @Override
            public void onPageFinished(WebView view, String url) {
                progress.setVisibility(View.GONE);
                if (url != null && url.contains("remoteweb-hub")) {
                    // Dashboard adalah akar: riwayat WebView dibersihkan supaya
                    // Back tidak nyangkut ke halaman web/login lama.
                    view.clearHistory();
                }
                view.evaluateJavascript(
                        "(document.body&&document.body.innerText.indexOf('Masukkan kode akses admin')>=0)?'login':'ok'",
                        value -> {
                            if (value != null && value.contains("login") && !pageFailed) {
                                pageFailed = true;
                                showSetup("Kode akses tersimpan tidak diterima server. "
                                        + "Isi kode yang benar, sesudah itu tidak diminta lagi.");
                            }
                        });
            }

            @Override
            public void onReceivedError(WebView view, WebResourceRequest request,
                                        WebResourceError error) {
                String failedUrl = request.getUrl() == null ? "" : request.getUrl().toString();
                boolean hubUrl = failedUrl.contains("remoteweb-hub")
                        || failedUrl.startsWith(prefs.getString("host", "\0"));
                if (request.isForMainFrame() && hubUrl && !pageFailed) {
                    pageFailed = true;
                    showSetup("Tidak bisa terhubung ke server. "
                            + "Periksa koneksi internet HP, alamat hub, dan kode akses admin.");
                }
            }
        });
        root.addView(webView, new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, 0, 1f));
        setContentView(root);
        webView.clearCache(true);
        webView.loadUrl(serverUrl());
    }

    @Override
    public void onBackPressed() {
        if (dashboardMode && webView != null) {
            String url = webView.getUrl() == null ? "" : webView.getUrl();
            String host = prefs.getString("host", "");
            boolean onDashboard = url.startsWith(host) || url.contains("remoteweb-hub");
            if (!onDashboard && webView.canGoBack()) {
                // Sedang membuka link client di dalam aplikasi: kembali ke dashboard.
                webView.goBack();
                return;
            }
            // Dari dashboard Back keluar aplikasi, tidak ke halaman kode akses.
            finish();
            return;
        }
        if (!prefs.getString("token", "").trim().isEmpty()) {
            // Back dari Pengaturan kembali ke dashboard.
            showDashboard();
            return;
        }
        super.onBackPressed();
    }

    // -- Pembaruan otomatis dari katalog myApk ---------------------------

    private void checkUpdate() { checkUpdate(false); }

    private void checkUpdate(boolean manual) {
        new Thread(() -> {
            try {
                HttpURLConnection c = (HttpURLConnection) new URL(UPDATE_URL).openConnection();
                c.setConnectTimeout(6000);
                c.setReadTimeout(6000);
                StringBuilder sb = new StringBuilder();
                try (BufferedReader r = new BufferedReader(new InputStreamReader(
                        c.getInputStream(), StandardCharsets.UTF_8))) {
                    String line;
                    while ((line = r.readLine()) != null) sb.append(line);
                }
                JSONObject j = new JSONObject(sb.toString());
                String latest = j.optString("version", "");
                String apk = j.optString("apk", "");
                String notes = j.optString("notes", "");
                if (!apk.isEmpty() && isNewer(latest, APP_VERSION)) {
                    runOnUiThread(() -> new AlertDialog.Builder(this)
                            .setTitle("Versi baru " + latest + " (terpasang " + APP_VERSION + ")")
                            .setMessage(notes.isEmpty()
                                    ? "Ada pembaruan RemoteWebMonitor." : notes)
                            .setPositiveButton("Perbarui", (d, w) -> downloadUpdate(apk))
                            .setNegativeButton("Nanti", null)
                            .show());
                } else if (manual) {
                    runOnUiThread(() -> Toast.makeText(this,
                            "Sudah versi terbaru (" + APP_VERSION + ").", Toast.LENGTH_LONG).show());
                }
            } catch (Exception ignored) {
                if (manual) {
                    runOnUiThread(() -> Toast.makeText(this,
                            "Gagal memeriksa update, periksa internet HP.", Toast.LENGTH_LONG).show());
                }
                // Tanpa internet / katalog belum ada: aplikasi tetap jalan.
            }
        }).start();
    }

    private boolean isNewer(String a, String b) {
        try {
            String[] pa = a.split("\\."), pb = b.split("\\.");
            for (int i = 0; i < Math.max(pa.length, pb.length); i++) {
                int x = i < pa.length ? Integer.parseInt(pa[i].replaceAll("\\D", "")) : 0;
                int y = i < pb.length ? Integer.parseInt(pb[i].replaceAll("\\D", "")) : 0;
                if (x != y) return x > y;
            }
            return false;
        } catch (Exception e) {
            return false;
        }
    }

    private void downloadUpdate(String apkUrl) {
        Toast.makeText(this, "Mengunduh pembaruan...", Toast.LENGTH_SHORT).show();
        new Thread(() -> {
            try {
                File out = new File(getCacheDir(), "update.apk");
                HttpURLConnection c = (HttpURLConnection) new URL(apkUrl).openConnection();
                c.setConnectTimeout(15000);
                c.setReadTimeout(60000);
                try (InputStream in = c.getInputStream();
                     FileOutputStream fos = new FileOutputStream(out)) {
                    byte[] buf = new byte[64 * 1024];
                    int n;
                    while ((n = in.read(buf)) > 0) fos.write(buf, 0, n);
                }
                runOnUiThread(() -> installUpdate(out));
            } catch (Exception e) {
                runOnUiThread(() -> Toast.makeText(this,
                        "Unduhan pembaruan gagal. Coba lagi nanti.", Toast.LENGTH_LONG).show());
            }
        }).start();
    }

    private void installUpdate(File apk) {
        if (Build.VERSION.SDK_INT >= 26 && !getPackageManager().canRequestPackageInstalls()) {
            Toast.makeText(this, "Izinkan pemasangan dari aplikasi ini, lalu buka lagi.",
                    Toast.LENGTH_LONG).show();
            startActivity(new Intent(Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES,
                    Uri.parse("package:" + getPackageName())));
            return;
        }
        Uri uri = Uri.parse("content://id.remotewebmonitor.hp.apkprovider/update.apk");
        Intent intent = new Intent(Intent.ACTION_VIEW);
        intent.setDataAndType(uri, "application/vnd.android.package-archive");
        intent.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION | Intent.FLAG_ACTIVITY_NEW_TASK);
        startActivity(intent);
    }
}
