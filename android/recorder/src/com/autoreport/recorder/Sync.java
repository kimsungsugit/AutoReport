package com.autoreport.recorder;

import android.app.AlarmManager;
import android.app.PendingIntent;
import android.app.job.JobInfo;
import android.app.job.JobScheduler;
import android.content.ComponentName;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.util.Base64;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.InputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.util.HashSet;
import java.util.List;
import java.util.Set;

/** 포털에서 회의 목록을 받아 시작·종료 시각에 알람을 건다. */
final class Sync {
    static final int JOB_ID = 1001;
    static final String ACTION_START = "com.autoreport.recorder.MEETING_START";
    static final String ACTION_END = "com.autoreport.recorder.MEETING_END";

    private Sync() {
    }

    static void scheduleJob(Context c) {
        JobScheduler js = c.getSystemService(JobScheduler.class);
        if (js == null) return;
        JobInfo job = new JobInfo.Builder(JOB_ID, new ComponentName(c, SyncJob.class))
                .setPeriodic(15 * 60 * 1000L)
                .setRequiredNetworkType(JobInfo.NETWORK_TYPE_ANY)
                .setPersisted(true)
                .build();
        js.schedule(job);
    }

    /** 네트워크로 받아 와 저장하고 알람을 다시 건다. 실패하면 사람이 읽을 글을 돌려준다. */
    static String fetch(Context c) {
        SharedPreferences p = Store.prefs(c);
        if (!Store.configured(c)) return "아직 설정되지 않았습니다 (PC 허브가 USB로 넣어 줍니다)";
        HttpURLConnection conn = null;
        try {
            URL url = new URL(p.getString("url", "") + "/api/phone/meetings");
            conn = (HttpURLConnection) url.openConnection();
            conn.setConnectTimeout(15000);
            conn.setReadTimeout(15000);
            String auth = p.getString("user", "") + ":" + p.getString("pass", "");
            conn.setRequestProperty("Authorization", "Basic " + Base64.encodeToString(auth.getBytes(StandardCharsets.UTF_8), Base64.NO_WRAP));
            conn.setRequestProperty("User-Agent", "AutoReport-Recorder/1");
            int code = conn.getResponseCode();
            if (code != 200) return "포털 응답 " + code;
            InputStream in = conn.getInputStream();
            ByteArrayOutputStream buf = new ByteArrayOutputStream();
            byte[] chunk = new byte[8192];
            int n;
            while ((n = in.read(chunk)) > 0) buf.write(chunk, 0, n);
            JSONObject body = new JSONObject(buf.toString("UTF-8"));
            JSONArray arr = body.optJSONArray("meetings");
            Store.saveMeetings(c, arr == null ? new JSONArray() : arr);
            scheduleAlarms(c);
            return "";
        } catch (Exception e) {
            return "받아 오지 못했습니다: " + e.getClass().getSimpleName();
        } finally {
            if (conn != null) conn.disconnect();
        }
    }

    private static PendingIntent alarmIntent(Context c, String action, String id, int flags) {
        Intent i = new Intent(c, AlarmReceiver.class).setAction(action).putExtra("id", id);
        int req = (action + id).hashCode();
        return PendingIntent.getBroadcast(c, req, i, flags | PendingIntent.FLAG_IMMUTABLE);
    }

    static void scheduleAlarms(Context c) {
        AlarmManager am = c.getSystemService(AlarmManager.class);
        if (am == null) return;
        SharedPreferences p = Store.prefs(c);
        Set<String> old = new HashSet<>(p.getStringSet("alarms", new HashSet<>()));
        Set<String> now = new HashSet<>();
        long t = System.currentTimeMillis();
        List<Store.Meeting> list = Store.meetings(c);
        for (Store.Meeting m : list) {
            if (m.end < t) continue;
            if (m.start > t - 5 * 60 * 1000L) set(am, c, ACTION_START, m.id, Math.max(m.start - 60 * 1000L, t + 2000));
            set(am, c, ACTION_END, m.id, Math.max(m.end, t + 2000));
            now.add(m.id);
        }
        for (String id : old) {
            if (now.contains(id)) continue;
            for (String action : new String[]{ACTION_START, ACTION_END}) {
                PendingIntent pi = alarmIntent(c, action, id, PendingIntent.FLAG_NO_CREATE);
                if (pi != null) am.cancel(pi);
            }
        }
        p.edit().putStringSet("alarms", now).apply();
    }

    private static void set(AlarmManager am, Context c, String action, String id, long at) {
        PendingIntent pi = alarmIntent(c, action, id, PendingIntent.FLAG_UPDATE_CURRENT);
        if (am.canScheduleExactAlarms()) am.setExactAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, at, pi);
        else am.setAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, at, pi);
    }
}
