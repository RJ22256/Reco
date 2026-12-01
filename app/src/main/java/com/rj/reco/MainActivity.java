package com.rj.reco;

import android.Manifest;
import android.app.Activity;
import android.content.ClipData;
import android.content.ClipboardManager;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.graphics.Color;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.os.Environment;
import android.os.Handler;
import android.os.Looper;
import android.provider.DocumentsContract;
import android.text.InputType;
import android.util.TypedValue;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.view.inputmethod.EditorInfo;
import android.widget.Button;
import android.widget.CheckBox;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;
import android.widget.Toast;

import com.chaquo.python.PyObject;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.File;
import java.util.HashMap;
import java.util.HashSet;
import java.util.Locale;
import java.util.Map;
import java.util.Set;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

public class MainActivity extends Activity {
    private static final int BG = Color.parseColor("#121212");
    private static final int CARD = Color.parseColor("#1E1E1E");
    private static final int ACCENT = Color.parseColor("#E53935");
    private static final int MUTED = Color.parseColor("#9E9E9E");

    private final Handler handler = new Handler(Looper.getMainLooper());
    private PyObject engine;
    private EditText linkInput;
    private CheckBox waitBox;
    private Button recordBtn;
    private TextView emptyText;
    private LinearLayout list;
    private final Map<Integer, Row> rows = new HashMap<>();
    private String pendingLink;

    public static File outputDir() {
        return new File(Environment.getExternalStoragePublicDirectory(Environment.DIRECTORY_DOWNLOADS), "Reco");
    }

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        getWindow().setStatusBarColor(BG);
        getWindow().setNavigationBarColor(BG);
        setContentView(buildUi());
        askPermissions();
        handleShare(getIntent());

