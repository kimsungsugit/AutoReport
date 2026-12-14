package com.autoreport.recorder;

import android.app.Notification;
import android.app.NotificationManager;
import android.app.Service;
import android.content.ContentResolver;
import android.content.ContentValues;
import android.content.Intent;
import android.content.pm.ServiceInfo;
import android.media.MediaRecorder;
import android.net.Uri;
import android.os.Handler;
import android.os.IBinder;
import android.os.Looper;
import android.os.ParcelFileDescriptor;
import android.os.PowerManager;
import android.provider.MediaStore;

import java.text.SimpleDateFormat;
import java.util.Date;
import java.util.Locale;
import java.util.TimeZone;

/**
 * 마이크 녹음 서비스. Recordings/Voice Recorder 에 "회의_이름_날짜시각.m4a" 로 저장하고,
 * 그 폴더는 Syncthing 이 PC 로 보내 회의록이 된다. 최대 4시간이면 스스로 멈춘다.
 */
public class RecordService extends Service {
    private static final long MAX_MS = 4L * 60 * 60 * 1000;
    private static volatile boolean recording = false;

    private MediaRecorder recorder;
    private ParcelFileDescriptor pfd;
    private Uri uri;
    private String fileName = "";
    private PowerManager.WakeLock wakeLock;
    private final Handler handler = new Handler(Looper.getMainLooper());
    private final Runnable maxStop = this::finishRecording;

    static boolean isRecording() {
        return recording;
    }

    @Override
    public IBinder onBind(Intent intent) {
        return null;
    }

    @Override
    public int onStartCommand(Intent intent, int flags, int startId) {
        String action = intent == null ? "" : intent.getAction();
        if (RecordActivity.START.equals(action)) {
            String name = intent.getStringExtra("name");
            startForeground(Notify.ID_RECORDING, ongoing(name == null ? "회의" : name), ServiceInfo.FOREGROUND_SERVICE_TYPE_MICROPHONE);
            if (!recording) begin(name == null ? "회의" : name);
        } else {
            finishRecording();
        }
        return START_NOT_STICKY;
    }

    private Notification ongoing(String name) {
        Notify.channels(this);
        return new Notification.Builder(this, Notify.CH_RECORDING)
                .setSmallIcon(android.R.drawable.ic_btn_speak_now)
                .setContentTitle("녹음 중: " + name)
                .setUsesChronometer(true)
                .setWhen(System.currentTimeMillis())
                .setOngoing(true)
                .setContentIntent(Notify.openApp(this))
                .addAction(new Notification.Action.Builder(null, "녹음 종료", Notify.record(this, RecordActivity.STOP, "", name)).build())
                .build();
    }

    private static String safe(String s) {
        String t = s.replaceAll("[\\\\/:*?\"<>|\\n\\r\\t]", " ").trim();
        return t.length() > 40 ? t.substring(0, 40) : t;
    }

    private void begin(String name) {
        try {
            SimpleDateFormat f = new SimpleDateFormat("yyMMdd_HHmm", Locale.KOREA);
            f.setTimeZone(TimeZone.getTimeZone("Asia/Seoul"));
            fileName = "회의_" + safe(name) + "_" + f.format(new Date()) + ".m4a";
            ContentValues v = new ContentValues();
            v.put(MediaStore.Audio.Media.DISPLAY_NAME, fileName);
            v.put(MediaStore.Audio.Media.MIME_TYPE, "audio/mp4");
            v.put(MediaStore.Audio.Media.RELATIVE_PATH, "Recordings/Voice Recorder/");
            v.put(MediaStore.Audio.Media.IS_PENDING, 1);
            ContentResolver cr = getContentResolver();
            uri = cr.insert(MediaStore.Audio.Media.getContentUri(MediaStore.VOLUME_EXTERNAL_PRIMARY), v);
            if (uri == null) throw new IllegalStateException("저장 위치를 만들지 못함");
            pfd = cr.openFileDescriptor(uri, "w");
            recorder = new MediaRecorder(this);
            recorder.setAudioSource(MediaRecorder.AudioSource.MIC);
            recorder.setOutputFormat(MediaRecorder.OutputFormat.MPEG_4);
            recorder.setAudioEncoder(MediaRecorder.AudioEncoder.AAC);
            recorder.setAudioChannels(1);
            recorder.setAudioSamplingRate(32000);
            recorder.setAudioEncodingBitRate(64000);
            recorder.setOutputFile(pfd.getFileDescriptor());
            recorder.prepare();
            recorder.start();
            recording = true;
            PowerManager pm = getSystemService(PowerManager.class);
            if (pm != null) {
                wakeLock = pm.newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "recorder:meeting");
                wakeLock.acquire(MAX_MS + 60000);
            }
            handler.postDelayed(maxStop, MAX_MS);
            Store.prefs(this).edit().putString("last_error", "").putString("current", fileName).apply();
        } catch (Exception e) {
            Store.prefs(this).edit().putString("last_error", "녹음 시작 실패: " + e.getMessage()).apply();
            cleanup(false);
            stopForeground(STOP_FOREGROUND_REMOVE);
            stopSelf();
        }
    }

    private void finishRecording() {
        handler.removeCallbacks(maxStop);
        boolean had = recording;
        cleanup(had);
        stopForeground(STOP_FOREGROUND_REMOVE);
        if (had) Notify.saved(this, fileName);
        stopSelf();
    }

    private void cleanup(boolean keep) {
        recording = false;
        try {
            if (recorder != null) recorder.stop();
        } catch (Exception ignored) {
            keep = false;
        }
        if (recorder != null) recorder.release();
        recorder = null;
        try {
            if (pfd != null) pfd.close();
        } catch (Exception ignored) {
            // 닫기 실패는 무시
        }
        pfd = null;
        if (uri != null) {
            ContentResolver cr = getContentResolver();
            if (keep) {
                ContentValues v = new ContentValues();
                v.put(MediaStore.Audio.Media.IS_PENDING, 0);
                cr.update(uri, v, null, null);
            } else {
                cr.delete(uri, null, null);
            }
        }
        uri = null;
        if (wakeLock != null && wakeLock.isHeld()) wakeLock.release();
        wakeLock = null;
        Store.prefs(this).edit().putString("current", "").apply();
        NotificationManager nm = getSystemService(NotificationManager.class);
        if (nm != null) nm.cancel(Notify.ID_RECORDING);
    }

    @Override
    public void onDestroy() {
        if (recording) cleanup(true);
        super.onDestroy();
    }
}
