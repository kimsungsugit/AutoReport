package com.autoreport.recorder;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.content.Context;
import android.content.Intent;

/** 알림 채널과 회의 알림(녹음할까요?). 버튼은 이 앱의 화면을 거쳐 녹음을 시작한다(안드로이드 마이크 제한 때문). */
final class Notify {
    static final String CH_MEETING = "meeting";
    static final String CH_RECORDING = "recording";
    static final int ID_RECORDING = 7;

    private Notify() {
    }

    static void channels(Context c) {
        NotificationManager nm = c.getSystemService(NotificationManager.class);
        if (nm == null) return;
        NotificationChannel meeting = new NotificationChannel(CH_MEETING, "회의 시작 알림", NotificationManager.IMPORTANCE_HIGH);
        meeting.setDescription("회의 시간에 녹음할지 묻습니다");
        NotificationChannel rec = new NotificationChannel(CH_RECORDING, "녹음 중", NotificationManager.IMPORTANCE_LOW);
        rec.setDescription("녹음하는 동안 표시됩니다");
        nm.createNotificationChannel(meeting);
        nm.createNotificationChannel(rec);
    }

    static PendingIntent record(Context c, String cmd, String id, String name) {
        Intent i = new Intent(c, RecordActivity.class).setAction(cmd).putExtra("id", id).putExtra("name", name)
                .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
        return PendingIntent.getActivity(c, (cmd + id).hashCode(), i, PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE);
    }

    static PendingIntent dismiss(Context c, int notifId) {
        Intent i = new Intent(c, AlarmReceiver.class).setAction(AlarmReceiver.ACTION_DISMISS).putExtra("notif", notifId);
        return PendingIntent.getBroadcast(c, 9000 + notifId, i, PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE);
    }

    static PendingIntent openApp(Context c) {
        Intent i = new Intent(c, MainActivity.class).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_SINGLE_TOP);
        return PendingIntent.getActivity(c, 1, i, PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE);
    }

    static void meetingStart(Context c, Store.Meeting m) {
        channels(c);
        int nid = Math.abs(m.id.hashCode() % 100000) + 100;
        Notification n = new Notification.Builder(c, CH_MEETING)
                .setSmallIcon(android.R.drawable.ic_btn_speak_now)
                .setContentTitle("회의 시작: " + m.name)
                .setContentText(Store.hhmm(m.start) + " · 녹음할까요?")
                .setContentIntent(openApp(c))
                .setCategory(Notification.CATEGORY_REMINDER)
                .setAutoCancel(true)
                .addAction(new Notification.Action.Builder(null, "녹음 시작", record(c, RecordActivity.START, m.id, m.name)).build())
                .addAction(new Notification.Action.Builder(null, "건너뛰기", dismiss(c, nid)).build())
                .build();
        NotificationManager nm = c.getSystemService(NotificationManager.class);
        if (nm != null) nm.notify(nid, n);
    }

    static void meetingEnd(Context c, Store.Meeting m) {
        channels(c);
        int nid = Math.abs(m.id.hashCode() % 100000) + 100;
        Notification n = new Notification.Builder(c, CH_MEETING)
                .setSmallIcon(android.R.drawable.ic_media_pause)
                .setContentTitle("회의 끝날 시간: " + m.name)
                .setContentText("녹음 중입니다. 끝났으면 종료하세요")
                .setContentIntent(openApp(c))
                .setAutoCancel(true)
                .addAction(new Notification.Action.Builder(null, "녹음 종료", record(c, RecordActivity.STOP, m.id, m.name)).build())
                .addAction(new Notification.Action.Builder(null, "계속 녹음", dismiss(c, nid)).build())
                .build();
        NotificationManager nm = c.getSystemService(NotificationManager.class);
        if (nm != null) nm.notify(nid, n);
    }

    static void cancelMeeting(Context c, String id) {
        NotificationManager nm = c.getSystemService(NotificationManager.class);
        if (nm != null && id != null) nm.cancel(Math.abs(id.hashCode() % 100000) + 100);
    }

    static void saved(Context c, String fileName) {
        channels(c);
        Notification n = new Notification.Builder(c, CH_RECORDING)
                .setSmallIcon(android.R.drawable.ic_btn_speak_now)
                .setContentTitle("녹음 저장됨")
                .setContentText(fileName + " · Wi-Fi에서 PC로 넘어가면 회의록이 만들어집니다")
                .setContentIntent(openApp(c))
                .setAutoCancel(true)
                .build();
        NotificationManager nm = c.getSystemService(NotificationManager.class);
        if (nm != null) nm.notify(ID_RECORDING + 1, n);
    }
}
