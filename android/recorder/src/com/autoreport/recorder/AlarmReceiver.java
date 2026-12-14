package com.autoreport.recorder;

import android.app.NotificationManager;
import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;

/** 회의 시작·종료 알람을 받아 알림을 띄운다. 이미 녹음 중이면 시작 알림은 띄우지 않는다. */
public class AlarmReceiver extends BroadcastReceiver {
    static final String ACTION_DISMISS = "com.autoreport.recorder.DISMISS";

    @Override
    public void onReceive(Context c, Intent intent) {
        String action = intent.getAction();
        if (ACTION_DISMISS.equals(action)) {
            NotificationManager nm = c.getSystemService(NotificationManager.class);
            if (nm != null) nm.cancel(intent.getIntExtra("notif", 0));
            return;
        }
        Store.Meeting m = Store.find(c, intent.getStringExtra("id"));
        if (m == null) return;
        if (Sync.ACTION_START.equals(action)) {
            if (!RecordService.isRecording()) Notify.meetingStart(c, m);
        } else if (Sync.ACTION_END.equals(action)) {
            if (RecordService.isRecording()) Notify.meetingEnd(c, m);
            else Notify.cancelMeeting(c, m.id);
        }
    }
}