        recordBtn.setEnabled(false);
        recordBtn.setText("Loading...");
        new Thread(() -> {
            PyObject e = Engine.get(this);
            handler.post(() -> {
                engine = e;
                recordBtn.setEnabled(true);
                recordBtn.setText("●  RECORD");
                if (pendingLink != null) {
                    linkInput.setText(pendingLink);
                    pendingLink = null;
                }
                handler.post(refresh);
            });
        }).start();
    }

    @Override
    protected void onNewIntent(Intent intent) {
        super.onNewIntent(intent);
        handleShare(intent);
    }

    /** "Share" a link from the browser or another app straight into Reco. */
    private void handleShare(Intent intent) {
        if (intent == null || !Intent.ACTION_SEND.equals(intent.getAction())) return;
        String text = intent.getStringExtra(Intent.EXTRA_TEXT);
        String link = extractLink(text);
        if (link == null) return;
        if (engine == null) pendingLink = link;
        else linkInput.setText(link);
    }

    private static String extractLink(String text) {
        if (text == null) return null;
        Matcher m = Pattern.compile("https?://\\S+").matcher(text);
        return m.find() ? m.group() : null;
    }

    // ------------------------------------------------------------------ UI
    private View buildUi() {
        LinearLayout root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setBackgroundColor(BG);
        root.setPadding(dp(18), dp(28), dp(18), dp(12));

        TextView title = text("Reco", 30, Color.WHITE);
        title.setTypeface(Typeface.DEFAULT_BOLD);
        root.addView(title);
        TextView sub = text("Paste a live stream link and tap Record", 14, MUTED);
        sub.setPadding(0, 0, 0, dp(16));
        root.addView(sub);

        LinearLayout inputRow = new LinearLayout(this);
        inputRow.setOrientation(LinearLayout.HORIZONTAL);
        linkInput = new EditText(this);
        linkInput.setHint("https://chaturbate.com/...");
        linkInput.setHintTextColor(Color.parseColor("#666666"));
        linkInput.setTextColor(Color.WHITE);
        linkInput.setSingleLine(true);
        linkInput.setInputType(InputType.TYPE_TEXT_VARIATION_URI);
        linkInput.setImeOptions(EditorInfo.IME_ACTION_GO);
        linkInput.setBackground(rounded(CARD, 12));
        linkInput.setPadding(dp(14), dp(14), dp(14), dp(14));
        linkInput.setOnEditorActionListener((v, id, ev) -> {
            startRecording();
            return true;
        });
        inputRow.addView(linkInput, new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1));
        Button paste = smallButton("Paste");
        paste.setOnClickListener(v -> pasteFromClipboard());
        LinearLayout.LayoutParams plp = new LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.MATCH_PARENT);
        plp.leftMargin = dp(8);
        inputRow.addView(paste, plp);
        root.addView(inputRow);

        waitBox = new CheckBox(this);
        waitBox.setText("If offline, wait and record when it goes live");
        waitBox.setTextColor(Color.parseColor("#DDDDDD"));
        waitBox.setChecked(true);
        waitBox.setPadding(0, dp(8), 0, dp(8));
        root.addView(waitBox);

        recordBtn = new Button(this);
        recordBtn.setText("●  RECORD");
        recordBtn.setTextColor(Color.WHITE);
        recordBtn.setTextSize(TypedValue.COMPLEX_UNIT_SP, 18);
        recordBtn.setTypeface(Typeface.DEFAULT_BOLD);
        recordBtn.setBackground(rounded(ACCENT, 14));
        recordBtn.setOnClickListener(v -> startRecording());
        root.addView(recordBtn, new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, dp(56)));

        LinearLayout header = new LinearLayout(this);
        header.setGravity(Gravity.CENTER_VERTICAL);
        header.setPadding(0, dp(22), 0, dp(6));
        TextView recTitle = text("Recordings", 18, Color.WHITE);
        recTitle.setTypeface(Typeface.DEFAULT_BOLD);
        header.addView(recTitle, new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1));
        Button openFolder = smallButton("Open folder");
        openFolder.setOnClickListener(v -> openFolder());
        header.addView(openFolder);
        root.addView(header);

        TextView where = text("Saved to Download/Reco", 12, MUTED);
        root.addView(where);

        ScrollView scroll = new ScrollView(this);
        list = new LinearLayout(this);
        list.setOrientation(LinearLayout.VERTICAL);
        list.setPadding(0, dp(8), 0, dp(8));
        emptyText = text("Nothing recording yet.", 14, MUTED);
        emptyText.setPadding(0, dp(24), 0, 0);
        emptyText.setGravity(Gravity.CENTER_HORIZONTAL);
        list.addView(emptyText);
        scroll.addView(list);
        root.addView(scroll, new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, 0, 1));
        return root;
    }

    private class Row {
        LinearLayout view;
        TextView name, status, detail;
        Button action;
        String state = "";
    }

    private Row makeRow(int id) {
        Row r = new Row();
        r.view = new LinearLayout(this);
        r.view.setOrientation(LinearLayout.HORIZONTAL);
        r.view.setGravity(Gravity.CENTER_VERTICAL);
        r.view.setBackground(rounded(CARD, 12));
        r.view.setPadding(dp(14), dp(12), dp(10), dp(12));
        LinearLayout texts = new LinearLayout(this);
        texts.setOrientation(LinearLayout.VERTICAL);
        r.name = text("", 15, Color.WHITE);
        r.name.setTypeface(Typeface.DEFAULT_BOLD);
        r.name.setSingleLine(true);
        r.status = text("", 13, MUTED);
        r.detail = text("", 12, MUTED);
        texts.addView(r.name);
        texts.addView(r.status);
        texts.addView(r.detail);
        r.view.addView(texts, new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1));
        r.action = smallButton("Stop");
        r.action.setOnClickListener(v -> {
            if (engine == null) return;
            if (r.state.equals("done") || r.state.equals("error")) {
                engine.callAttr("remove", id);
                list.removeView(r.view);
                rows.remove(id);
            } else {
                engine.callAttr("stop", id);
            }
        });
        r.view.addView(r.action);
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        lp.topMargin = dp(8);
        list.addView(r.view, 0, lp);
        return r;
    }

    private final Runnable refresh = new Runnable() {
        @Override
        public void run() {
            if (engine != null) render();
            handler.postDelayed(this, 1000);
        }
    };

    private void render() {
        try {
            JSONArray items = new JSONArray(engine.callAttr("snapshot").toString());
            Set<Integer> seen = new HashSet<>();
            for (int i = 0; i < items.length(); i++) {
                JSONObject o = items.getJSONObject(i);
                int id = o.getInt("id");
                seen.add(id);
                Row r = rows.get(id);
                if (r == null) {
                    r = makeRow(id);
                    rows.put(id, r);
                }
                r.state = o.getString("state");
                r.name.setText(o.getString("name"));
                String dot;
                int color;
                switch (r.state) {
                    case "recording": dot = "● "; color = ACCENT; break;
                    case "waiting": dot = "◌ "; color = Color.parseColor("#FFB300"); break;
                    case "error": dot = "✕ "; color = Color.parseColor("#EF5350"); break;
                    case "done": dot = "✓ "; color = Color.parseColor("#66BB6A"); break;
                    default: dot = "… "; color = MUTED;
                }
                r.status.setText(dot + o.getString("message"));
                r.status.setTextColor(color);
                int files = o.getJSONArray("files").length();
                String size = formatBytes(o.getLong("bytes"));
                if (r.state.equals("recording")) {
                    r.detail.setText(formatTime(o.getInt("seconds")) + "  ·  " + size);
                } else if (files > 0) {
                    r.detail.setText(files + " file" + (files > 1 ? "s" : "") + " · " + size);
                } else {
                    r.detail.setText(o.getString("url"));
                }
                boolean finished = r.state.equals("done") || r.state.equals("error");
                r.action.setText(finished ? "Remove" : "Stop");
            }
            for (Integer id : new HashSet<>(rows.keySet())) {
                if (!seen.contains(id)) {
                    list.removeView(rows.remove(id).view);
                }
            }
            emptyText.setVisibility(rows.isEmpty() ? View.VISIBLE : View.GONE);
        } catch (Exception ignored) {
        }
    }

    // ------------------------------------------------------------------ actions
    private void startRecording() {
        if (engine == null) return;
        String link = extractLink(linkInput.getText().toString().trim());
        if (link == null) {
            Toast.makeText(this, "Paste a link starting with http", Toast.LENGTH_SHORT).show();
            return;
        }
        File dir = outputDir();
        dir.mkdirs();
        engine.callAttr("start", link, dir.getAbsolutePath(), waitBox.isChecked());
        Intent svc = new Intent(this, RecordService.class);
        if (Build.VERSION.SDK_INT >= 26) startForegroundService(svc);
        else startService(svc);
        linkInput.setText("");
        render();
    }

    private void pasteFromClipboard() {
        ClipboardManager cm = (ClipboardManager) getSystemService(CLIPBOARD_SERVICE);
        ClipData clip = cm.getPrimaryClip();
        if (clip != null && clip.getItemCount() > 0) {
            CharSequence t = clip.getItemAt(0).coerceToText(this);
            String link = extractLink(t == null ? null : t.toString());
            linkInput.setText(link != null ? link : (t == null ? "" : t.toString()));
        }
    }

    private void openFolder() {
        try {
            Uri uri = DocumentsContract.buildDocumentUri("com.android.externalstorage.documents", "primary:Download/Reco");
            Intent i = new Intent(Intent.ACTION_VIEW);
            i.setDataAndType(uri, DocumentsContract.Document.MIME_TYPE_DIR);
            i.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);
            startActivity(i);
        } catch (Exception e) {
            try {
                startActivity(new Intent(android.app.DownloadManager.ACTION_VIEW_DOWNLOADS));
            } catch (Exception e2) {
                Toast.makeText(this, "Open your Files app → Download → Reco", Toast.LENGTH_LONG).show();
            }
        }
    }

    private void askPermissions() {
        if (Build.VERSION.SDK_INT >= 33
                && checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED) {
            requestPermissions(new String[]{Manifest.permission.POST_NOTIFICATIONS}, 1);
        }
        if (Build.VERSION.SDK_INT <= 29
                && checkSelfPermission(Manifest.permission.WRITE_EXTERNAL_STORAGE) != PackageManager.PERMISSION_GRANTED) {
            requestPermissions(new String[]{Manifest.permission.WRITE_EXTERNAL_STORAGE}, 2);
        }
    }

    // ------------------------------------------------------------------ helpers
    private int dp(int v) {
        return (int) TypedValue.applyDimension(TypedValue.COMPLEX_UNIT_DIP, v, getResources().getDisplayMetrics());
    }

    private TextView text(String s, int sp, int color) {
        TextView t = new TextView(this);
        t.setText(s);
        t.setTextSize(TypedValue.COMPLEX_UNIT_SP, sp);
        t.setTextColor(color);
        return t;
    }

    private Button smallButton(String label) {
        Button b = new Button(this);
        b.setText(label);
        b.setAllCaps(false);
        b.setTextColor(Color.WHITE);
        b.setBackground(rounded(Color.parseColor("#2C2C2C"), 10));
        b.setPadding(dp(14), 0, dp(14), 0);
        b.setMinHeight(dp(44));
        b.setMinimumHeight(dp(44));
        return b;
    }

    private GradientDrawable rounded(int color, int radiusDp) {
        GradientDrawable d = new GradientDrawable();
        d.setColor(color);
        d.setCornerRadius(dp(radiusDp));
        return d;
    }

    private static String formatBytes(long b) {
        if (b >= 1_000_000_000L) return String.format(Locale.US, "%.2f GB", b / 1e9);
        if (b >= 1_000_000L) return String.format(Locale.US, "%.0f MB", b / 1e6);
        return String.format(Locale.US, "%.0f KB", b / 1e3);
    }

    private static String formatTime(int s) {
        return String.format(Locale.US, "%d:%02d:%02d", s / 3600, (s / 60) % 60, s % 60);
    }

    @Override
    protected void onDestroy() {
        handler.removeCallbacksAndMessages(null);
        super.onDestroy();
    }
}
