package com.rj.reco;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.app.Service;
import android.content.Context;
import android.content.Intent;
import android.content.pm.ServiceInfo;
import android.media.MediaScannerConnection;
import android.net.wifi.WifiManager;
import android.os.Build;
import android.os.Handler;
import android.os.IBinder;
import android.os.Looper;
import android.os.PowerManager;

import com.chaquo.python.PyObject;

import org.json.JSONArray;
import org.json.JSONObject;

import java.util.HashSet;
import java.util.Set;

/** Keeps the app alive (screen off, app in background) while anything is recording or waiting. */
public class RecordService extends Service {
    static final String CHANNEL = "reco_recording";
    static final int NOTIF_ID = 1;
    static final String ACTION_STOP_ALL = "com.rj.reco.STOP_ALL";

    private final Handler handler = new Handler(Looper.getMainLooper());
    private PowerManager.WakeLock wakeLock;
    private WifiManager.WifiLock wifiLock;
    private final Set<String> scanned = new HashSet<>();
    private boolean running;

    @Override
    public void onCreate() {
        super.onCreate();
        NotificationManager nm = getSystemService(NotificationManager.class);
        nm.createNotificationChannel(new NotificationChannel(CHANNEL, "Recording", NotificationManager.IMPORTANCE_LOW));
    }

    @Override
    public int onStartCommand(Intent intent, int flags, int startId) {
        if (intent != null && ACTION_STOP_ALL.equals(intent.getAction())) {
            Engine.get(this).callAttr("stop_all");
        }
        Notification n = buildNotification("Starting...");
        if (Build.VERSION.SDK_INT >= 34) {
            startForeground(NOTIF_ID, n, ServiceInfo.FOREGROUND_SERVICE_TYPE_SPECIAL_USE);
        } else {
            startForeground(NOTIF_ID, n);
        }
        if (!running) {
            running = true;
            acquireLocks();
            handler.post(tick);
        }
        return START_NOT_STICKY;
    }

    private final Runnable tick = new Runnable() {
        @Override
        public void run() {
            PyObject engine = Engine.get(RecordService.this);
            int active = engine.callAttr("active_count").toInt();
            int recording = engine.callAttr("recording_count").toInt();
            scanFinishedFiles(engine);
            if (active == 0) {
                stopEverything();
                return;
            }
            String text = recording > 0
                    ? "Recording " + recording + " stream" + (recording > 1 ? "s" : "")
                    : "Waiting for " + active + " stream" + (active > 1 ? "s" : "") + " to go live";
            getSystemService(NotificationManager.class).notify(NOTIF_ID, buildNotification(text));
            handler.postDelayed(this, 3000);
        }
    };

    /** Make finished videos show up in Files / Gallery straight away. */
    private void scanFinishedFiles(PyObject engine) {
        try {
            JSONArray items = new JSONArray(engine.callAttr("snapshot").toString());
            for (int i = 0; i < items.length(); i++) {
                JSONObject o = items.getJSONObject(i);
                JSONArray files = o.getJSONArray("files");
                String current = o.getString("state").equals("recording") ? o.getString("path") : "";
                for (int j = 0; j < files.length(); j++) {
                    String f = files.getString(j);
                    if (!f.equals(current) && scanned.add(f)) {
                        MediaScannerConnection.scanFile(this, new String[]{f}, null, null);
                    }
                }
            }
        } catch (Exception ignored) {
        }
    }

    private Notification buildNotification(String text) {
        PendingIntent open = PendingIntent.getActivity(this, 0,
                new Intent(this, MainActivity.class), PendingIntent.FLAG_IMMUTABLE);
        PendingIntent stop = PendingIntent.getService(this, 1,
                new Intent(this, RecordService.class).setAction(ACTION_STOP_ALL), PendingIntent.FLAG_IMMUTABLE);
        return new Notification.Builder(this, CHANNEL)
                .setSmallIcon(android.R.drawable.presence_video_online)
                .setContentTitle("Reco")
                .setContentText(text)
                .setContentIntent(open)
                .setOngoing(true)
                .addAction(new Notification.Action.Builder((android.graphics.drawable.Icon) null, "Stop all", stop).build())
                .build();
    }

    private void acquireLocks() {
        PowerManager pm = (PowerManager) getSystemService(Context.POWER_SERVICE);
        wakeLock = pm.newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "reco:recording");
        wakeLock.acquire();
        WifiManager wm = (WifiManager) getApplicationContext().getSystemService(Context.WIFI_SERVICE);
        wifiLock = wm.createWifiLock(WifiManager.WIFI_MODE_FULL_HIGH_PERF, "reco:wifi");
        wifiLock.acquire();
    }

    private void stopEverything() {
        running = false;
        handler.removeCallbacks(tick);
        if (wakeLock != null && wakeLock.isHeld()) wakeLock.release();
        if (wifiLock != null && wifiLock.isHeld()) wifiLock.release();
        stopForeground(STOP_FOREGROUND_REMOVE);
        stopSelf();
    }

    @Override
    public void onDestroy() {
        if (running) stopEverything();
        super.onDestroy();
    }

    @Override
    public IBinder onBind(Intent intent) {
        return null;
    }
}
