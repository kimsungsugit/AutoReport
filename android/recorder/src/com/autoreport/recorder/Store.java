package com.autoreport.recorder;

import android.content.Context;
import android.content.SharedPreferences;

import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

import java.text.SimpleDateFormat;
import java.util.ArrayList;
import java.util.Date;
import java.util.List;
import java.util.Locale;
import java.util.TimeZone;

/** 설정(포털 주소·계정)과 받아 온 회의 목록을 기기 안에만 보관한다. */
final class Store {
    static final String PREFS = "recorder";

    static final class Meeting {
        final String id;
        final String name;
        final long start;
        final long end;
        final String kind;

        Meeting(String id, String name, long start, long end, String kind) {
            this.id = id;
            this.name = name;
            this.start = start;
            this.end = end;
            this.kind = kind;
        }
    }

    private Store() {
    }

    static SharedPreferences prefs(Context c) {
        return c.getSharedPreferences(PREFS, Context.MODE_PRIVATE);
    }

    static boolean configured(Context c) {
        SharedPreferences p = prefs(c);
        return !p.getString("url", "").isEmpty() && !p.getString("user", "").isEmpty() && !p.getString("pass", "").isEmpty();
    }

    static void saveConfig(Context c, String url, String user, String pass) {
        prefs(c).edit().putString("url", url.replaceAll("/+$", "")).putString("user", user).putString("pass", pass).apply();
    }

    static long parseIso(String iso) {
        if (iso == null || iso.isEmpty()) return 0;
        String s = iso.replace("Z", "+0000").replaceAll("\\.\\d+", "");
        if (s.length() > 5 && (s.charAt(s.length() - 3) == ':') && (s.charAt(s.length() - 6) == '+' || s.charAt(s.length() - 6) == '-')) {
            s = s.substring(0, s.length() - 3) + s.substring(s.length() - 2);
        }
        try {
            SimpleDateFormat f = new SimpleDateFormat("yyyy-MM-dd'T'HH:mm:ssZ", Locale.US);
            f.setTimeZone(TimeZone.getTimeZone("UTC"));
            Date d = f.parse(s);
            return d == null ? 0 : d.getTime();
        } catch (Exception e) {
            return 0;
        }
    }

    static void saveMeetings(Context c, JSONArray arr) {
        prefs(c).edit().putString("meetings", arr.toString()).putLong("synced_at", System.currentTimeMillis()).apply();
    }

    static List<Meeting> meetings(Context c) {
        List<Meeting> out = new ArrayList<>();
        try {
            JSONArray arr = new JSONArray(prefs(c).getString("meetings", "[]"));
            for (int i = 0; i < arr.length(); i++) {
                JSONObject o = arr.getJSONObject(i);
                long start = parseIso(o.optString("start"));
                long end = parseIso(o.optString("end"));
                if (start <= 0) continue;
                if (end <= start) end = start + 60L * 60 * 1000;
                out.add(new Meeting(o.optString("id"), o.optString("name", "회의"), start, end, o.optString("kind", "meeting")));
            }
        } catch (JSONException ignored) {
            // 받은 목록이 깨졌으면 빈 목록으로 본다
        }
        return out;
    }

    static Meeting find(Context c, String id) {
        for (Meeting m : meetings(c)) if (m.id.equals(id)) return m;
        return null;
    }

    static String hhmm(long ms) {
        SimpleDateFormat f = new SimpleDateFormat("M/d HH:mm", Locale.KOREA);
        f.setTimeZone(TimeZone.getTimeZone("Asia/Seoul"));
        return f.format(new Date(ms));
    }
}
